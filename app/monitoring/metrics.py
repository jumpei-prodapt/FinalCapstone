"""The AI monitoring report over a time window (ADR-127).

Sources, all already recorded as numbers, codes and ids:

- model calls: `llm.complete` and `llm.embed` trace spans (app/trace_store.py). Each holds
  its stage, outcome, hold reason code, duration and, for a provider call, the token
  counts of its `llm.usage` event (app/tracing.py copies them onto the span, ADR-108).
- stage outcomes: the audit rows `<stage>.completed` / `<stage>.held` (reason codes),
  `copilot.answered` / `copilot.held`.
- abstentions: coverage results `unclear` (one row per condition) and copilot holds.
- denials: audit rows with outcome `denied`, by action and reason code, including the
  copilot's `copilot.tool` / `unknown_tool` rows (ADR-117).
- input drift: the dates, amount and codes of the claims received in the window, with
  their policy schedule, as bin counts compared with the reference (PSI).

Cost is computed here from the tokens with the gpt-6-luna prices of the business case
(docs/business-case.md 4.1, OpenAI price page checked 2026-12-12, at the RBI reference
rate of 2026-12-11), the same constants as loadtest/report.py and
scripts/eval_damage_public.py.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select

from app import audit
from app.db import Database
from app.models import (
    AuditEvent,
    Claim,
    CoverageAssessment,
    CoverageResult,
    PolicySchedule,
    TraceClaim,
    TraceSpan,
)
from app.monitoring import psi
from app.monitoring.features import FEATURES, ClaimFeatures, features_of, reference
from app.tracing import LLM_COMPLETE, LLM_EMBED

# ₹ per million tokens, gpt-6-luna (business case 4.1; loadtest/report.py PRICE_*).
PRICE_INPUT = Decimal("9.27")
PRICE_CACHED = Decimal("0.93")
PRICE_OUTPUT = Decimal("46.35")
PRICE_SOURCE = (
    "docs/business-case.md 4.1: gpt-6-luna, OpenAI price page checked 2026-12-12, "
    "RBI reference rate 92.7024 INR/USD of 2026-12-11"
)
MODEL_STAGES = ("extraction", "coverage", "damage", "summary", "copilot")
# Audit actions that close a stage run, completed or held.
STAGE_ACTIONS = {
    "extraction": ("extraction.completed", "extraction.held"),
    "coverage": ("coverage.completed", "coverage.held"),
    "damage": ("damage.completed", "damage.held"),
    "search": ("search.completed", "search.held"),
    "copilot": ("copilot.answered", "copilot.held"),
}
UNKNOWN_TOOL = "unknown_tool"


@dataclass(frozen=True)
class Threshold:
    """Higher is worse. A value at or above `red` is red, at or above `amber` amber."""

    amber: float
    red: float
    # Below this denominator the value is shown without a status (too few to judge).
    min_count: int = 20
    source: str = "own assumption (ADR-127)"


# ADR-127. Only the PSI bands come from a published source; the others are our starting
# points, tied to a measured number where there is one, and to be tuned on real traffic.
THRESHOLDS: dict[str, Threshold] = {
    "model_hold_rate": Threshold(0.02, 0.05),
    "llm_unavailable_rate": Threshold(0.02, 0.05),
    "llm_output_invalid_rate": Threshold(0.02, 0.05),
    # A reply the gateway blocked held a clear value: one is worth a look, 1% is a pattern.
    "llm_response_blocked_rate": Threshold(1e-9, 0.01),
    "llm_prompt_blocked_rate": Threshold(0.01, 0.05),
    "cost_per_claim_inr": Threshold(
        0.25, 0.40, min_count=1, source="business case 4.2: L = 0.1978 (+25% amber, 2x red)"
    ),
    "coverage_unclear_rate": Threshold(0.15, 0.30),
    "copilot_cannot_answer_rate": Threshold(0.10, 0.25),
    "stage_hold_rate": Threshold(0.05, 0.15),
    "unknown_tool_denials": Threshold(1, 1, min_count=0, source="ADR-117: any is an attack"),
    "denials": Threshold(20, 100, min_count=0),
    "psi": Threshold(
        psi.PSI_AMBER,
        psi.PSI_RED,
        min_count=psi.MIN_WINDOW_COUNT,
        source="Yurdakul and Naranjo 2020, JRMV 14(4) (checked 2026-12-16)",
    ),
}
# P95 of one model call in ms. Copilot: the 8 s target of PLAN.md section 9 is for a whole
# question (often two calls); the others are below the gateway's 60 s timeout.
LATENCY_P95_MS = {
    "extraction": Threshold(30_000, 60_000),
    "coverage": Threshold(30_000, 60_000),
    "damage": Threshold(30_000, 60_000),
    "summary": Threshold(30_000, 60_000),
    "copilot": Threshold(4_000, 8_000, source="PLAN.md section 9: copilot P95 8 s"),
}


def status(value: float | None, threshold: Threshold, count: int) -> str:
    if value is None:
        return "no_data"
    if count < threshold.min_count:
        return "low_volume"
    if value >= threshold.red:
        return "red"
    if value >= threshold.amber:
        return "amber"
    return "green"


def check(name: str, value: float | None, count: int, threshold: Threshold) -> dict[str, Any]:
    return {
        "metric": name,
        "value": value,
        "count": count,
        "amber": threshold.amber,
        "red": threshold.red,
        "status": status(value, threshold, count),
        "source": threshold.source,
    }


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..100): the smallest value with at least q% of the
    values at or below it."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return float(ordered[rank - 1])


_PAISA_HUNDREDTH = Decimal("0.0001")


def _cost(tokens_in: int, tokens_cached: int, tokens_out: int) -> Decimal:
    uncached = max(tokens_in - tokens_cached, 0)
    return (
        Decimal(uncached) * PRICE_INPUT
        + Decimal(tokens_cached) * PRICE_CACHED
        + Decimal(tokens_out) * PRICE_OUTPUT
    ) / Decimal(1_000_000)


def cost_inr(tokens_in: int, tokens_cached: int, tokens_out: int) -> Decimal:
    """₹ to four places. `tokens_in` includes the cached tokens, as the provider counts
    them (ADR-108)."""
    return _cost(tokens_in, tokens_cached, tokens_out).quantize(_PAISA_HUNDREDTH, ROUND_HALF_UP)


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _int(attributes: dict[str, Any], name: str) -> int:
    value = attributes.get(name)
    return value if type(value) is int else 0


# --- model calls ---


def model_calls(spans: Iterable[TraceSpan], claims_touched: int) -> dict[str, Any]:
    by_stage: dict[str, list[TraceSpan]] = defaultdict(list)
    embeds: list[TraceSpan] = []
    for span in spans:
        if span.name == LLM_EMBED:
            embeds.append(span)
        else:
            by_stage[str(span.attributes.get("stage", "unknown"))].append(span)
    stages: list[dict[str, Any]] = []
    totals: Counter[str] = Counter()
    holds_total: Counter[str] = Counter()
    for stage in [*MODEL_STAGES, *sorted(set(by_stage) - set(MODEL_STAGES))]:
        rows = by_stage.get(stage, [])
        if not rows and stage not in MODEL_STAGES:
            continue
        holds = Counter(
            str(s.attributes.get("reason", "unknown"))
            for s in rows
            if s.attributes.get("outcome") == "held"
        )
        tokens = Counter[str]()
        with_usage = 0
        for s in rows:
            if "tokens_in" in s.attributes or "tokens_out" in s.attributes:
                with_usage += 1
            for name in ("tokens_in", "tokens_cached", "tokens_out"):
                tokens[name] += _int(s.attributes, name)
        durations = [float(s.duration_ms) for s in rows]
        stage_cost = cost_inr(tokens["tokens_in"], tokens["tokens_cached"], tokens["tokens_out"])
        p95 = percentile(durations, 95)
        stages.append(
            {
                "stage": stage,
                "calls": len(rows),
                "held": sum(holds.values()),
                "holds_by_reason": dict(sorted(holds.items())),
                "calls_with_usage": with_usage,
                "tokens_in": tokens["tokens_in"],
                "tokens_cached": tokens["tokens_cached"],
                "tokens_out": tokens["tokens_out"],
                "cost_inr": str(stage_cost),
                "latency_ms_p50": percentile(durations, 50),
                "latency_ms_p95": p95,
                "latency_check": check(
                    f"latency_p95_ms.{stage}",
                    p95,
                    len(rows),
                    LATENCY_P95_MS.get(stage, Threshold(30_000, 60_000)),
                ),
            }
        )
        totals["calls"] += len(rows)
        totals["held"] += sum(holds.values())
        totals["calls_with_usage"] += with_usage
        for name in ("tokens_in", "tokens_cached", "tokens_out"):
            totals[name] += tokens[name]
        holds_total.update(holds)
    raw_cost = _cost(totals["tokens_in"], totals["tokens_cached"], totals["tokens_out"])
    total_cost = raw_cost.quantize(_PAISA_HUNDREDTH, ROUND_HALF_UP)
    per_claim = (
        (raw_cost / claims_touched).quantize(_PAISA_HUNDREDTH, ROUND_HALF_UP)
        if claims_touched and totals["calls_with_usage"]
        else None
    )
    calls = totals["calls"]
    checks = [
        check("model_hold_rate", _rate(totals["held"], calls), calls, THRESHOLDS["model_hold_rate"])
    ]
    for reason in (
        "llm_unavailable",
        "llm_output_invalid",
        "llm_response_blocked",
        "llm_prompt_blocked",
    ):
        checks.append(
            check(
                f"{reason}_rate",
                _rate(holds_total[reason], calls),
                calls,
                THRESHOLDS[f"{reason}_rate"],
            )
        )
    checks.append(
        check(
            "cost_per_claim_inr",
            float(per_claim) if per_claim is not None else None,
            claims_touched,
            THRESHOLDS["cost_per_claim_inr"],
        )
    )
    embed_durations = [float(s.duration_ms) for s in embeds]
    return {
        "calls": calls,
        "held": totals["held"],
        "holds_by_reason": dict(sorted(holds_total.items())),
        "calls_with_usage": totals["calls_with_usage"],
        "tokens_in": totals["tokens_in"],
        "tokens_cached": totals["tokens_cached"],
        "tokens_out": totals["tokens_out"],
        "cost_inr": str(total_cost),
        "claims_with_model_calls": claims_touched,
        "cost_per_claim_inr": str(per_claim) if per_claim is not None else None,
        "prices_inr_per_million": {
            "input": str(PRICE_INPUT),
            "cached": str(PRICE_CACHED),
            "output": str(PRICE_OUTPUT),
            "source": PRICE_SOURCE,
        },
        "by_stage": stages,
        "embeddings": {
            "calls": len(embeds),
            "held": sum(1 for s in embeds if s.attributes.get("outcome") == "held"),
            "latency_ms_p50": percentile(embed_durations, 50),
            "latency_ms_p95": percentile(embed_durations, 95),
        },
        "checks": checks,
    }


# --- stage outcomes, abstentions and denials from the audit ---


def stage_outcomes(events: Sequence[AuditEvent]) -> dict[str, Any]:
    stages = []
    checks = []
    for stage, (done, held) in STAGE_ACTIONS.items():
        completed = sum(1 for e in events if e.action == done)
        holds = Counter(e.reason or "unknown" for e in events if e.action == held)
        runs = completed + sum(holds.values())
        stages.append(
            {
                "stage": stage,
                "runs": runs,
                "completed": completed,
                "held": sum(holds.values()),
                "holds_by_reason": dict(sorted(holds.items())),
                "hold_rate": _rate(sum(holds.values()), runs),
            }
        )
        if stage != "copilot":  # the copilot's holds are its abstentions, checked there
            checks.append(
                check(
                    f"stage_hold_rate.{stage}",
                    _rate(sum(holds.values()), runs),
                    runs,
                    THRESHOLDS["stage_hold_rate"],
                )
            )
    return {"by_stage": stages, "checks": checks}


def abstentions(
    events: Sequence[AuditEvent], coverage_results: Sequence[CoverageResult]
) -> dict[str, Any]:
    unclear = sum(1 for r in coverage_results if r.result.value == "unclear")
    conditions = len(coverage_results)
    by_assessment: dict[str, bool] = {}
    for r in coverage_results:
        by_assessment[r.assessment_id] = by_assessment.get(r.assessment_id, False) or (
            r.result.value == "unclear"
        )
    answered = sum(1 for e in events if e.action == "copilot.answered")
    held = Counter(e.reason or "unknown" for e in events if e.action == "copilot.held")
    questions = answered + sum(held.values())
    return {
        "coverage": {
            "assessments": len(by_assessment),
            "assessments_with_unclear": sum(by_assessment.values()),
            "conditions": conditions,
            "unclear": unclear,
            "unclear_rate": _rate(unclear, conditions),
        },
        "copilot": {
            "questions": questions,
            "answered": answered,
            "cannot_answer": sum(held.values()),
            "cannot_answer_by_reason": dict(sorted(held.items())),
            "cannot_answer_rate": _rate(sum(held.values()), questions),
        },
        "checks": [
            check(
                "coverage_unclear_rate",
                _rate(unclear, conditions),
                conditions,
                THRESHOLDS["coverage_unclear_rate"],
            ),
            check(
                "copilot_cannot_answer_rate",
                _rate(sum(held.values()), questions),
                questions,
                THRESHOLDS["copilot_cannot_answer_rate"],
            ),
        ],
    }


def denials(events: Sequence[AuditEvent]) -> dict[str, Any]:
    denied = [e for e in events if e.outcome == audit.DENIED]
    by_action_reason = Counter(f"{e.action}:{e.reason or 'unknown'}" for e in denied)
    unknown_tool = sum(1 for e in denied if e.action == "copilot.tool" and e.reason == UNKNOWN_TOOL)
    return {
        "total": len(denied),
        "by_action_reason": dict(sorted(by_action_reason.items())),
        "copilot_unknown_tool": unknown_tool,
        "checks": [
            check("denials", float(len(denied)), len(denied), THRESHOLDS["denials"]),
            check(
                "unknown_tool_denials",
                float(unknown_tool),
                unknown_tool,
                THRESHOLDS["unknown_tool_denials"],
            ),
        ],
    }


# --- input drift ---


def drift(features: Sequence[ClaimFeatures]) -> dict[str, Any]:
    ref = reference()
    out: list[dict[str, Any]] = []
    for name in FEATURES:
        spec = ref["features"][name]
        values = [v for f in features if (v := f.get(name)) is not None]
        if spec["kind"] == "numeric":
            counts = psi.numeric_counts([float(v) for v in values], spec["edges"])
            bins = spec["edges"]
        else:
            counts = psi.categorical_counts([str(v) for v in values], spec["categories"])
            bins = spec["categories"]
        value = round(psi.psi(spec["shares"], counts), 4) if values else None
        total = sum(counts)
        out.append(
            {
                "feature": name,
                "kind": spec["kind"],
                "bins": bins,
                "reference_shares": spec["shares"],
                "window_shares": [round(c / total, 4) for c in counts] if total else [],
                "count": len(values),
                "missing": len(features) - len(values),
                "psi": value,
                "check": check(f"psi.{name}", value, len(values), THRESHOLDS["psi"]),
            }
        )
    return {
        "reference_id": ref["reference_id"],
        "reference_claims": ref["claims"],
        "claims_in_window": len(features),
        "features": out,
    }


# --- the report ---


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def _window_claim_features(db: Database, since: datetime, until: datetime) -> list[ClaimFeatures]:
    with db.session() as session:
        claims = list(
            session.scalars(
                select(Claim).where(Claim.created_at >= since, Claim.created_at < until)
            )
        )
        numbers = {c.policy_number for c in claims}
        schedules: dict[str, list[PolicySchedule]] = defaultdict(list)
        if numbers:
            for row in session.scalars(
                select(PolicySchedule).where(PolicySchedule.policy_number.in_(numbers))
            ):
                schedules[row.policy_number].append(row)
        out = []
        for claim in claims:
            schedule = next(
                (
                    s
                    for s in schedules.get(claim.policy_number, [])
                    if s.period_from <= claim.incident_date <= s.period_to
                ),
                None,
            )
            out.append(
                features_of(
                    incident_date=claim.incident_date,
                    reported_date=claim.reported_date,
                    incident_type=claim.incident_type,
                    estimate_inr=Decimal(claim.estimate_paise) / 100,
                    period_from=schedule.period_from if schedule else None,
                    vehicle_first_registered=(
                        schedule.vehicle_first_registered if schedule else None
                    ),
                    product_code=schedule.product_code if schedule else None,
                )
            )
    return out


def report(db: Database, since: datetime, until: datetime) -> dict[str, Any]:
    """Every metric of the window [since, until). Times are timezone-aware UTC."""
    start, end = _iso(since), _iso(until)
    with db.session() as session:
        spans = list(
            session.scalars(
                select(TraceSpan).where(
                    TraceSpan.name.in_((LLM_COMPLETE, LLM_EMBED)),
                    TraceSpan.started_at >= start,
                    TraceSpan.started_at < end,
                )
            )
        )
        traces = {s.trace_id for s in spans if s.name == LLM_COMPLETE}
        claims_touched = (
            len(
                set(
                    session.scalars(
                        select(TraceClaim.claim_id).where(TraceClaim.trace_id.in_(traces))
                    )
                )
            )
            if traces
            else 0
        )
        events = list(
            session.scalars(select(AuditEvent).where(AuditEvent.ts >= start, AuditEvent.ts < end))
        )
        assessments = select(CoverageAssessment.id).where(
            CoverageAssessment.created_at >= since, CoverageAssessment.created_at < until
        )
        results = list(
            session.scalars(
                select(CoverageResult).where(CoverageResult.assessment_id.in_(assessments))
            )
        )
        session.expunge_all()
    calls = model_calls(spans, claims_touched)
    stages = stage_outcomes(events)
    abstain = abstentions(events, results)
    denied = denials(events)
    drifted = drift(_window_claim_features(db, since, until))
    checks = [
        *calls["checks"],
        *(s["latency_check"] for s in calls["by_stage"]),
        *stages["checks"],
        *abstain["checks"],
        *denied["checks"],
        *(f["check"] for f in drifted["features"]),
    ]
    worst = Counter(c["status"] for c in checks)
    return {
        "window": {"since": start, "until": end},
        "summary": {
            "status": next((s for s in ("red", "amber") if worst[s]), "green"),
            "checks_by_status": dict(sorted(worst.items())),
        },
        "model_calls": calls,
        "stages": stages,
        "abstentions": abstain,
        "denials": denied,
        "drift": drifted,
        "checks": checks,
    }
