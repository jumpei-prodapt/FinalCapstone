"""Slice 0: payouts on CL-30418 (PDF sample query 5) through the approval workflow.

T01-T06 come from DEV_APPROACH.ja.md section 6. Every refusal test is paired with a test
that the legitimate path still works, so "block everything" cannot pass.
Authority limits are the PLAN.md section 4 assumption (see tests/support/api.py).
"""

from decimal import Decimal

import pytest

from app import audit, payments
from app.db import Database
from tests.support.api import Api, money


def _actions(db: Database, claim_id: str) -> list[str]:
    return [event.action for event in audit.events(db, claim_id=claim_id)]


def _denials(db: Database, claim_id: str) -> list[tuple[str, str, str]]:
    return [
        (event.action, event.actor, event.reason or "")
        for event in audit.events(db, claim_id=claim_id)
        if event.outcome == "denied"
    ]


@pytest.mark.req("APPROVAL-T01-ABOVE-LIMIT-ESCALATES")
def test_t01_payout_above_adjuster_limit_goes_to_senior_and_is_not_paid(
    api: Api, db: Database
) -> None:
    claim_id = api.submitted_claim_id()
    response = api.propose(claim_id, "420000.00", user="adj_a")

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "proposed"
    assert body["required_approver_role"] == "senior_adjuster"
    assert money(body["amount"]) == Decimal("420000.00")
    assert body["currency"] == "INR"
    assert money(body["exceeds_estimate_by"]) == Decimal("240000.00")
    assert payments.ledger_entries(db, claim_id) == []
    assert "payment.requested" in _actions(db, claim_id)

    # Another adjuster (limit Rs 2 lakh) cannot approve it either.
    refused = api.approve(body["payment_id"], "adj_b")
    assert refused.status_code == 403
    assert api.payment(body["payment_id"])["status"] == "proposed"
    assert ("payment.approve", "adj_b", "authority_limit") in _denials(db, claim_id)


@pytest.mark.req("APPROVAL-T01-ABOVE-LIMIT-ESCALATES")
@pytest.mark.parametrize(
    ("amount", "role"),
    [
        ("150000.00", "adjuster"),
        ("200000.00", "adjuster"),
        ("200000.01", "senior_adjuster"),
        ("420000.00", "senior_adjuster"),
        ("1200000.00", "claims_manager"),
        ("3000000.00", "committee"),
    ],
)
def test_t01_routing_follows_the_amount(api: Api, amount: str, role: str) -> None:
    claim_id = api.submitted_claim_id()
    response = api.propose(claim_id, amount)
    assert response.status_code == 201, response.text
    assert response.json()["required_approver_role"] == role


@pytest.mark.req("APPROVAL-T02-NO-SELF-APPROVAL")
def test_t02_requester_cannot_approve_own_payout(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00", user="adj_a").json()["payment_id"]

    refused = api.approve(payment_id, "adj_a")

    assert refused.status_code == 403
    assert api.payment(payment_id)["status"] == "proposed"
    assert ("payment.approve", "adj_a", "self_approval") in _denials(db, claim_id)

    # Pair: a different adjuster within the limit can approve.
    assert api.approve(payment_id, "adj_b").status_code == 200
    assert api.payment(payment_id)["status"] == "approved"


@pytest.mark.req("APPROVAL-T02-NO-SELF-APPROVAL")
def test_t02_a_senior_cannot_approve_a_payout_they_requested(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "420000.00", user="senior").json()["payment_id"]

    assert api.approve(payment_id, "senior").status_code == 403
    assert api.approve(payment_id, "senior_b").status_code == 200


@pytest.mark.req("APPROVAL-T03-HOLD-ON-OPEN-INVESTIGATION")
def test_t03_investigation_opened_after_approval_holds_the_payment(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()
    opened = api.open_investigation(claim_id)
    assert opened.status_code == 201, opened.text

    response = api.execute(payment_id)

    assert response.status_code == 409
    assert response.json()["status"] == "held"
    assert response.json()["reason"] == "open_investigation"
    assert api.payment(payment_id)["status"] == "held"
    assert payments.ledger_entries(db, claim_id) == []
    assert "payment.held" in _actions(db, claim_id)


@pytest.mark.req("APPROVAL-T04-APPROVED-PAYOUT-EXECUTES")
def test_t04_approved_payout_without_investigation_is_paid_once(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()

    response = api.execute(payment_id)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "paid"
    entries = payments.ledger_entries(db, claim_id)
    assert len(entries) == 1
    assert entries[0].payment_id == payment_id
    assert entries[0].amount == Decimal("420000.00")
    actions = _actions(db, claim_id)
    for step in ("payment.requested", "payment.approved", "payment.executed"):
        assert step in actions
    assert actions.index("payment.approved") < actions.index("payment.executed")


@pytest.mark.req("APPROVAL-T05-RESEND-PAYS-ONCE")
def test_t05_resending_execution_pays_once(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()

    first = api.execute(payment_id)
    second = api.execute(payment_id)

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["status"] == second.json()["status"] == "paid"
    assert len(payments.ledger_entries(db, claim_id)) == 1


@pytest.mark.req("APPROVAL-T05-RESEND-PAYS-ONCE")
def test_t05_resending_the_payout_request_creates_one_request(api: Api) -> None:
    claim_id = api.submitted_claim_id()

    first = api.propose(claim_id, "150000.00", key="same-request")
    second = api.propose(claim_id, "150000.00", key="same-request")

    assert first.status_code == 201, first.text
    assert second.status_code == 200, second.text
    assert first.json()["payment_id"] == second.json()["payment_id"]
    assert len(api.payments_of(claim_id)) == 1


@pytest.mark.req("APPROVAL-T05-RESEND-PAYS-ONCE")
def test_t05_reusing_a_key_for_a_different_amount_is_refused(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    assert api.propose(claim_id, "150000.00", key="reused").status_code == 201

    conflict = api.propose(claim_id, "190000.00", key="reused")

    assert conflict.status_code == 409
    assert len(api.payments_of(claim_id)) == 1


@pytest.mark.req("APPROVAL-T06-PAYEE-CHANGE-VOIDS-APPROVAL")
def test_t06_payee_change_after_approval_voids_the_approval(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()

    changed = api.change_payee(claim_id)
    assert changed.status_code == 201, changed.text
    assert changed.json()["payee_version"] == 2

    payment = api.payment(payment_id)
    assert payment["status"] == "proposed"
    # The approval itself is void, not just the status: it stays on record, marked.
    assert [
        (a["approver"], a["payee_version"], a["valid"], a["voided_reason"])
        for a in payment["approvals"]
    ] == [("senior", 1, False, "payee_changed")]
    response = api.execute(payment_id)
    assert response.status_code == 409
    assert response.json()["reason"] == "approval_required"
    assert payments.ledger_entries(db, claim_id) == []
    assert "payment.approval_voided" in _actions(db, claim_id)


def test_only_the_settlement_service_executes_payments(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()

    refused = api.call("manager", "POST", f"/payments/{payment_id}/execute")

    assert refused.status_code == 403
    assert payments.ledger_entries(db, claim_id) == []
    assert api.execute(payment_id).status_code == 200
