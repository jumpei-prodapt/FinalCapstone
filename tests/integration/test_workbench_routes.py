"""Access tests for the workbench's read-only routes (ADR-098): a claim's audit trail and
its investigation cases. Allowed roles read; others get 403 `role` with an audit row and
no data; a party gets the same refusal on its own claim; an allowed read is audited."""

from __future__ import annotations

import pytest

from app import audit
from app.db import Database
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others


def _rows(db: Database, action: str, actor: str, outcome: str) -> list[audit.AuditEvent]:
    return [
        e for e in audit.events(db) if (e.action, e.actor, e.outcome) == (action, actor, outcome)
    ]


@pytest.mark.parametrize("user", ["senior", "manager", "investigator"])
def test_overseeing_roles_read_the_claims_audit_trail(api: Api, db: Database, user: str) -> None:
    claim_id = api.submitted_claim_id()
    response = api.call(user, "GET", f"/claims/{claim_id}/audit")
    assert response.status_code == 200
    rows = response.json()
    assert rows, "the claim's intake is in its trail"
    assert all(
        set(r) == {"seq", "ts", "actor", "action", "outcome", "target_id", "reason"} for r in rows
    )
    assert [r["seq"] for r in rows] == sorted(r["seq"] for r in rows)
    assert _rows(db, "audit.viewed", user, "allowed"), "an allowed read is audited"


@pytest.mark.parametrize("user", ["intake", "adj_a", "settlement"])
def test_other_staff_cannot_read_the_audit_trail(api: Api, db: Database, user: str) -> None:
    claim_id = api.submitted_claim_id()
    response = api.call(user, "GET", f"/claims/{claim_id}/audit")
    assert response.status_code == 403
    assert response.json() == {"detail": "role"}
    [row] = _rows(db, "audit.view", user, "denied")
    assert (row.claim_id, row.reason) == (claim_id, "role")


@pytest.mark.parametrize("party", ["garage", "claimant"])
def test_a_linked_party_reads_neither_route(api: Api, db: Database, party: str) -> None:
    claim_id = api.submitted_claim_id()
    sign_in_others(api, db)
    link_party(api, claim_id, party)
    for path, action in (("audit", "audit.view"), ("investigations", "investigation.list")):
        response = api.call(party, "GET", f"/claims/{claim_id}/{path}")
        assert response.status_code == 403, path
        assert response.json() == {"detail": "role"}
        actor = {"garage": "garage_partner", "claimant": "claimant_user"}[party]
        assert _rows(db, action, actor, "denied"), action


def test_a_refused_caller_learns_nothing_about_unknown_claims(api: Api) -> None:
    for path in ("audit", "investigations"):
        assert api.call("intake", "GET", f"/claims/CL-99999/{path}").status_code == 403
        assert api.call("manager", "GET", f"/claims/CL-99999/{path}").status_code == 404


def test_staff_see_an_open_case_and_the_read_is_audited(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    opened = api.open_investigation(claim_id)
    assert opened.status_code == 201
    for user in ("adj_a", "senior", "manager", "investigator"):
        response = api.call(user, "GET", f"/claims/{claim_id}/investigations")
        assert response.status_code == 200, user
        [case] = response.json()
        assert case["case_id"] == opened.json()["case_id"]
        assert (case["status"], case["reason_code"], case["opened_by"]) == (
            "open",
            "photo_reuse",
            "investigator",
        )
        assert _rows(db, "investigation.listed", user, "allowed"), user
    assert api.call("intake", "GET", f"/claims/{claim_id}/investigations").status_code == 403


def test_reading_the_routes_does_not_make_a_stage_stale() -> None:
    from app.recommendation import INPUT_ACTIONS

    assert "audit.viewed" not in INPUT_ACTIONS
    assert "investigation.listed" not in INPUT_ACTIONS
