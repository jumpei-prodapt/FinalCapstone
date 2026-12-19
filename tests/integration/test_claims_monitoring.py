"""GET /monitoring/claims (ADR-179, W126): who may read it, the numbers it computes on a
fixed seed, an empty window, and that neither the report nor the logs hold a clear value.

The fixed seed writes rows straight into the tables, with fixed times, so each number
below is worked out by hand in the comments; the read time `NOW` is passed to the service.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI

from app import audit, users
from app.db import Database
from app.domain import ClaimStatus, PaymentStatus, Recommendation
from app.models import (
    Approval,
    Claim,
    InvestigationCase,
    LedgerEntry,
    Payee,
    PaymentRequest,
    RecommendationRun,
)
from app.monitoring import claims as claims_metrics
from harness.leak_scan import LeakScanner
from tests.support.api import STAFF, Api
from tests.support.copilot import sign_in_others
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim

PATH = "/monitoring/claims"
SCANNER = LeakScanner.from_file()
SINCE = datetime(2026, 12, 1, tzinfo=UTC)
NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


def at(day: int, hour: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, tzinfo=UTC)


def _report(api: Api, **params: str) -> dict[str, Any]:
    response = api.call("manager", "GET", f"{PATH}?{_query(params)}" if params else PATH)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _query(params: dict[str, str]) -> str:
    return "&".join(f"{k}={v}" for k, v in params.items())


def _checks(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["metric"]: c for c in body["checks"]}


# --- who may read it ---


@pytest.mark.parametrize("user", sorted(set(STAFF) - {"manager"}))
def test_every_staff_role_but_the_claims_manager_is_refused_and_audited(
    api: Api, db: Database, user: str
) -> None:
    refused = api.call(user, "GET", PATH)
    assert refused.status_code == 403, (user, refused.status_code)
    assert refused.json() == {"detail": "role"}
    rows = [e for e in audit.events(db) if e.action == "monitoring.claims_view"]
    assert [(r.actor, r.outcome, r.reason) for r in rows] == [(user, audit.DENIED, "role")]
    assert not any(e.action == "monitoring.claims_viewed" for e in audit.events(db))


def test_ai_ops_is_refused_it_reads_the_ai_report_only(api: Api, db: Database) -> None:
    api.tokens["ai_ops"] = users.create_user(db, "ai_ops", "ai_ops")
    assert api.call("ai_ops", "GET", PATH).status_code == 403
    assert api.call("ai_ops", "GET", "/monitoring/ai").status_code == 200


def test_parties_and_anonymous_callers_are_refused(api: Api, db: Database) -> None:
    sign_in_others(api, db)
    for user in ("claimant", "garage"):
        assert api.call(user, "GET", PATH).status_code == 403, user
    assert api.client.get(PATH).status_code == 401


def test_the_role_is_checked_before_the_window(api: Api) -> None:
    refused = api.call("adj_a", "GET", f"{PATH}?since=2026-12-16T00:00:00&until=2026-12-01")
    assert refused.status_code == 403


def test_the_manager_reads_it_and_the_read_is_audited(api: Api, db: Database) -> None:
    body = _report(api)
    assert body["summary"]["status"] in ("green", "amber", "red")
    reads = [
        (e.actor, e.outcome) for e in audit.events(db) if e.action == "monitoring.claims_viewed"
    ]
    assert reads == [("manager", audit.ALLOWED)]
    bad = api.call("manager", "GET", f"{PATH}?since=2026-12-16T00:00:00&until=2026-12-01")
    assert bad.status_code == 400 and bad.json() == {"detail": "window_empty"}


# --- an empty window ---


def test_an_empty_database_and_window_give_zeros_and_no_status(db: Database) -> None:
    body = claims_metrics.report(db, SINCE, NOW, now=NOW)
    assert body["claims"] == {
        "total": 0,
        "open": 0,
        "by_status": {s.value: 0 for s in ClaimStatus},
        "received_in_window": 0,
    }
    assert body["held"]["count"] == 0 and body["held"]["oldest_age_hours"] is None
    assert body["cycle_times"]["intake_to_recommendation"] == {
        "claims": 0,
        "reached": 0,
        "pending": 0,
        "p50_hours": None,
        "p95_hours": None,
    }
    assert body["recommendations"]["fast_track_rate"] is None
    statuses = {c["metric"]: c["status"] for c in body["checks"]}
    assert statuses["held_oldest_hours"] == "no_data"
    assert statuses["intake_to_payout_p95_hours"] == "no_data"
    assert statuses["approvals_beyond_authority"] == "green"  # 0 breaches is a value
    assert body["summary"]["status"] == "green"


def test_a_window_before_any_claim_counts_no_flow_but_keeps_the_queue(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(db, monkeypatch)
    body = claims_metrics.report(db, at(1) - timedelta(days=60), at(1) - timedelta(days=30), NOW)
    assert body["claims"]["received_in_window"] == 0
    assert body["recommendations"]["runs"] == 0
    assert body["approvals"]["window"]["requests"] == 0
    # The state part does not depend on the window.
    assert body["claims"]["open"] == 3 and body["held"]["count"] == 2


# --- the numbers on a fixed seed ---


def _claim(claim_id: str, status: ClaimStatus, created: datetime) -> Claim:
    n = claim_id[-3:]
    return Claim(
        claim_id=claim_id,
        policy_number=f"POL-TOKEN-{n}",
        incident_date=date(2026, 11, 28),
        reported_date=date(2026, 11, 29),
        incident_type="collision",
        location="[LOC_TOKEN]",
        description="Rear bumper damaged.",
        vehicle_reg=f"REG-TOKEN-{n}",
        vin=f"VIN-TOKEN-{n}",
        estimate_paise=10_000_000,
        status=status,
        claimant_name=f"NAME-TOKEN-{n}",
        claimant_phone=f"PHONE-TOKEN-{n}",
        claimant_email=f"EMAIL-TOKEN-{n}",
        claimant_address=f"ADDR-TOKEN-{n}",
        claimant_licence=f"DL-TOKEN-{n}",
        created_at=created,
    )


def _run(claim_id: str, recommendation: Recommendation, created: datetime) -> RecommendationRun:
    return RecommendationRun(
        recommendation_id=str(uuid.uuid4()),
        claim_id=claim_id,
        recommendation=recommendation,
        rules_version="test",
        result="{}",
        created_by="adj_a",
        created_at=created,
    )


def _payment(
    payment_id: str,
    claim_id: str,
    status: PaymentStatus,
    role: str,
    created: datetime,
    updated: datetime,
    hold: str | None = None,
) -> PaymentRequest:
    return PaymentRequest(
        payment_id=payment_id,
        claim_id=claim_id,
        amount_paise=10_000_000,
        reason="Garage estimate",
        policy_clause="OD-2.1",
        status=status,
        requested_by="adj_a",
        required_role=role,
        hold_reason=hold,
        created_at=created,
        updated_at=updated,
    )


def _audit_at(db: Database, moment: datetime, monkeypatch: pytest.MonkeyPatch, **row: Any) -> None:
    monkeypatch.setattr(audit, "utcnow", lambda: moment)
    with db.session() as session:
        audit.record(session, actor="adj_a", **row)
    monkeypatch.undo()


def _seed(db: Database, monkeypatch: pytest.MonkeyPatch | None = None) -> None:
    """Five claims; four received in the window [SINCE, NOW)."""
    with db.session() as session:
        session.add_all(
            [
                _claim("CL-70001", ClaimStatus.PAID, at(1)),
                _claim("CL-70002", ClaimStatus.IN_REVIEW, at(2)),
                _claim("CL-70003", ClaimStatus.INVESTIGATION, at(3)),
                _claim("CL-70004", ClaimStatus.RECEIVED, at(4)),
                _claim("CL-69999", ClaimStatus.CLOSED, datetime(2026, 11, 20, tzinfo=UTC)),
            ]
        )
        session.flush()
        session.add_all(
            [
                _run("CL-70001", Recommendation.FAST_TRACK, at(1, 2)),  # 2 h after intake
                _run("CL-70002", Recommendation.STANDARD_REVIEW, at(2, 10)),  # 10 h
                _run("CL-70003", Recommendation.STANDARD_REVIEW, at(4, 1)),  # 25 h, replaced
                _run("CL-70003", Recommendation.REFER_TO_INVESTIGATION, at(4, 6)),
                _run("CL-69999", Recommendation.FAST_TRACK, datetime(2026, 11, 20, 5, tzinfo=UTC)),
            ]
        )
        session.add_all(
            [
                _payment("P1", "CL-70001", PaymentStatus.PAID, "adjuster", at(1, 3), at(3, 2)),
                _payment(
                    "P2", "CL-70002", PaymentStatus.PROPOSED, "senior_adjuster", at(10), at(10)
                ),
                _payment(
                    "P3",
                    "CL-70003",
                    PaymentStatus.HELD,
                    "claims_manager",
                    at(6),
                    at(8, 12),
                    hold="open_investigation",
                ),
            ]
        )
        session.flush()
        session.add(
            Approval(
                payment_id="P1",
                approver="adj_b",
                approver_role="adjuster",
                amount_paise=10_000_000,
                payee_version=1,
                terms_mac="0" * 64,
                created_at=at(1, 4),
            )
        )
        session.add(
            LedgerEntry(
                payment_id="P1",
                claim_id="CL-70001",
                amount_paise=10_000_000,
                payee_token="ACCT-TOKEN-001",
                payee_version=1,
                executed_at=at(3, 2),  # 50 h after intake
            )
        )
        session.add(
            Payee(
                claim_id="CL-70004",
                version=2,
                account_token="ACCT-TOKEN-004",
                ifsc_token="IFSC-TOKEN-004",
                holder_token="HOLDER-TOKEN-004",
                verification="pending_verification",
                created_by="adj_a",
                created_at=at(10, 6),  # 6 h before NOW
                status="pending_verification",
            )
        )
        session.add(
            InvestigationCase(
                case_id=str(uuid.uuid4()),
                claim_id="CL-70003",
                status="open",
                reason_code="inflated_estimate",
                opened_by="senior",
                opened_at=at(5, 12),  # 120 h before NOW
            )
        )
    if monkeypatch is not None:
        _audit_at(
            db,
            at(9, 12),  # 24 h before NOW
            monkeypatch,
            action="coverage.held",
            claim_id="CL-70002",
            reason="llm_unavailable",
        )
        _audit_at(db, at(4, 2), monkeypatch, action="extraction.completed", claim_id="CL-70004")


@pytest.fixture
def seeded(db: Database, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    _seed(db, monkeypatch)
    return claims_metrics.report(db, SINCE, NOW, now=NOW)


def test_claims_by_status_and_stage_state(seeded: dict[str, Any]) -> None:
    assert seeded["claims"]["total"] == 5
    assert seeded["claims"]["open"] == 3  # paid and closed are out of the queue
    assert seeded["claims"]["received_in_window"] == 4
    by_status = seeded["claims"]["by_status"]
    assert (by_status["paid"], by_status["in_review"], by_status["investigation"]) == (1, 1, 1)
    assert (by_status["received"], by_status["closed"], by_status["approved"]) == (1, 1, 0)
    stages = {s["stage"]: s for s in seeded["stages"]["by_stage"]}
    assert stages["coverage"] == {
        "stage": "coverage",
        "completed": 0,
        "held": 1,
        "stale": 0,
        "not_run": 2,
    }
    assert (stages["extraction"]["completed"], stages["extraction"]["not_run"]) == (1, 2)


def test_held_backlog_by_reason_with_the_oldest_age(seeded: dict[str, Any]) -> None:
    held = seeded["held"]
    assert held["count"] == 2
    assert held["by_reason"] == {"coverage:llm_unavailable": 1, "payment:open_investigation": 1}
    assert held["oldest_age_hours"] == 48.0  # P3 held since 8 Dec 12:00
    assert held["oldest_claim_ids"] == ["CL-70003", "CL-70002"]
    assert _checks(seeded)["held_oldest_hours"]["status"] == "amber"  # 24 <= 48 < 72


def test_cycle_times(seeded: dict[str, Any]) -> None:
    to_rec = seeded["cycle_times"]["intake_to_recommendation"]
    # First run per claim: 2 h, 10 h, 25 h; CL-70004 has none yet; CL-69999 is outside.
    assert to_rec == {"claims": 4, "reached": 3, "pending": 1, "p50_hours": 10.0, "p95_hours": 25.0}
    to_pay = seeded["cycle_times"]["intake_to_payout"]
    assert to_pay == {"claims": 4, "reached": 1, "pending": 3, "p50_hours": 50.0, "p95_hours": 50.0}
    checks = _checks(seeded)
    assert checks["intake_to_recommendation_p95_hours"]["status"] == "low_volume"  # 3 < 5


def test_the_recommendation_mix_uses_each_claims_latest_run_in_the_window(
    seeded: dict[str, Any],
) -> None:
    mix = seeded["recommendations"]
    assert mix["runs"] == 4
    assert mix["claims"] == 3
    assert mix["by_recommendation"] == {
        "fast_track": 1,
        "standard_review": 1,
        "refer_to_investigation": 1,
    }
    assert mix["fast_track_rate"] == 0.3333
    assert mix["refer_to_investigation_rate"] == 0.3333


def test_approvals_pending_and_payouts_that_needed_a_higher_authority(
    seeded: dict[str, Any],
) -> None:
    pending = seeded["approvals"]["pending"]
    assert pending["count"] == 1
    assert pending["by_required_role"] == {
        "adjuster": 0,
        "senior_adjuster": 1,
        "claims_manager": 0,
        "committee": 0,
    }
    assert pending["oldest_age_hours"] == 12.0
    assert pending["oldest_claim_ids"] == ["CL-70002"]
    window = seeded["approvals"]["window"]
    assert window["requests"] == 3
    assert window["above_adjuster_authority"] == 2
    assert window["above_adjuster_share"] == 0.6667
    assert (window["paid_in_window_requests"], window["paid_above_adjuster_authority"]) == (1, 0)
    assert (window["approvals"], window["approvals_beyond_authority"]) == (1, 0)
    assert window["self_approvals"] == 0


def test_payee_changes_and_investigations_waiting(seeded: dict[str, Any]) -> None:
    payee = seeded["payee_changes_on_hold"]
    assert payee["count"] == 1 and payee["oldest_age_hours"] == 6.0
    assert payee["by_reason"] == {"pending_verification": 1}
    cases = seeded["open_investigations"]
    assert cases["count"] == 1 and cases["oldest_age_hours"] == 120.0
    assert cases["by_reason"] == {"inflated_estimate": 1}
    assert cases["oldest_claim_ids"] == ["CL-70003"]
    assert _checks(seeded)["investigation_open_oldest_hours"]["status"] == "green"


def test_the_summary_is_the_worst_check(seeded: dict[str, Any]) -> None:
    assert seeded["summary"]["status"] == "amber"
    assert seeded["window"] == {"since": SINCE.isoformat(), "until": NOW.isoformat()}
    assert seeded["as_of"] == NOW.isoformat()


def test_an_approval_beyond_authority_or_by_the_requester_is_red(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(db, monkeypatch)
    with db.session() as session:
        for approver, role, paise in (
            ("adj_b", "adjuster", 30_000_000),
            ("adj_a", "senior_adjuster", 100),
        ):
            session.add(
                Approval(
                    payment_id="P2",
                    approver=approver,
                    approver_role=role,
                    amount_paise=paise,
                    payee_version=1,
                    terms_mac="0" * 64,
                    created_at=at(10),
                )
            )
    body = claims_metrics.report(db, SINCE, NOW, now=NOW)
    window = body["approvals"]["window"]
    assert (window["approvals_beyond_authority"], window["self_approvals"]) == (1, 1)
    checks = _checks(body)
    assert checks["approvals_beyond_authority"]["status"] == "red"
    assert checks["self_approvals"]["status"] == "red"
    assert body["summary"]["status"] == "red"


# --- no clear value in the report or the logs ---


def test_the_report_and_its_logs_hold_no_canary_value(
    app: FastAPI, api: Api, fake_llm: FakeLLM, log_capture: Any
) -> None:
    # A claim filed with the canary form, through the API, with a recommendation behind it.
    claim_id = prepared_claim(api, app, fake_llm, coverage="met", damage=None).claim_id
    assert api.call("adj_a", "POST", f"/claims/{claim_id}/recommendation").status_code in (
        200,
        201,
    )
    log_capture.records.clear()
    body = _report(api, hours="48")
    assert body["claims"]["received_in_window"] >= 1
    text = json.dumps(body)
    assert not SCANNER.scan(text, "report"), "clear values in the report"
    assert not SCANNER.scan_many(log_capture.texts()), "clear values in the logs"
    assert any(r.getMessage() == "monitoring.claims_viewed" for r in log_capture.records)
    # Ids and codes only: no token of the claim's personal fields either.
    for field in ("TOKEN", "@"):
        assert field not in text
