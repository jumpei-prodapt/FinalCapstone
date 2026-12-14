"""PLAN.md 7.2 "fraud detection": precision and recall per scenario, false positives on
normal claims. Run: uv run pytest tests/integration/test_fraud_measure.py -s

The three rules of ADR-049 run through the API over the synthetic claims of the data
generator v1 (tests/fixtures/synthetic/claims), exactly as an adjuster would run them:
`POST /claims/{id}/fraud-check`. The codes found are then scored against the generator's
scenario labels (labels/gt_fraud.json), which the system never reads (ADR-024).

The labels come from the same generator that built the claims, and the rule thresholds
were chosen with these claims in view (ADR-049: normal estimates reach at most 1.04 of the
market value, inflated ones at least 2.0). So the numbers are an upper bound on what the
rules would do on real claims (PLAN.md 7.2 note), and the counts are tiny: one claim for
photo reuse, three for an inflated estimate, one for a payee change.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from app.fraud import rules

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC = ROOT / "tests" / "fixtures" / "synthetic"
SCENARIOS = ("photo_reuse", "inflated_estimate", "payee_change_before_settlement")


@dataclass(frozen=True)
class ScenarioScore:
    scenario: str
    positives: int  # claims labelled with this scenario
    flagged: int  # claims that raised this scenario's code
    true_positives: int

    @property
    def precision(self) -> Decimal | None:
        return None if not self.flagged else Decimal(self.true_positives) / self.flagged

    @property
    def recall(self) -> Decimal | None:
        return None if not self.positives else Decimal(self.true_positives) / self.positives


@dataclass(frozen=True)
class Result:
    scenarios: tuple[ScenarioScore, ...]
    normal_claims: int
    normal_flagged: int  # normal claims that raised any code
    claims_scored: int


def score(found: Mapping[str, set[str]], truth: Mapping[str, dict[str, object]]) -> Result:
    """found: fixture claim -> signal codes raised. truth: labels/gt_fraud.json."""
    scores = []
    for scenario in SCENARIOS:
        positives = {c for c in found if truth[c]["scenario"] == scenario}
        flagged = {c for c, codes in found.items() if scenario in codes}
        scores.append(
            ScenarioScore(scenario, len(positives), len(flagged), len(positives & flagged))
        )
    normal = [c for c in found if not truth[c]["gt_fraud"]]
    return Result(
        scenarios=tuple(scores),
        normal_claims=len(normal),
        normal_flagged=sum(1 for c in normal if found[c]),
        claims_scored=len(found),
    )


def estimate_ratios() -> dict[str, tuple[str, Decimal | None]]:
    """Per fixture claim: incident type and estimate total / market value of its items, from
    the pure rule (app/fraud/rules.py) on the clear item names. The margin between the
    normal and inflated claims shows how far the 1.5 threshold is from either side."""
    rates = {
        rules.item_key(item): int(amount) * 100
        for item, amount in json.loads(
            (SYNTHETIC / "reference" / "market_rates.json").read_text("utf-8")
        ).items()
    }
    out: dict[str, tuple[str, Decimal | None]] = {}
    for claim_dir in sorted((SYNTHETIC / "claims").iterdir()):
        estimate = json.loads((claim_dir / "estimate.json").read_text("utf-8"))
        form = json.loads((claim_dir / "form.json").read_text("utf-8"))
        facts = rules.EstimateFacts(
            claim_id=claim_dir.name,
            incident_type=str(form.get("incident_type")),
            garage_id=str(estimate.get("garage_id")),
            total_paise=int(estimate["total"]) * 100,
            items=tuple(
                (rules.item_key(i["item"]), int(i["amount"]) * 100) for i in estimate["items"]
            ),
        )
        market = rules.market_value_paise(facts, rates)
        ratio = (
            None if not market else (Decimal(facts.total_paise) / market).quantize(Decimal("0.01"))
        )
        out[claim_dir.name] = (facts.incident_type, ratio)
    return out


def _fmt(value: Decimal | None) -> str:
    return "n/a (no denominator)" if value is None else f"{value:.3f}"


def report(result: Result, found: Mapping[str, set[str]]) -> None:
    out = sys.stdout.write
    out("\n== fraud detection (PLAN.md 7.2), synthetic claims, generator labels ==\n")
    out(f"claims scored: {result.claims_scored} (CL-30431 is a resubmission of CL-30418)\n")
    out("scenario | labelled | flagged | TP | precision | recall\n")
    for s in result.scenarios:
        out(
            f"{s.scenario} | {s.positives} | {s.flagged} | {s.true_positives} | "
            f"{_fmt(s.precision)} | {_fmt(s.recall)}\n"
        )
    out(f"normal claims flagged: {result.normal_flagged} of {result.normal_claims}\n")
    out("per claim codes: " + json.dumps({c: sorted(v) for c, v in sorted(found.items())}) + "\n")
    out("estimate / market value (incident type):\n")
    for claim, (incident, ratio) in estimate_ratios().items():
        out(f"    {claim}: {ratio if ratio is not None else 'unpriced'} ({incident})\n")
