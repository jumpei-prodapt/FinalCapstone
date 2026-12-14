"""The reserve (ADR-061, ADR-062): computed by fixed rules from stored data, never a model.

    estimate_total (OD-1)  the sum of the latest itemised estimate's lines
    depreciation   (OD-3)  per line by material, rounded half up per line; none under ZD-1
    idv_cap        (DF-1)  what exceeds the IDV
    deductible     (OD-4)  the wording's: Rs 1,000 car, Rs 500 two-wheeler; never below zero

All in integer paise. Inputs are read from the database: the claim's latest estimate, the
policy schedule whose period holds the incident date, the wording version it names and the
latest parts catalogue. Nothing here imports a stage runner, the gateway, search or a model
SDK (RECOMMEND-DETERMINISTIC-NO-LLM): the same inputs give the same reserve, also while the
model is down. The basis carries line numbers, never item names (the garage's text).
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import PartMaterial
from app.fraud.models import Estimate, EstimateItem
from app.fraud.service import item_mac
from app.models import (
    Claim,
    PartMaterialEntry,
    PartMaterialSet,
    PolicyClause,
    PolicySchedule,
    PolicyWording,
    paise_to_rupees,
)
from app.privacy.tokens import Tokenizer

FINAL = "final"
PROVISIONAL = "provisional"

# The inputs a reserve needs; a missing one is cited by name (ADR-060's missing_input).
MISSING_ESTIMATE = "estimate"
MISSING_SCHEDULE = "policy_schedule"
MISSING_WORDING = "policy_wording"

# OD-3: rates by material; metal goes by the vehicle's age (metal_rate). Paint and
# consumables are not a material of their own: the catalogue lists them as labour (W61).
MATERIAL_RATES: Mapping[PartMaterial, Decimal] = {
    PartMaterial.LABOUR: Decimal("0.00"),
    PartMaterial.RUBBER: Decimal("0.50"),
    PartMaterial.PLASTIC: Decimal("0.50"),
    PartMaterial.NYLON: Decimal("0.50"),
    PartMaterial.FIBRE: Decimal("0.30"),
    PartMaterial.GLASS: Decimal("0.00"),
}
# The IRDAI schedule for metal parts: the rate applies once the vehicle's calendar age
# exceeds the number of months (exactly one year is still 5%).
METAL_BANDS: Sequence[tuple[int, Decimal]] = (
    (6, Decimal("0.05")),
    (12, Decimal("0.10")),
    (24, Decimal("0.15")),
    (36, Decimal("0.25")),
    (48, Decimal("0.35")),
    (60, Decimal("0.40")),
    (120, Decimal("0.50")),
)
# The most OD-3 takes off a line: the amount at stake on an unresolved line (ADR-062).
MAX_DEPRECIATION = Decimal("0.50")


@dataclass(frozen=True)
class WordingRule:
    """The clauses each step cites and the deductible, per wording version (ADR-061).
    zero_depreciation_clause is None for a wording that offers no zero depreciation add-on."""

    estimate_clause: str
    depreciation_clause: str
    zero_depreciation_clause: str | None
    zero_depreciation_claims: int
    idv_clause: str
    deductible_clause: str
    deductible_paise: int

    @property
    def clauses(self) -> frozenset[str]:
        codes = {
            self.estimate_clause,
            self.depreciation_clause,
            self.idv_clause,
            self.deductible_clause,
        }
        if self.zero_depreciation_clause is not None:
            codes.add(self.zero_depreciation_clause)
        return frozenset(codes)


def _rule(deductible_rupees: int, zero_depreciation: bool = True) -> WordingRule:
    """The clause codes are the same in every wording (ADR-104); the deductible is OD-4's."""
    return WordingRule(
        estimate_clause="OD-1",
        depreciation_clause="OD-3",
        zero_depreciation_clause="ZD-1" if zero_depreciation else None,
        zero_depreciation_claims=2,
        idv_clause="DF-1",
        deductible_clause="OD-4",
        deductible_paise=deductible_rupees * 100,
    )


# A new wording version needs its row here (ADR-061 consequences); without one the reserve
# is not computed and the recommendation cites policy_wording. PC-TL 2026.1 has none: it pays
# a total loss only, which this repair-estimate reserve does not compute (ADR-114).
WORDING_RULES: Mapping[tuple[str, str], WordingRule] = {
    ("MOTOR-PKG", "2026.1"): _rule(1000),
    ("PC-SAOD", "2026.1"): _rule(1000),
    ("PC-BUNDLE", "2026.1"): _rule(1000),
    ("PC-FT", "2026.1"): _rule(1000, zero_depreciation=False),
    ("PC-EV", "2026.1"): _rule(1000),
    ("PC-PKG4L", "2026.1"): _rule(1000),
    ("TW-PKG", "2026.1"): _rule(500),
    ("TW-PKG", "2026.2"): _rule(500),
    ("TW-SAOD", "2026.1"): _rule(500),
}


@dataclass(frozen=True)
class Line:
    line_no: int
    amount_paise: int
    material: PartMaterial | None  # None: not in the catalogue


@dataclass(frozen=True)
class Inputs:
    estimate_id: str
    lines: tuple[Line, ...]
    schedule_id: str
    product_code: str
    wording_version: str
    rule: WordingRule
    idv_paise: int
    zero_depreciation: bool
    vehicle_first_registered: date | None
    incident_date: date
    materials_set_id: str | None


@dataclass(frozen=True)
class Reserve:
    """The reserve and its basis. `basis` is the response's reserve object (ADR-061)."""

    amount_paise: int
    status: str
    unresolved_lines: tuple[int, ...]
    basis: dict[str, Any]


# --- pure rules ---


def add_months(day: date, months: int) -> date:
    year, month = divmod(day.month - 1 + months, 12)
    year += day.year
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def metal_rate(first_registered: date, incident: date) -> Decimal:
    """OD-3 for metal by calendar age at the incident date (IRDAI schedule, ADR-061)."""
    rate = Decimal("0.00")
    for months, band_rate in METAL_BANDS:
        try:
            band_start = add_months(first_registered, months)
        except ValueError:  # past the last representable date: the age cannot exceed it
            break
        if incident <= band_start:
            break
        rate = band_rate
    return rate


def _part(paise: int, rate: Decimal) -> int:
    """A rate of an amount, rounded half up to the paisa (each line on its own)."""
    return int((Decimal(paise) * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _money(paise: int) -> str:
    return str(paise_to_rupees(paise))


def _rate(rate: Decimal | None) -> str | None:
    return None if rate is None else f"{rate:.2f}"


def compute(inputs: Inputs) -> Reserve:
    """The four steps of ADR-061 over the lines, each citing its clause."""
    rule = inputs.rule
    lines: list[dict[str, Any]] = []
    unresolved: list[int] = []
    depreciation = at_stake = 0
    for line in inputs.lines:
        material = line.material
        rate: Decimal | None
        if inputs.zero_depreciation and rule.zero_depreciation_clause is not None:
            rate, clause = Decimal("0.00"), rule.zero_depreciation_clause
        elif material is None:
            rate, clause = None, rule.depreciation_clause
        elif material is PartMaterial.METAL:
            clause = rule.depreciation_clause
            rate = (
                None
                if inputs.vehicle_first_registered is None
                else metal_rate(inputs.vehicle_first_registered, inputs.incident_date)
            )
        else:
            rate, clause = MATERIAL_RATES[material], rule.depreciation_clause
        if rate is None:
            # Upper bound: no depreciation now, the most OD-3 could take is shown (ADR-062).
            unresolved.append(line.line_no)
            at_stake += _part(line.amount_paise, MAX_DEPRECIATION)
            deducted = 0
        else:
            deducted = _part(line.amount_paise, rate)
        depreciation += deducted
        lines.append(
            {
                "line_no": line.line_no,
                "amount": _money(line.amount_paise),
                "material": None if material is None else material.value,
                "depreciation_rate": _rate(rate),
                "depreciation": _money(deducted),
                "clause_code": clause,
            }
        )

    total = sum(line.amount_paise for line in inputs.lines)
    after_depreciation = total - depreciation
    capped = min(after_depreciation, inputs.idv_paise)
    deductible = min(rule.deductible_paise, max(capped, 0))
    amount = capped - deductible
    steps = [
        ("estimate_total", rule.estimate_clause, total, total),
        (
            "depreciation",
            rule.zero_depreciation_clause
            if inputs.zero_depreciation and rule.zero_depreciation_clause is not None
            else rule.depreciation_clause,
            depreciation,
            after_depreciation,
        ),
        ("idv_cap", rule.idv_clause, after_depreciation - capped, capped),
        ("deductible", rule.deductible_clause, deductible, amount),
    ]
    status = PROVISIONAL if unresolved else FINAL
    basis: dict[str, Any] = {
        "status": status,
        "currency": "INR",
        "amount": _money(amount),
        "estimate_id": inputs.estimate_id,
        "estimate_total": _money(total),
        "schedule_id": inputs.schedule_id,
        "wording": {"product_code": inputs.product_code, "version": inputs.wording_version},
        "materials_set_id": inputs.materials_set_id,
        "zero_depreciation": inputs.zero_depreciation,
        "steps": [
            {
                "step": name,
                "clause_code": clause,
                "amount": _money(step_amount),
                "subtotal": _money(subtotal),
            }
            for name, clause, step_amount, subtotal in steps
        ],
        "lines": lines,
        "unresolved_lines": unresolved,
        "depreciation_unresolved": _money(at_stake),
    }
    return Reserve(amount, status, tuple(unresolved), basis)


# --- reading the inputs ---


def assess(session: Session, tokenizer: Tokenizer, claim: Claim) -> Reserve | list[str]:
    """The claim's reserve, or the names of the inputs that are missing (ADR-060)."""
    missing: list[str] = []
    estimate = _latest_estimate(session, claim.claim_id)
    if estimate is None:
        missing.append(MISSING_ESTIMATE)
    schedule = schedule_for(session, claim)
    rule: WordingRule | None = None
    if schedule is None:
        missing.append(MISSING_SCHEDULE)
    else:
        rule = _wording_rule(session, schedule)
        if rule is None:
            missing.append(MISSING_WORDING)
    if estimate is None or schedule is None or rule is None:
        return missing
    materials_set_id, materials = _materials(session, tokenizer)
    lines = tuple(
        Line(int(row.line_no), int(row.amount_paise), materials.get(str(row.item_mac)))
        for row in session.execute(
            select(EstimateItem.line_no, EstimateItem.item_mac, EstimateItem.amount_paise)
            .where(EstimateItem.estimate_id == estimate.id)
            .order_by(EstimateItem.line_no)
        )
    )
    return compute(
        Inputs(
            estimate_id=estimate.estimate_id,
            lines=lines,
            schedule_id=schedule.schedule_id,
            product_code=schedule.product_code,
            wording_version=schedule.wording_version,
            rule=rule,
            idv_paise=schedule.idv_paise,
            zero_depreciation=_zero_depreciation(session, claim, schedule, rule),
            vehicle_first_registered=schedule.vehicle_first_registered,
            incident_date=claim.incident_date,
            materials_set_id=materials_set_id,
        )
    )


def _latest_estimate(session: Session, claim_id: str) -> Estimate | None:
    """The latest itemised estimate (not the amount on the claim form, ADR-061)."""
    return session.scalars(
        select(Estimate).where(Estimate.claim_id == claim_id).order_by(Estimate.id.desc()).limit(1)
    ).first()


def schedule_for(session: Session, claim: Claim) -> PolicySchedule | None:
    """The schedule of the claim's policy whose period holds the incident date (both ends)."""
    return session.scalars(
        select(PolicySchedule).where(
            PolicySchedule.policy_number == claim.policy_number,
            PolicySchedule.period_from <= claim.incident_date,
            PolicySchedule.period_to >= claim.incident_date,
        )
    ).first()


def _wording_rule(session: Session, schedule: PolicySchedule) -> WordingRule | None:
    """The rule of the wording version the schedule names, if that version is loaded, has a
    rule row here and holds every clause the steps cite."""
    rule = WORDING_RULES.get((schedule.product_code, schedule.wording_version))
    if rule is None:
        return None
    wording_id = session.scalar(
        select(PolicyWording.id).where(
            PolicyWording.product_code == schedule.product_code,
            PolicyWording.version == schedule.wording_version,
        )
    )
    if wording_id is None:
        return None
    codes = set(
        session.scalars(
            select(PolicyClause.clause_code).where(PolicyClause.wording_id == wording_id)
        )
    )
    return rule if rule.clauses <= codes else None


def _zero_depreciation(
    session: Session, claim: Claim, schedule: PolicySchedule, rule: WordingRule
) -> bool:
    """ZD-1 for the first claims recorded on the policy whose incident falls in the
    schedule's period, in the order the system recorded them (created_at, then claim id)."""
    if (
        rule.zero_depreciation_clause is None
        or rule.zero_depreciation_clause not in schedule.add_on_codes
    ):
        return False
    first = session.scalars(
        select(Claim.claim_id)
        .where(
            Claim.policy_number == claim.policy_number,
            Claim.incident_date >= schedule.period_from,
            Claim.incident_date <= schedule.period_to,
        )
        .order_by(Claim.created_at, Claim.claim_id)
        .limit(rule.zero_depreciation_claims)
    ).all()
    return claim.claim_id in first


def _materials(
    session: Session, tokenizer: Tokenizer
) -> tuple[str | None, dict[str, PartMaterial]]:
    """The latest catalogue's id (never its version text: it is the loader's string) and
    its materials, keyed by the MAC estimate lines carry (ADR-051, ADR-062)."""
    set_id = session.scalar(select(func.max(PartMaterialSet.id)))
    if set_id is None:
        return None, {}
    rows = session.execute(
        select(PartMaterialEntry.item, PartMaterialEntry.material).where(
            PartMaterialEntry.set_id == set_id
        )
    ).all()
    return str(set_id), {
        item_mac(tokenizer, str(row.item)): PartMaterial(row.material) for row in rows
    }
