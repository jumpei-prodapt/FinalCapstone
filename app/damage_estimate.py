"""The damage seen in the photos compared with the estimate's lines (ADR-146).

Pure rules over codes: no database, no clock, no model. The damage run (app/damage.py)
reads the claim's latest estimate, matches each line to parts of the damage vocabulary
through ITEM_PARTS by the keyed MAC its item name is stored with (ADR-051), and calls
`compare` with the damage of a completed run. A held run gets no comparison at all.

The result says what the photos show for each line, nothing more: no outcome means the
estimate is wrong, inflated or suspicious, and nothing here changes the recommendation,
the reserve or the claim's status. It carries line numbers, amounts, part codes and
outcome codes, never an item name (the garage's text).

Rules, first match wins per line (ADR-146):
  C1 unclear            the item is not in ITEM_PARTS
  C2 no_visible_part    the item is work or a part a photo of the outside cannot show
  C3 seen_in_photos     a photo shows damage on one of the line's parts
  C4 unclear            no damage on the line's parts, but a photo shows damage on `other`
  C5 not_seen_in_photos  otherwise (the model reports damage, not which parts a photo
                        shows: a part out of frame looks the same as an undamaged one)
  S1 replace_for_minor_damage  a replacement line whose parts show only minor damage: a
                        rule of thumb, unmeasured, a question for the adjuster
Damage on a vocabulary part no line covers is listed apart (seen_without_estimate_line).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.damage_vocabulary import OTHER, PARTS, SEVERITY_RANK
from app.fraud.models import Estimate, EstimateItem
from app.fraud.rules import item_key
from app.fraud.service import item_mac
from app.models import paise_to_rupees
from app.privacy.tokens import Tokenizer
from app.schemas import (
    EstimateComparisonOut,
    EstimateLineComparisonOut,
    PhotoDamageOut,
    SeenDamageOut,
    Severity,
)

TABLE_VERSION = "items-v1"

Work = Literal["replace", "repair", "not_visible"]
Outcome = Literal["seen_in_photos", "not_seen_in_photos", "unclear", "no_visible_part"]
Rule = Literal["C1", "C2", "C3", "C4", "C5"]
REPLACE_FOR_MINOR_DAMAGE: Literal["replace_for_minor_damage"] = "replace_for_minor_damage"


@dataclass(frozen=True)
class ItemParts:
    """What an estimate item covers: the vocabulary parts and the kind of work."""

    parts: frozenset[str]
    work: Work


def _item(work: Work, *parts: str) -> ItemParts:
    unknown = set(parts) - PARTS
    if unknown or OTHER in parts:
        raise ValueError(f"not a part of the damage vocabulary: {sorted(unknown)}")
    return ItemParts(frozenset(parts), work)


_LEFT_RIGHT = ("left", "right")
# The insurer's item names (rules.item_key spelling) to parts. Keys are reference names,
# the same as the market rates' (evidence/datagen-v2/sample/market_rates.json); a garage
# wording an item differently is C1 unclear until a row is added here.
ITEM_PARTS: Mapping[str, ItemParts] = {
    "front bumper assembly": _item("replace", "front_bumper"),
    "rear bumper assembly": _item("replace", "rear_bumper"),
    "bonnet repair and paint": _item("repair", "bonnet"),
    "boot lid repair and paint": _item("repair", "boot_lid", "tailgate"),
    "headlamp unit": _item("replace", "headlamp", "headlamp_left", "headlamp_right"),
    "tail lamp unit": _item("replace", "tail_lamp", "tail_lamp_left", "tail_lamp_right"),
    "door panel repair and paint": _item(
        "repair", *(f"{row}_door_{side}" for row in ("front", "rear") for side in _LEFT_RIGHT)
    ),
    "quarter panel repair and paint": _item(
        "repair", *(f"quarter_panel_{side}" for side in _LEFT_RIGHT)
    ),
    "outside rear view mirror unit": _item(
        "replace", "side_mirror", "side_mirror_left", "side_mirror_right"
    ),
    "side skirt": _item("replace", "sill"),
    # Work, or parts behind panels or inside the car: a photo of the outside shows none.
    "labour and consumables": _item("not_visible"),
    "radiator support panel": _item("not_visible"),
    "engine hydrostatic lock repair": _item("not_visible"),
    "wiring harness replacement": _item("not_visible"),
    "interior cleaning and upholstery": _item("not_visible"),
}


@dataclass(frozen=True)
class EstimateLine:
    line_no: int
    amount_paise: int
    item: ItemParts | None  # None: the item is not in ITEM_PARTS


@dataclass(frozen=True)
class SeenDamage:
    part: str
    severity: Severity


@dataclass(frozen=True)
class LineResult:
    line_no: int
    amount_paise: int
    rule: Rule
    outcome: Outcome
    expected_parts: tuple[str, ...]  # the parts the table looks for on this line, else ()
    parts: tuple[str, ...]  # the line's parts damage was seen on (C3), else ()
    severity_seen: Severity | None  # the most severe damage seen on them (C3)
    check: Literal["replace_for_minor_damage"] | None  # S1, or None


@dataclass(frozen=True)
class Comparison:
    lines: tuple[LineResult, ...]
    seen_without_estimate_line: tuple[SeenDamage, ...]


def _most_severe(severities: Iterable[Severity]) -> Severity:
    return max(severities, key=lambda severity: SEVERITY_RANK[severity])


def compare(lines: Sequence[EstimateLine], damages: Iterable[SeenDamage]) -> Comparison:
    """Each line's outcome by C1 to C5 and S1, and the damage no line covers."""
    seen: dict[str, list[Severity]] = {}
    for damage in damages:
        seen.setdefault(damage.part, []).append(damage.severity)
    other_seen = OTHER in seen
    results: list[LineResult] = []
    covered: set[str] = set()
    for line in sorted(lines, key=lambda line: line.line_no):
        if line.item is not None:
            covered |= line.item.parts
        results.append(_line(line, seen, other_seen))
    unestimated = tuple(
        SeenDamage(part, _most_severe(severities))
        for part, severities in sorted(seen.items())
        if part != OTHER and part not in covered
    )
    return Comparison(tuple(results), unestimated)


def _line(line: EstimateLine, seen: Mapping[str, list[Severity]], other_seen: bool) -> LineResult:
    expected = () if line.item is None else tuple(sorted(line.item.parts))

    def result(rule: Rule, outcome: Outcome) -> LineResult:
        return LineResult(line.line_no, line.amount_paise, rule, outcome, expected, (), None, None)

    if line.item is None:
        return result("C1", "unclear")
    if line.item.work == "not_visible":
        return result("C2", "no_visible_part")
    parts = tuple(sorted(part for part in line.item.parts if part in seen))
    if parts:
        severities = [severity for part in parts for severity in seen[part]]
        check = (
            REPLACE_FOR_MINOR_DAMAGE
            if line.item.work == "replace" and all(s == "minor" for s in severities)
            else None
        )
        return LineResult(
            line.line_no,
            line.amount_paise,
            "C3",
            "seen_in_photos",
            expected,
            parts,
            _most_severe(severities),
            check,
        )
    if other_seen:
        return result("C4", "unclear")
    return result("C5", "not_seen_in_photos")


# --- reading the estimate and the response (the damage run calls these) ---


@dataclass(frozen=True)
class StoredEstimate:
    estimate_id: str
    lines: tuple[EstimateLine, ...]


def table_by_mac(tokenizer: Tokenizer) -> dict[str, ItemParts]:
    """ITEM_PARTS keyed by the MAC estimate lines carry (ADR-051): no clear name compared."""
    return {item_mac(tokenizer, item_key(name)): item for name, item in ITEM_PARTS.items()}


def latest_estimate(session: Session, tokenizer: Tokenizer, claim_id: str) -> StoredEstimate | None:
    """The claim's latest itemised estimate (the one the reserve uses), its lines matched."""
    estimate = session.scalars(
        select(Estimate).where(Estimate.claim_id == claim_id).order_by(Estimate.id.desc()).limit(1)
    ).first()
    if estimate is None:
        return None
    table = table_by_mac(tokenizer)
    rows = session.execute(
        select(EstimateItem.line_no, EstimateItem.item_mac, EstimateItem.amount_paise)
        .where(EstimateItem.estimate_id == estimate.id)
        .order_by(EstimateItem.line_no)
    )
    return StoredEstimate(
        estimate.estimate_id,
        tuple(
            EstimateLine(int(row.line_no), int(row.amount_paise), table.get(str(row.item_mac)))
            for row in rows
        ),
    )


def compared(
    estimate: StoredEstimate | None, photos: Sequence[PhotoDamageOut]
) -> EstimateComparisonOut:
    """The response's comparison for a completed run's photos."""
    damages = [SeenDamage(d.part, d.severity) for photo in photos for d in photo.damages]
    result = compare(estimate.lines if estimate is not None else (), damages)
    return EstimateComparisonOut(
        status="compared" if estimate is not None else "no_estimate",
        table_version=TABLE_VERSION,
        estimate_id=None if estimate is None else estimate.estimate_id,
        lines=[
            EstimateLineComparisonOut(
                line_no=line.line_no,
                amount=paise_to_rupees(line.amount_paise),
                rule=line.rule,
                outcome=line.outcome,
                expected_parts=list(line.expected_parts),
                parts=list(line.parts),
                severity_seen=line.severity_seen,
                check=line.check,
            )
            for line in result.lines
        ],
        seen_without_estimate_line=[
            SeenDamageOut(part=d.part, severity=d.severity)
            for d in result.seen_without_estimate_line
        ],
    )
