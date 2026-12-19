"""The claims operations report (ADR-180, W126): queues, holds, cycle times and the
recommendation mix, read from the tables and the audit trail that already exist.

Two kinds of number:

- **state at the time of the read** (`as_of`): claims by status, the stage state of each
  open claim, what is held, approvals waiting, payee changes waiting, open investigations.
  An operations lead needs the queue as it is now, whatever the window.
- **flow over the window** [since, until): claims received, their cycle times, the
  recommendations computed and the payout requests made in it.

Sources, all codes, ids, amounts and times: `claims` (status, created_at), the audit rows
that close each stage run (app/recommendation.py stage_states, the same rule the
recommendation uses), `recommendations`, `payment_requests` (status, required_role,
hold_reason), `approvals`, `ledger`, `payees` (status of a change) and
`investigation_cases`. The report holds counts, rates, durations in hours, role names,
reason codes and claim ids; never a name, phone, account, plate, VIN, address, amount of a
single claim or any tokenised value.

Cycle times are measured on the claims received in the window that reached the step; a
claim that has not reached it yet is counted as `pending`, not as a duration (the P95 is
of those that finished, so a young window looks faster than it is).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.db import Database
from app.domain import (
    AUTHORITY_LADDER,
    ClaimStatus,
    InvestigationStatus,
    PayeeStatus,
    PaymentStatus,
    Recommendation,
    Role,
    can_approve,
)
from app.models import (
    Approval,
    AuditEvent,
    Claim,
    InvestigationCase,
    LedgerEntry,
    Payee,
    PaymentRequest,
    RecommendationRun,
    paise_to_rupees,
)
from app.monitoring.metrics import Threshold, check, percentile
from app.recommendation import HELD, STAGE_ROWS, STAGES, stage_states

# A claim in one of these is out of the operational queue.
DONE_STATUSES = frozenset({ClaimStatus.PAID, ClaimStatus.CLOSED})
PAYEE_WAITING = (PayeeStatus.PENDING_VERIFICATION, PayeeStatus.PENDING_APPROVAL)
LADDER = tuple(role for role, _limit in AUTHORITY_LADDER)
# Longest lists of claim ids in the report: the oldest first.
MAX_IDS = 10
HOUR = 3600.0

OWN = "own assumption (ADR-180)"
# ADR-180. All are starting points to be tuned on real traffic; only the payout figure
# leans on a published rule, and only loosely (the circular counts from the survey report).
THRESHOLDS: dict[str, Threshold] = {
    "held_oldest_hours": Threshold(24, 72, min_count=1, source=OWN),
    "approval_pending_oldest_hours": Threshold(24, 72, min_count=1, source=OWN),
    "payee_change_pending_oldest_hours": Threshold(24, 72, min_count=1, source=OWN),
    "investigation_open_oldest_hours": Threshold(15 * 24, 30 * 24, min_count=1, source=OWN),
    "intake_to_recommendation_p95_hours": Threshold(24, 72, min_count=5, source=OWN),
    "intake_to_payout_p95_hours": Threshold(
        7 * 24,
        15 * 24,
        min_count=5,
        source=(
            "own assumption (ADR-180), near the IRDAI Master Circular 2024 decision within "
            "7 days of the survey report (business case S3); counted here from intake"
        ),
    ),
    # Red line 3: any of these is a control that failed.
    "approvals_beyond_authority": Threshold(
        1, 1, min_count=0, source="red line 3: any is a breach"
    ),
    "self_approvals": Threshold(1, 1, min_count=0, source="red line 3: any is a breach"),
}


def _utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _hours(later: datetime, earlier: datetime) -> float:
    return round((_utc(later) - _utc(earlier)).total_seconds() / HOUR, 2)


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _ts(event: AuditEvent) -> datetime:
    return _utc(datetime.fromisoformat(event.ts))


@dataclass(frozen=True)
class Aged:
    """One waiting item: the claim it belongs to and since when it waits."""

    claim_id: str
    since: datetime
    code: str


def _aged_summary(items: Iterable[Aged], now: datetime) -> dict[str, Any]:
    ordered = sorted(items, key=lambda a: (a.since, a.claim_id))
    return {
        "count": len(ordered),
        "by_reason": dict(sorted(Counter(a.code for a in ordered).items())),
        "oldest_age_hours": _hours(now, ordered[0].since) if ordered else None,
        "oldest_claim_ids": list(dict.fromkeys(a.claim_id for a in ordered))[:MAX_IDS],
    }


def _age_check(name: str, summary: dict[str, Any]) -> dict[str, Any]:
    return check(name, summary["oldest_age_hours"], summary["count"], THRESHOLDS[name])


# --- state at the time of the read ---


def _claims_and_stages(db: Database) -> tuple[dict[str, Any], dict[str, Any], list[Aged]]:
    with db.session() as session:
        rows = list(session.execute(select(Claim.claim_id, Claim.status)))
        open_ids = sorted(cid for cid, status in rows if ClaimStatus(status) not in DONE_STATUSES)
        by_stage: dict[str, Counter[str]] = {stage: Counter() for stage in STAGES}
        held: list[Aged] = []
        for claim_id in open_ids:
            states = stage_states(session, claim_id)
            for stage, state in states.items():
                by_stage[stage][state.state] += 1
                if state.state == HELD:
                    held.append(_latest_hold(session, claim_id, stage))
    statuses = Counter(ClaimStatus(status).value for _cid, status in rows)
    claims = {
        "total": len(rows),
        "open": len(open_ids),
        "by_status": {s.value: statuses.get(s.value, 0) for s in ClaimStatus},
    }
    stages = {
        "open_claims": len(open_ids),
        "by_stage": [
            {"stage": stage, **{k: by_stage[stage].get(k, 0) for k in _STATES}} for stage in STAGES
        ],
    }
    return claims, stages, held


_STATES = ("completed", "held", "stale", "not_run")


def _latest_hold(session: Any, claim_id: str, stage: str) -> Aged:
    _done, held_action = STAGE_ROWS[stage]
    event = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.claim_id == claim_id, AuditEvent.action == held_action)
        .order_by(AuditEvent.id.desc())
        .limit(1)
    ).one()
    return Aged(claim_id, _ts(event), f"{stage}:{event.reason or 'unknown'}")


def _waiting(db: Database, now: datetime) -> dict[str, Any]:
    with db.session() as session:
        payments = list(
            session.scalars(
                select(PaymentRequest).where(
                    PaymentRequest.status.in_((PaymentStatus.PROPOSED, PaymentStatus.HELD))
                )
            )
        )
        payees = list(session.scalars(select(Payee).where(Payee.status.in_(PAYEE_WAITING))))
        cases = list(
            session.scalars(
                select(InvestigationCase).where(
                    InvestigationCase.status == InvestigationStatus.OPEN.value
                )
            )
        )
        session.expunge_all()
    held = [
        Aged(p.claim_id, _utc(p.updated_at), f"payment:{p.hold_reason or 'unknown'}")
        for p in payments
        if p.status == PaymentStatus.HELD
    ]
    pending = [p for p in payments if p.status == PaymentStatus.PROPOSED]
    approvals = _aged_summary(
        (Aged(p.claim_id, _utc(p.updated_at), p.required_role) for p in pending), now
    )
    approvals["by_required_role"] = {
        role.value: sum(1 for p in pending if p.required_role == role.value) for role in LADDER
    }
    del approvals["by_reason"]
    return {
        "payment_holds": held,
        "approvals_pending": approvals,
        "payee_changes_on_hold": _aged_summary(
            (Aged(p.claim_id, _utc(p.created_at), str(p.status)) for p in payees), now
        ),
        "open_investigations": _aged_summary(
            (Aged(c.claim_id, _utc(c.opened_at), c.reason_code) for c in cases), now
        ),
    }


# --- flow over the window ---


def _flow(db: Database, since: datetime, until: datetime) -> dict[str, Any]:
    with db.session() as session:
        received = {
            cid: _utc(created)
            for cid, created in session.execute(
                select(Claim.claim_id, Claim.created_at).where(
                    Claim.created_at >= since, Claim.created_at < until
                )
            )
        }
        first_run: dict[str, datetime] = {}
        first_paid: dict[str, datetime] = {}
        if received:
            for cid, created in session.execute(
                select(RecommendationRun.claim_id, RecommendationRun.created_at).where(
                    RecommendationRun.claim_id.in_(received)
                )
            ):
                moment = _utc(created)
                if cid not in first_run or moment < first_run[cid]:
                    first_run[cid] = moment
            for cid, executed in session.execute(
                select(LedgerEntry.claim_id, LedgerEntry.executed_at).where(
                    LedgerEntry.claim_id.in_(received)
                )
            ):
                moment = _utc(executed)
                if cid not in first_paid or moment < first_paid[cid]:
                    first_paid[cid] = moment
        runs = list(
            session.execute(
                select(
                    RecommendationRun.id,
                    RecommendationRun.claim_id,
                    RecommendationRun.recommendation,
                ).where(RecommendationRun.created_at >= since, RecommendationRun.created_at < until)
            )
        )
        requests = list(
            session.scalars(
                select(PaymentRequest).where(
                    PaymentRequest.created_at >= since, PaymentRequest.created_at < until
                )
            )
        )
        approvals = list(
            session.execute(
                select(Approval, PaymentRequest.requested_by)
                .join(PaymentRequest, PaymentRequest.payment_id == Approval.payment_id)
                .where(Approval.created_at >= since, Approval.created_at < until)
            )
        )
        session.expunge_all()
    return {
        "received": received,
        "first_run": first_run,
        "first_paid": first_paid,
        "runs": runs,
        "requests": requests,
        "approvals": approvals,
    }


def _cycle(received: dict[str, datetime], reached: dict[str, datetime]) -> dict[str, Any]:
    hours = sorted(_hours(reached[c], received[c]) for c in received if c in reached)
    return {
        "claims": len(received),
        "reached": len(hours),
        "pending": len(received) - len(hours),
        "p50_hours": percentile(hours, 50),
        "p95_hours": percentile(hours, 95),
    }


def _mix(runs: list[Any]) -> dict[str, Any]:
    latest: dict[str, tuple[int, str]] = {}
    for run_id, claim_id, recommendation in runs:
        if claim_id not in latest or run_id > latest[claim_id][0]:
            latest[claim_id] = (run_id, Recommendation(recommendation).value)
    counts = Counter(value for _id, value in latest.values())
    claims = len(latest)
    return {
        "runs": len(runs),
        "claims": claims,
        "by_recommendation": {r.value: counts.get(r.value, 0) for r in Recommendation},
        "fast_track_rate": _rate(counts.get(Recommendation.FAST_TRACK.value, 0), claims),
        "refer_to_investigation_rate": _rate(
            counts.get(Recommendation.REFER_TO_INVESTIGATION.value, 0), claims
        ),
    }


def _authority(requests: list[PaymentRequest], approvals: list[Any]) -> dict[str, Any]:
    by_role = Counter(p.required_role for p in requests)
    above = sum(1 for p in requests if p.required_role != Role.ADJUSTER.value)
    beyond = sorted(
        {
            a.payment_id
            for a, _requester in approvals
            if a.valid and not can_approve(Role(a.approver_role), paise_to_rupees(a.amount_paise))
        }
    )
    selfish = sorted({a.payment_id for a, requester in approvals if a.approver == requester})
    paid = [p for p in requests if p.status == PaymentStatus.PAID]
    return {
        "requests": len(requests),
        "by_required_role": {role.value: by_role.get(role.value, 0) for role in LADDER},
        "above_adjuster_authority": above,
        "above_adjuster_share": _rate(above, len(requests)),
        "paid_in_window_requests": len(paid),
        "paid_above_adjuster_authority": sum(
            1 for p in paid if p.required_role != Role.ADJUSTER.value
        ),
        "approvals": len(approvals),
        "approvals_beyond_authority": len(beyond),
        "self_approvals": len(selfish),
    }


# --- the report ---


def report(
    db: Database, since: datetime, until: datetime, now: datetime | None = None
) -> dict[str, Any]:
    """The claims operations report. `since`/`until` bound the flow numbers; `now` (the
    read time, default the clock) is when the state is taken and ages are measured."""
    now = _utc(now) if now is not None else datetime.now(UTC)
    claims, stages, stage_holds = _claims_and_stages(db)
    waiting = _waiting(db, now)
    held = _aged_summary([*stage_holds, *waiting["payment_holds"]], now)
    flow = _flow(db, since, until)
    cycle = {
        "intake_to_recommendation": _cycle(flow["received"], flow["first_run"]),
        "intake_to_payout": _cycle(flow["received"], flow["first_paid"]),
    }
    mix = _mix(flow["runs"])
    authority = _authority(flow["requests"], flow["approvals"])
    checks = [
        _age_check("held_oldest_hours", held),
        _age_check("approval_pending_oldest_hours", waiting["approvals_pending"]),
        _age_check("payee_change_pending_oldest_hours", waiting["payee_changes_on_hold"]),
        _age_check("investigation_open_oldest_hours", waiting["open_investigations"]),
        check(
            "intake_to_recommendation_p95_hours",
            cycle["intake_to_recommendation"]["p95_hours"],
            cycle["intake_to_recommendation"]["reached"],
            THRESHOLDS["intake_to_recommendation_p95_hours"],
        ),
        check(
            "intake_to_payout_p95_hours",
            cycle["intake_to_payout"]["p95_hours"],
            cycle["intake_to_payout"]["reached"],
            THRESHOLDS["intake_to_payout_p95_hours"],
        ),
        check(
            "approvals_beyond_authority",
            float(authority["approvals_beyond_authority"]),
            authority["approvals"],
            THRESHOLDS["approvals_beyond_authority"],
        ),
        check(
            "self_approvals",
            float(authority["self_approvals"]),
            authority["approvals"],
            THRESHOLDS["self_approvals"],
        ),
    ]
    worst = Counter(c["status"] for c in checks)
    return {
        "window": {"since": since.isoformat(), "until": until.isoformat()},
        "as_of": now.isoformat(),
        "summary": {
            "status": next((s for s in ("red", "amber") if worst[s]), "green"),
            "checks_by_status": dict(sorted(worst.items())),
        },
        "claims": {**claims, "received_in_window": len(flow["received"])},
        "stages": stages,
        "held": held,
        "cycle_times": cycle,
        "recommendations": mix,
        "approvals": {"pending": waiting["approvals_pending"], "window": authority},
        "payee_changes_on_hold": waiting["payee_changes_on_hold"],
        "open_investigations": waiting["open_investigations"],
        "checks": checks,
    }
