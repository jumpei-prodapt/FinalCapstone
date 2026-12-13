"""The recommendation, the reserve and the payout control around them, beyond the
acceptance tests: ADR-065 (the claim keeps its last reserve; a refusal is audited) and
ADR-066 (stages mark where they read the claim)."""

from __future__ import annotations

from app import audit
from app.db import Database
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.fraud import fixture
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    CLAIM,
    coverage_reply,
    evidence,
    extraction_reply,
    load_schedule,
    loaded_schedule,
    recommended,
    submitted_estimate,
)


def _claim_with_reserve(api: Api) -> str:
    claim_id = api.submitted_claim_id()
    api.load_wording()
    submitted_estimate(api, claim_id, fixture(CLAIM, "estimate.json"))
    loaded_schedule(api)
    assert recommended(api, claim_id)["reserve"]["amount"] == "179000.00"
    return claim_id


def _claim_reserve(api: Api, claim_id: str) -> str | None:
    reserve: str | None = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["reserve"]
    return reserve


def test_a_run_that_cannot_compute_the_reserve_keeps_the_claims_last_one(
    api: Api, db: Database
) -> None:
    """ADR-065 (owner): the schedule no longer covers the incident; the recommendation says
    so, but the claim keeps Rs 1,79,000 and a payout above it is still asked for grounds."""
    claim_id = _claim_with_reserve(api)
    loaded_schedule(api, period_to="2026-11-30")

    body = recommended(api, claim_id)

    assert body["reserve"] is None
    assert {"type": "missing_input", "id": "policy_schedule"} in evidence(
        body, "reserve_not_computed", "missing_input"
    )
    assert _claim_reserve(api, claim_id) == "179000.00"
    sets = [e for e in audit.events(db, claim_id) if e.action == "reserve.set"]
    assert len(sets) == 1, "only the run that computed a reserve set it"
    refused = api.propose(claim_id, "420000.00")
    assert refused.status_code == 409 and refused.json() == {"detail": "excess_reason_required"}


def test_a_refused_payout_is_audited_with_the_claim_and_no_amount(api: Api, db: Database) -> None:
    """ADR-065 (owner): the refusal is a denial row, as the other payout controls are."""
    claim_id = _claim_with_reserve(api)

    assert api.propose(claim_id, "420000.00").status_code == 409

    denied = [
        (e.action, e.outcome, e.reason, e.claim_id, e.target_id)
        for e in audit.events(db, claim_id)
        if e.outcome == "denied"
    ]
    assert denied == [("payment.request", "denied", "excess_reason_required", claim_id, None)]
    assert audit.verify_chain(db)


def test_a_code_within_the_reserve_is_recorded_in_the_audit_reason(api: Api, db: Database) -> None:
    claim_id = _claim_with_reserve(api)
    proposed = api.propose(claim_id, "100000.00", excess_reason_code="other")
    assert proposed.status_code == 201
    requested = [e.reason for e in audit.events(db, claim_id) if e.action == "payment.requested"]
    assert requested == ["route:adjuster;excess:other"]


def test_a_resent_proposal_is_a_replay_even_after_the_reserve_changed(api: Api) -> None:
    """The idempotency lookup comes before the reserve check: the same key and body give
    the payment first stored, also when a later run lowered the reserve below its amount."""
    claim_id = _claim_with_reserve(api)
    first = api.propose(claim_id, "170000.00", key="pay-replay-1")
    assert first.status_code == 201
    loaded_schedule(api, idv="100000.00")
    assert recommended(api, claim_id)["reserve"]["amount"] == "99000.00"

    again = api.propose(claim_id, "170000.00", key="pay-replay-1")

    assert again.status_code == 200
    assert again.json()["payment_id"] == first.json()["payment_id"]
    assert again.json()["reserve"] == "179000.00"


def test_the_same_schedule_again_changes_nothing_and_is_not_audited_again(
    api: Api, db: Database
) -> None:
    first, again = load_schedule(api), load_schedule(api)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == {**first.json(), "created": False}
    loaded = [e for e in audit.events(db) if e.action == "policy_schedule.loaded"]
    assert [e.reason for e in loaded] == ["created"]


def test_a_wording_version_without_a_rule_row_is_not_a_reserve(api: Api) -> None:
    """The schedule names a version the code has no deductible rule for: not computed."""
    claim_id = api.submitted_claim_id()
    api.load_wording()
    submitted_estimate(api, claim_id, fixture(CLAIM, "estimate.json"))
    loaded_schedule(api, wording_version="2027.1")

    body = recommended(api, claim_id)

    assert body["reserve"] is None
    assert {"type": "missing_input", "id": "policy_wording"} in evidence(
        body, "reserve_not_computed", "missing_input"
    )


def test_text_stages_mark_where_they_read_the_claim(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    """ADR-066: the completion rows of extraction and coverage carry read:<n>, a row number
    taken before the run read its inputs."""
    claim_id = api.submitted_claim_id()
    api.load_wording()
    email = api.uploaded("email", "accident.eml", free_text.cl_30418_email(), documents.EML)
    fake_llm.respond("extraction", extraction_reply(True))
    api.extracted(claim_id)
    fake_llm.respond("coverage", coverage_reply(str(email["document_id"]), "met"))
    api.assessed(claim_id)

    events = audit.events(db, claim_id)
    received = next(e.id for e in events if e.action == "document.received")
    for action in ("extraction.completed", "coverage.completed"):
        row = next(e for e in events if e.action == action)
        assert row.reason is not None and row.reason.startswith("read:")
        assert received <= int(row.reason.removeprefix("read:")) < row.id
