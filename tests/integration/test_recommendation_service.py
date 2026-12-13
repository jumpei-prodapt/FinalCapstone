"""The recommendation, the reserve and the payout control around them, beyond the
acceptance tests: ADR-065 (the claim keeps its last reserve; a refusal is audited) and
ADR-066 (stages mark where they read the claim)."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from app import audit, payments
from app.db import Database
from tests.conftest import LogCapture
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.fraud import fixture
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    CATALOGUE,
    CLAIM,
    coverage_reply,
    estimate,
    evidence,
    extraction_reply,
    load_materials,
    load_schedule,
    loaded_materials,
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


# --- fixes from the multi-review (Codex, agy) ---


@pytest.mark.parametrize(
    "data_class", ["personal.name", "personal.phone", "financial.account", "personal.pan"]
)
def test_a_catalogue_item_name_is_checked_as_sent_not_case_folded(
    api: Api, db: Database, data_class: str
) -> None:
    """Review F01: the recognisers see the name as typed (a name needs its capitals)."""
    refused = load_materials(api, CATALOGUE | {f"bumper for {canary(data_class)}": "plastic"})
    assert refused.status_code == 422
    assert refused.json() == {"detail": "sensitive_value_in_reference_data"}
    with db.engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM part_materials")).scalar() == 0


def test_a_catalogue_version_must_be_a_code_and_never_reaches_a_result(api: Api) -> None:
    """Review F02, F09: a version the recognisers pass is still only a lower-case code, and
    the reserve basis cites the catalogue by its id, not by the loader's text."""
    refused = load_materials(api, version=canary("vehicle.engine"))
    assert refused.status_code == 422
    assert refused.json() == {"detail": "materials_version_invalid"}
    assert load_materials(api, version="declined").status_code == 201

    claim_id = api.submitted_claim_id()
    api.load_wording()
    submitted_estimate(api, claim_id, fixture(CLAIM, "estimate.json"))
    loaded_schedule(api, add_ons=[], vehicle_first_registered="2024-06-15")
    body = recommended(api, claim_id)  # well_formed: no word of rejection anywhere

    assert body["reserve"]["materials_set_id"] is not None
    assert "declined" not in json.dumps(body)


def test_a_cleared_reason_code_is_not_approved_again(api: Api, db: Database) -> None:
    """Review F03: the code cleared after approval voids it at execution; the payment, now
    above its reserve with no code, cannot be approved again and is never paid."""
    claim_id = _claim_with_reserve(api)
    proposed = api.propose(claim_id, "420000.00", excess_reason_code="supplementary_estimate")
    payment_id = proposed.json()["payment_id"]
    assert api.approve(payment_id, "senior").status_code == 200
    with db.engine.begin() as connection:
        connection.execute(
            text("UPDATE payment_requests SET excess_reason_code = NULL WHERE payment_id = :p"),
            {"p": payment_id},
        )
    assert api.execute(payment_id).status_code == 409

    again = api.approve(payment_id, "senior_b")

    assert again.status_code == 409 and again.json() == {"detail": "excess_reason_required"}
    assert api.execute(payment_id).status_code == 409
    assert payments.ledger_entries(db, claim_id) == []
    assert any(
        (e.action, e.outcome, e.reason) == ("payment.approve", "denied", "excess_reason_required")
        for e in audit.events(db, claim_id)
    )


def test_a_first_registration_at_the_end_of_the_calendar_still_answers(api: Api) -> None:
    """Review F10: no date arithmetic past year 9999; the vehicle is simply not old."""
    loaded_materials(api, {"boot lid panel": "metal"})
    claim_id = api.submitted_claim_id()
    api.load_wording()
    submitted_estimate(api, claim_id, estimate([("boot lid panel", 40000)]))
    loaded_schedule(api, add_ons=[], vehicle_first_registered="9999-12-01")

    reserve = recommended(api, claim_id)["reserve"]

    assert reserve["lines"][0]["depreciation_rate"] == "0.00"


def test_the_payment_log_says_when_there_was_no_reserve(api: Api, log_capture: LogCapture) -> None:
    """Review F13 (both): without a reserve the log says so, not within_reserve."""
    claim_id = api.submitted_claim_id()
    assert api.propose(claim_id, "420000.00").status_code == 201
    requested = [
        text
        for _, text in log_capture.texts()
        if "payment.requested" in text and "required_role" in text
    ]
    assert requested and all("no_reserve" in text for text in requested)
    assert not any("within_reserve" in text for text in requested)


def test_the_fraud_check_keeps_where_it_read_the_claim(api: Api, db: Database) -> None:
    """Review F07 (ADR-066): the check keeps the audit row number read before its inputs."""
    claim_id = api.submitted_claim_id()
    assert api.fraud_check(claim_id).status_code == 200
    row = next(e for e in audit.events(db, claim_id) if e.action == "fraud.checked")
    with db.engine.connect() as connection:
        read_seq = connection.execute(
            text("SELECT read_seq FROM fraud_checks WHERE check_id = :c"), {"c": row.target_id}
        ).scalar()
    assert read_seq is not None and read_seq < row.id
