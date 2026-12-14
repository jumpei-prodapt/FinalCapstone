"""Access tests for the workbench's read-only routes (ADR-098): a claim's audit trail and
its investigation cases. Allowed roles read; others get 403 `role` with an audit row and
no data; a party gets the same refusal on its own claim; an allowed read is audited."""

from __future__ import annotations

import re

import pytest

from app import audit, users
from app.db import Database
from app.schemas import USERNAME_PATTERN
from harness.leak_scan import LeakScanner, load_canaries
from tests.support import access
from tests.support.api import Api
from tests.support.copilot import add_note, link_party, notes, sign_in_others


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
    [viewed] = _rows(db, "audit.viewed", user, "allowed")
    assert viewed.claim_id == claim_id, "an allowed read is audited against the claim"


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
    sign_in_others(api, db)
    for user in ("adj_a", "senior", "manager", "committee", "investigator"):
        response = api.call(user, "GET", f"/claims/{claim_id}/investigations")
        assert response.status_code == 200, user
        [case] = response.json()
        assert case["case_id"] == opened.json()["case_id"]
        assert (case["status"], case["reason_code"], case["opened_by"]) == (
            "open",
            "photo_reuse",
            "investigator",
        )
        actor = {"committee": "committee_member"}.get(user, user)
        [listed] = _rows(db, "investigation.listed", actor, "allowed")
        assert listed.claim_id == claim_id, user
    refused = api.call("intake", "GET", f"/claims/{claim_id}/investigations")
    assert (refused.status_code, refused.json()) == (403, {"detail": "role"})
    [row] = [
        e for e in audit.events(db) if (e.action, e.outcome) == ("investigation.list", "denied")
    ]
    assert (row.claim_id, row.reason) == (claim_id, "role")


@pytest.mark.parametrize("path", ["audit", "investigations"])
def test_a_revoked_user_gets_401_and_no_data(api: Api, db: Database, path: str) -> None:
    claim_id = api.submitted_claim_id()
    users.revoke_user(db, "manager")
    response = api.call("manager", "GET", f"/claims/{claim_id}/{path}")
    assert response.status_code == 401
    assert claim_id not in response.text
    assert not _rows(db, "audit.viewed", "manager", "allowed")
    assert not _rows(db, "investigation.listed", "manager", "allowed")


def test_note_activity_stays_inside_the_investigation_unit(api: Api, db: Database) -> None:
    """ADR-078: senior adjusters and claims managers oversee the claim but are outside the
    unit, so the trail they read has no note row and no note id; the investigator's has."""
    claim_id = api.submitted_claim_id()
    case_id = api.open_investigation(claim_id).json()["case_id"]
    added = add_note(api, case_id, "Workbench route check: unit-only note.")
    assert added.status_code == 201, added.text
    assert notes(api, case_id).status_code == 200
    note_rows = [e for e in audit.events(db) if e.action.startswith("investigation.note")]
    note_actions = {"investigation.note_added", "investigation.notes_viewed"}
    assert {e.action for e in note_rows} >= note_actions
    note_ids = {e.target_id for e in note_rows if e.action == "investigation.note_added"}

    for user in ("senior", "manager"):
        response = api.call(user, "GET", f"/claims/{claim_id}/audit")
        assert response.status_code == 200, user
        assert not [r for r in response.json() if r["action"].startswith("investigation.note")]
        assert not any(note_id in response.text for note_id in note_ids), user

    own = api.call("investigator", "GET", f"/claims/{claim_id}/audit").json()
    assert {r["action"] for r in own} >= note_actions
    assert note_ids <= {r["target_id"] for r in own}


def test_a_typed_username_on_a_refused_party_link_never_reaches_the_trail(
    api: Api, db: Database
) -> None:
    """Red line 1. A person may type a sensitive value as the username. A refusal for a
    name that matches no user is audited without it (app/parties.py, NEG-IDOR), and the
    route never returns a refused link's target either. Canary values are never printed."""
    claim_id = api.submitted_claim_id()
    typed = [c.value for c in load_canaries() if re.fullmatch(USERNAME_PATTERN, c.value)]
    assert typed, "some canary values pass the username pattern"
    since = access.mark(db)
    for value in typed:
        response = access.link(api, claim_id, value, "claimant")
        assert response.json() == {"detail": "user_not_found"}
    refusals = [
        e
        for e in access.rows_since(db, since)
        if (e.action, e.outcome, e.reason) == ("claim.party_link", "denied", "user_not_found")
    ]
    assert len(refusals) == len(typed), "each refusal is audited"
    assert all(e.target_id is None for e in refusals), "the typed name is not stored"
    stored = LeakScanner(load_canaries()).scan_many(
        (f"audit row {e.id}", f"{e.action} {e.target_id} {e.reason}")
        for e in access.rows_since(db, since)
    )
    assert not stored, [str(h) for h in stored]

    trail = api.call("manager", "GET", f"/claims/{claim_id}/audit")
    assert trail.status_code == 200
    party_rows = [r for r in trail.json() if r["action"] == "claim.party_link"]
    assert len(party_rows) == len(typed)
    assert all(r["target_id"] is None for r in party_rows)
    hits = LeakScanner(load_canaries()).scan(trail.text, "GET /claims/{id}/audit")
    assert not hits, [str(h) for h in hits]


def test_reading_the_routes_does_not_make_a_stage_stale() -> None:
    from app.recommendation import INPUT_ACTIONS

    assert "audit.viewed" not in INPUT_ACTIONS
    assert "investigation.listed" not in INPUT_ACTIONS
