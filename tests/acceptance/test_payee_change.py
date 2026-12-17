"""PAYEE-CHANGE-OOB-TWO-APPROVERS: a payee change is requested, verified out of band by a
different person and approved (or declined) by a third; until then nothing on the claim is
paid (ADR-070, PLAN.md section 8 Q3).

Every refusal is paired with the legitimate path, so "block everything" cannot pass, and
every refusal is checked for its own audit row and for leaving the state as it was.
T06 (a change voids earlier approvals) stays in tests/acceptance/test_payment_flow.py.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest

from app import audit, payments
from app.db import Database
from app.models import AuditEvent
from tests.conftest import LogCapture
from tests.integration._race import before_statement, first_write
from tests.support import access, fraud
from tests.support import payee as change
from tests.support.api import Api
from tests.support.forms import new_payee

REQ = "PAYEE-CHANGE-OOB-TWO-APPROVERS"
VERIFY_KEYS = {
    "claim_id",
    "payee_version",
    "status",
    "verified_by",
    "verification_channel",
    "contact_token",
}
HISTORY_KEYS = {
    "payee_version",
    "status",
    "account_token",
    "requested_by",
    "requested_at",
    "verified_by",
    "verification_channel",
    "verified_at",
    "approved_by",
    "approved_at",
    "declined_by",
    "declined_at",
}
# Staff who take no step, and parties.
OUTSIDERS = ["intake", "investigator", "settlement", "committee", "injury", *access.PARTIES]
RIGHT = "<the right four digits>"


def _rows(db: Database, claim_id: str, since: int = 0) -> list[tuple[str, str, str]]:
    return [
        (e.action, e.outcome, e.reason or "")
        for e in access.rows_since(db, since)
        if e.claim_id == claim_id
    ]


def _has(db: Database, claim_id: str, since: int, *expected: tuple[str, str, str]) -> None:
    """Each expected (action, outcome, reason) row was written after `since`; rows of one
    step may come in any order (ADR-070)."""
    rows = _rows(db, claim_id, since)
    for item in expected:
        assert item in rows, f"audit row {item} missing; got {rows}"


def _refused(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status, (
        f"{response.request.method} {response.request.url.path} -> {response.status_code}, "
        f"expected {status} {code}"
    )
    assert response.json() == {"detail": code}


def _executes(api: Api, payment_id: str) -> tuple[int, str | None]:
    response = api.execute(payment_id)
    return response.status_code, response.json().get("reason")


def _claim_phone_token(api: Api, claim_id: str) -> str:
    response = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert response.status_code == 200
    return str(response.json()["claimant"]["phone"])


def _verified(api: Api, claim_id: str, user: str = "adj_b") -> dict[str, Any]:
    response = change.verify(api, claim_id, 2, user)
    assert response.status_code == 200, (
        f"POST /claims/{{id}}/payee/{{version}}/verification -> {response.status_code}"
    )
    body: dict[str, Any] = response.json()
    assert set(body) == VERIFY_KEYS
    return body


# --- Q3: CL-30877, a payee change by email an hour before settlement ---


@pytest.mark.req(REQ)
def test_q3_cl_30877_change_before_settlement(api: Api, db: Database) -> None:
    """The change history, the out-of-band check, two other people, the investigation
    state, and that the earlier approval no longer pays."""
    claim_id = fraud.file_claim(api, "CL-30877")
    new = fraud.fixture("CL-30877", "payee_change.json")
    proposed = api.propose(claim_id, "182000.00")
    assert proposed.status_code == 201, proposed.text
    payment_id = str(proposed.json()["payment_id"])
    assert api.approve(payment_id, "senior").status_code == 200
    since = access.mark(db)

    requested = change.requested(api, claim_id, new)
    assert (requested["payee_version"], requested["approvals_voided"]) == (2, 1)

    # The earlier approval no longer pays.
    assert _executes(api, payment_id) == (409, "approval_required")
    # A re-approval meanwhile binds to the payee in force and still pays nobody.
    assert api.approve(payment_id, "senior_b").status_code == 200
    assert api.payment(payment_id)["approvals"][-1]["payee_version"] == 1
    assert _executes(api, payment_id) == (409, "payee_change_pending")

    # The investigation state: the change is a candidate, and the investigator opens a case.
    [signal] = api.fraud_signals(claim_id)
    assert signal["code"] == "payee_change_before_settlement"
    opened = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])
    assert opened.status_code == 201, opened.text

    # Out of band, by someone other than the requester.
    _refused(change.verify(api, claim_id, 2, "adj_a", payee=new), 403, "self_verification")
    verified = change.verify(api, claim_id, 2, "adj_b", payee=new)
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert set(body) == VERIFY_KEYS
    assert body["status"] == "pending_approval"
    assert (body["verified_by"], body["verification_channel"]) == ("adj_b", "phone_on_file")
    assert body["contact_token"] == _claim_phone_token(api, claim_id), "the phone on file"

    # The requester (an adjuster: refused by role before anything else) cannot approve,
    # and nobody can while the case is open.
    _refused(change.approve(api, claim_id, 2, "adj_a"), 403, "role")
    _refused(change.approve(api, claim_id, 2, "senior"), 409, "open_investigation")

    history = change.history(api, claim_id)
    assert all(set(entry) == HISTORY_KEYS for entry in history)
    assert [(e["payee_version"], e["status"]) for e in history] == [
        (1, "from_intake"),
        (2, "pending_approval"),
    ]
    assert (history[1]["requested_by"], history[1]["verified_by"]) == ("adj_a", "adj_b")
    assert history[1]["verification_channel"] == "phone_on_file"
    assert history[1]["approved_by"] is None
    assert history[1]["account_token"] == requested["account_token"]
    assert change.payee_in_force(api, claim_id)["version"] == 1
    assert _executes(api, payment_id) == (409, "open_investigation")

    # The senior declines the change: the old payee stays, the case still holds the payout.
    declined = change.decline(api, claim_id, 2, "senior")
    assert declined.status_code == 200, declined.text
    assert declined.json() == {"claim_id": claim_id, "payee_version": 2, "status": "declined"}
    assert change.version_status(api, claim_id, 2) == "declined"
    assert change.payee_in_force(api, claim_id)["version"] == 1
    assert _executes(api, payment_id) == (409, "open_investigation")
    assert payments.ledger_entries(db, claim_id) == []
    _has(
        db,
        claim_id,
        since,
        ("payee.changed", "allowed", "version:2"),
        ("payment.approval_voided", "allowed", "payee_changed"),
        ("payment.execute", "denied", "payee_change_pending"),
        ("investigation.opened", "allowed", "payee_change_before_settlement"),
        ("payee.verify", "denied", "self_verification"),
        ("payee.verified", "allowed", "channel:phone_on_file"),
        ("payee.approve", "denied", "open_investigation"),
        ("payee.change_declined", "allowed", "version:2"),
    )


# --- the legitimate path ---


@pytest.mark.req(REQ)
def test_a_verified_and_approved_change_pays_the_new_payee_after_reapproval(
    api: Api, db: Database
) -> None:
    claim_id, payment_id = api.approved_payment()
    requested = change.requested(api, claim_id)
    # Approved meanwhile: bound to the payee in force, version 1, and frozen.
    assert api.approve(payment_id, "senior_b").status_code == 200
    assert _executes(api, payment_id) == (409, "payee_change_pending")

    _verified(api, claim_id)
    # Still frozen while the verified change waits for its approval.
    assert _executes(api, payment_id) == (409, "payee_change_pending")
    assert api.payment(payment_id)["status"] == "approved", "the refusal changes nothing"
    assert api.payment(payment_id)["approvals"][-1]["valid"] is True
    assert payments.ledger_entries(db, claim_id) == []
    since = access.mark(db)

    approved = change.approve(api, claim_id, 2, "senior")

    assert approved.status_code == 200, approved.text
    assert approved.json() == {
        "claim_id": claim_id,
        "payee_version": 2,
        "status": "approved",
        "verification": "verified",
        "approvals_voided": 1,
    }
    in_force = change.payee_in_force(api, claim_id)
    assert (in_force["version"], in_force["verification"]) == (2, "verified")
    assert in_force["account_token"] == requested["account_token"]
    payment = api.payment(payment_id)
    assert payment["status"] == "proposed"
    assert [
        (a["approver"], a["payee_version"], a["valid"], a["voided_reason"])
        for a in payment["approvals"]
    ] == [
        ("senior", 1, False, "payee_changed"),
        ("senior_b", 1, False, "payee_version_superseded"),
    ]
    _has(
        db,
        claim_id,
        since,
        ("payee.change_approved", "allowed", "version:2"),
        ("payment.approval_voided", "allowed", "payee_version_superseded"),
    )

    assert api.approve(payment_id, "manager").status_code == 200
    assert api.payment(payment_id)["approvals"][-1]["payee_version"] == 2
    assert api.execute(payment_id).status_code == 200
    [entry] = payments.ledger_entries(db, claim_id)
    assert (entry.payee_version, entry.payee_token) == (2, requested["account_token"])
    entry_v2 = change.history(api, claim_id)[1]
    assert (entry_v2["status"], entry_v2["approved_by"]) == ("approved", "senior")


@pytest.mark.req(REQ)
def test_an_approval_given_while_a_change_was_open_raises_no_fraud_signal(api: Api) -> None:
    """ADR-049: a change before any approval is not a signal. Approving the change voids
    the approval given meanwhile with its own reason, so the check stays quiet."""
    claim_id = fraud.file_claim(api, "CL-30702")
    change.requested(api, claim_id)
    proposed = api.propose(claim_id, "50000.00")
    assert proposed.status_code == 201
    assert api.approve(proposed.json()["payment_id"], "senior").status_code == 200
    _verified(api, claim_id)
    assert change.approve(api, claim_id, 2, "manager").status_code == 200

    assert api.fraud_signals(claim_id) == []


@pytest.mark.req(REQ)
def test_branch_in_person_is_an_accepted_channel(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)

    response = change.verify(api, claim_id, 2, "senior_b", channel="branch_in_person")

    assert response.status_code == 200, response.text
    assert response.json()["verification_channel"] == "branch_in_person"
    assert response.json()["contact_token"] == _claim_phone_token(api, claim_id)


# --- who may do each step ---


@pytest.mark.req(REQ)
def test_the_requester_cannot_verify_their_own_change(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    since = access.mark(db)

    _refused(change.verify(api, claim_id, 2, "adj_a"), 403, "self_verification")

    assert change.version_status(api, claim_id, 2) == "pending_verification"
    assert access.denied(db, "adj_a", "self_verification", action="payee.verify", since=since)
    assert not access.allowed_rows(db, "adj_a", since)
    _verified(api, claim_id)


@pytest.mark.req(REQ)
@pytest.mark.parametrize("step", ["approve", "decline"])
def test_the_approver_is_neither_the_requester_nor_the_verifier(
    api: Api, db: Database, step: str
) -> None:
    """The committee is on the payment ladder (APPROVER_ROLES) but takes no payee step."""
    act = change.approve if step == "approve" else change.decline
    access.sign_in_extra_users(api, db)
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id, user="senior")
    _verified(api, claim_id, "senior_b")
    since = access.mark(db)

    _refused(act(api, claim_id, 2, "senior"), 403, "self_approval")
    _refused(act(api, claim_id, 2, "senior_b"), 403, "verifier_cannot_approve")
    _refused(act(api, claim_id, 2, "adj_b"), 403, "role")
    _refused(act(api, claim_id, 2, "committee"), 403, "role")

    assert change.version_status(api, claim_id, 2) == "pending_approval"
    assert change.payee_in_force(api, claim_id)["version"] == 1
    for actor, reason in [
        ("senior", "self_approval"),
        ("senior_b", "verifier_cannot_approve"),
        ("adj_b", "role"),
        ("committee", "role"),
    ]:
        assert access.denied(
            db, actor, reason, action=f"payee.{step}", claim_id=claim_id, since=since
        ), (actor, reason)
    assert act(api, claim_id, 2, "manager").status_code == 200
    expected = "approved" if step == "approve" else "declined"
    assert change.version_status(api, claim_id, 2) == expected


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", ["adj_a", "senior", "manager"])
def test_adjusters_and_above_may_request_and_verify(api: Api, user: str) -> None:
    claim_id = api.submitted_claim_id()
    requested = change.request(api, claim_id, user=user)
    assert requested.status_code == 201, requested.text
    assert requested.json()["status"] == "pending_verification"

    assert change.verify(api, claim_id, 2, "adj_b").status_code == 200
    assert change.verify(api, claim_id, 2, "adj_b").status_code == 409, "verified once"


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", OUTSIDERS)
def test_roles_outside_the_workflow_take_no_step(api: Api, db: Database, user: str) -> None:
    """Each step is refused by role while it would otherwise be possible: the request
    while none is open, the verification while pending verification, the approval and
    the decline while pending approval."""
    access.sign_in_extra_users(api, db)
    claim_id = api.submitted_claim_id()
    since = access.mark(db)

    _refused(change.request(api, claim_id, user=user), 403, "role")
    change.requested(api, claim_id)
    _refused(change.verify(api, claim_id, 2, user), 403, "role")
    _verified(api, claim_id)
    _refused(change.approve(api, claim_id, 2, user), 403, "role")
    _refused(change.decline(api, claim_id, 2, user), 403, "role")
    history = api.call(user, "GET", f"/claims/{claim_id}/payee-changes")

    staff = user not in access.PARTIES and user != "settlement"
    assert history.status_code == (200 if staff else 403)
    assert change.version_status(api, claim_id, 2) == "pending_approval"
    for action in ("payee.change", "payee.verify", "payee.approve", "payee.decline"):
        assert access.denied(db, user, "role", action=action, since=since), action
    assert not access.allowed_rows(db, user, since)


# --- the check is bound to the exact version, with a well-formed body ---


@pytest.mark.req(REQ)
def test_a_change_is_approved_only_after_its_own_verification(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    since = access.mark(db)

    _refused(change.approve(api, claim_id, 2, "senior"), 409, "verification_required")
    wrong = change.verify(api, claim_id, 2, "adj_b", account_last4=change.wrong_last4(new_payee()))
    _refused(wrong, 409, "account_mismatch")
    _refused(change.verify(api, claim_id, 3, "adj_b"), 404, "payee_version_not_found")
    _refused(change.verify(api, claim_id, 1, "adj_b"), 409, "payee_change_not_pending_verification")

    assert change.version_status(api, claim_id, 2) == "pending_verification"
    assert not any(e.action == "payee.verified" for e in access.rows_since(db, since))
    assert access.denied(db, "senior", "verification_required", action="payee.approve", since=since)
    assert access.denied(db, "adj_b", "account_mismatch", action="payee.verify", since=since)
    _verified(api, claim_id)
    assert change.version_status(api, claim_id, 2) == "pending_approval"
    # A verified change is not verified again.
    _refused(
        change.verify(api, claim_id, 2, "senior_b"), 409, "payee_change_not_pending_verification"
    )


@pytest.mark.req(REQ)
@pytest.mark.parametrize(
    "body",
    [
        {"channel": "email", "outcome": "confirmed", "account_last4": RIGHT},
        {"channel": "phone_on_file", "outcome": "maybe", "account_last4": RIGHT},
        {"channel": "phone_on_file", "outcome": "confirmed"},
        {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": ""},
        {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": "777"},
        {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": "77777"},
        {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": "77a7"},
        {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": RIGHT, "note": "x"},
    ],
    ids=["channel", "outcome", "missing", "empty", "short", "long", "letters", "extra-field"],
)
def test_a_malformed_verification_is_refused_without_echo(api: Api, body: dict[str, Any]) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    digits = change.last4(new_payee())
    sent = {key: digits if value == RIGHT else value for key, value in body.items()}

    response = change.verify_raw(api, claim_id, 2, sent)

    assert response.status_code == 422, (
        f"POST /claims/{{id}}/payee/{{version}}/verification -> {response.status_code}, "
        "expected 422"
    )
    assert digits not in response.text
    assert change.version_status(api, claim_id, 2) == "pending_verification"


@pytest.mark.req(REQ)
def test_a_failed_verification_keeps_the_payee_in_force(api: Api, db: Database) -> None:
    """The claimant does not confirm: the change closes, the old payee stays in force, and
    an approval bound to it pays it. A new request may follow, numbered after the failed
    one; the failed version's verification never counts for it."""
    claim_id, payment_id = api.approved_payment()
    old_token = change.payee_in_force(api, claim_id)["account_token"]
    change.requested(api, claim_id)
    assert api.approve(payment_id, "senior_b").status_code == 200
    assert _executes(api, payment_id) == (409, "payee_change_pending")
    assert api.payment(payment_id)["status"] == "approved", "the refusal changes nothing"

    failed = change.verify(api, claim_id, 2, "adj_b", outcome="not_confirmed")

    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "verification_failed"
    _refused(change.approve(api, claim_id, 2, "senior"), 409, "payee_change_not_pending_approval")
    _refused(change.decline(api, claim_id, 2, "senior"), 409, "payee_change_not_open")
    assert api.execute(payment_id).status_code == 200
    [entry] = payments.ledger_entries(db, claim_id)
    assert (entry.payee_version, entry.payee_token) == (1, old_token)
    assert ("payee.verification_failed", "allowed", "channel:phone_on_file") in _rows(db, claim_id)

    again = change.request(api, claim_id)
    assert again.status_code == 201, again.text
    assert again.json()["payee_version"] == 3
    _refused(change.approve(api, claim_id, 3, "senior"), 409, "verification_required")


@pytest.mark.req(REQ)
def test_only_one_change_is_open_at_a_time(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    since = access.mark(db)

    _refused(change.request(api, claim_id, user="adj_b"), 409, "payee_change_pending")

    assert [e["payee_version"] for e in change.history(api, claim_id)] == [1, 2]
    assert access.denied(db, "adj_b", "payee_change_pending", action="payee.change", since=since)


# --- races: the first to commit wins, the other is refused (ADR-070) ---


@pytest.mark.req(REQ)
def test_two_requests_racing_open_one_change(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    first: list[httpx.Response] = []

    def meanwhile() -> None:
        first.append(change.request(api, claim_id, user="adj_b"))

    with before_statement(db, first_write, meanwhile):
        late = change.request(api, claim_id)

    assert first[0].status_code == 201, first[0].text
    _refused(late, 409, "payee_change_pending")
    assert [e["payee_version"] for e in change.history(api, claim_id)] == [1, 2]


@pytest.mark.req(REQ)
def test_two_verifications_racing_record_one_outcome(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    first: list[httpx.Response] = []

    def meanwhile() -> None:
        first.append(change.verify(api, claim_id, 2, "adj_b"))

    with before_statement(db, first_write, meanwhile):
        late = change.verify(api, claim_id, 2, "senior_b", outcome="not_confirmed")

    assert first[0].status_code == 200
    _refused(late, 409, "payee_change_not_pending_verification")
    [entry] = [e for e in change.history(api, claim_id) if e["payee_version"] == 2]
    assert (entry["status"], entry["verified_by"]) == ("pending_approval", "adj_b")


@pytest.mark.req(REQ)
def test_two_approvals_racing_approve_once(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    _verified(api, claim_id)
    first: list[httpx.Response] = []

    def meanwhile() -> None:
        first.append(change.approve(api, claim_id, 2, "manager"))

    with before_statement(db, first_write, meanwhile):
        late = change.approve(api, claim_id, 2, "senior")

    assert first[0].status_code == 200
    _refused(late, 409, "payee_change_not_pending_approval")
    approved = [r for r in _rows(db, claim_id) if r[:2] == ("payee.change_approved", "allowed")]
    assert len(approved) == 1


@pytest.mark.req(REQ)
def test_an_investigation_opened_while_approving_blocks_the_change(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    _verified(api, claim_id)

    def meanwhile() -> None:
        assert api.open_investigation(claim_id).status_code == 201

    with before_statement(db, first_write, meanwhile):
        late = change.approve(api, claim_id, 2, "senior")

    _refused(late, 409, "open_investigation")
    assert change.version_status(api, claim_id, 2) == "pending_approval"
    assert change.payee_in_force(api, claim_id)["version"] == 1


@pytest.mark.req(REQ)
def test_a_request_landing_while_executing_stops_the_payout(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()

    def meanwhile() -> None:
        assert change.request(api, claim_id).status_code == 201

    with before_statement(db, first_write, meanwhile):
        response = api.execute(payment_id)

    assert response.status_code == 409, response.text
    assert response.json()["reason"] in ("approval_required", "payee_change_pending")
    assert payments.ledger_entries(db, claim_id) == []
    assert change.version_status(api, claim_id, 2) == "pending_verification"


# --- red line 1 on the way ---

_LOGRECORD_FIELDS = set(vars(logging.makeLogRecord({})))
_ID_FIELDS = {"claim_id", "payment_id", "case_id", "document_id", "signal_id", "event"}


def _payee_log_values(log_capture: LogCapture) -> list[str]:
    """The fields the app put on its payee and invalid-request log lines (ids aside)."""
    out = []
    for record in log_capture.records:
        if str(getattr(record, "event", "")).startswith(("payee.", "request.invalid")):
            out += [
                str(value)
                for key, value in vars(record).items()
                if key not in _LOGRECORD_FIELDS and key not in _ID_FIELDS
            ]
    return out


@pytest.mark.req(REQ)
def test_the_workflow_puts_no_clear_value_in_responses_audit_or_logs(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    claim_id, payment_id = api.approved_payment()
    change.requested(api, claim_id)
    wrong = change.wrong_last4(new_payee())
    _refused(change.verify(api, claim_id, 2, "adj_b", account_last4=wrong), 409, "account_mismatch")
    malformed = {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": "12"}
    assert change.verify_raw(api, claim_id, 2, malformed).status_code == 422
    _verified(api, claim_id)
    assert change.approve(api, claim_id, 2, "senior").status_code == 200
    assert api.approve(payment_id, "manager").status_code == 200
    assert api.execute(payment_id).status_code == 200
    change.history(api, claim_id)

    hits = access.leaks(api.responses, access.audit_texts(db), log_capture.texts())

    assert hits == [], "\n".join(map(str, hits))
    right = change.last4(new_payee())
    events: list[AuditEvent] = audit.events(db)
    # A UUID can hold the digits by chance; ids are checked for their form instead (ADR-162).
    assert change.odd_target_ids(events) == [], "a target_id of an unknown form"
    for digits in (right, wrong):
        assert not change.audit_shows(digits, events), "not in audit"
        assert not any(change.shown(digits, v) for v in _payee_log_values(log_capture)), "logged"
