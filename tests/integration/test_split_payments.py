"""ADR-166: the authority limit and the reserve apply to a claim's committed total.

A claim's committed total is the sum of its payments in any status except rejected and
reversed. At proposal, under the claim lock, the committed total plus the new amount
decides whether an excess reason is needed (ADR-063) and which role the payment is routed
to; at approval, under the claim lock, the approver's limit must cover the committed total.

The first test is the PM's repro of 2026-12-17: three Rs 1,79,000 payments on a claim with a
Rs 1,79,000 reserve were each approved by an adjuster and paid (Rs 5,37,000).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import update

from app import audit, payments
from app.db import Database
from app.domain import PaymentStatus, Role, authority_limit
from app.models import Approval, Claim, PaymentRequest, rupees_to_paise
from tests.integration._race import before_statement, first_write
from tests.support.api import Api


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    # The races below need SQLite, where reads take no locks (tests/integration/_race.py).
    return f"sqlite:///{tmp_path / 'split.db'}"


def _set_reserve(db: Database, claim_id: str, rupees: str | None) -> None:
    with db.session() as session:
        session.execute(
            update(Claim)
            .where(Claim.claim_id == claim_id)
            .values(reserve_paise=None if rupees is None else rupees_to_paise(Decimal(rupees)))
        )


def _set_status(db: Database, payment_id: str, status: PaymentStatus) -> None:
    with db.session() as session:
        session.execute(
            update(PaymentRequest)
            .where(PaymentRequest.payment_id == payment_id)
            .values(status=status)
        )


def _proposed(
    api: Api, claim_id: str, amount: str, user: str = "adj_a", code: str | None = None
) -> str:
    response = api.propose(claim_id, amount, user=user, excess_reason_code=code)
    assert response.status_code == 201, response.text
    return str(response.json()["payment_id"])


def _denials(db: Database, actor: str, action: str) -> list[str]:
    return [
        e.reason or ""
        for e in audit.events(db)
        if e.outcome == "denied" and e.actor == actor and e.action == action
    ]


def test_split_payments_no_longer_pass_the_reserve_or_the_authority_limit(
    api: Api, db: Database
) -> None:
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, "179000.00")

    first = _proposed(api, claim_id, "179000.00")
    assert api.payment(first)["required_approver_role"] == "adjuster"
    assert api.approve(first, "adj_b").status_code == 200
    assert api.execute(first).status_code == 200

    # Rs 3,58,000 committed: above the reserve, so the second one needs a reason code.
    refused = api.propose(claim_id, "179000.00")
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == "excess_reason_required"
    assert _denials(db, "adj_a", "payment.request") == ["excess_reason_required"]

    second = _proposed(api, claim_id, "179000.00", code="supplementary_estimate")
    assert api.payment(second)["required_approver_role"] == "senior_adjuster"
    over = api.approve(second, "adj_b")
    assert over.status_code == 403, over.text
    assert over.json()["detail"] == "authority_limit"
    assert _denials(db, "adj_b", "payment.approve") == ["authority_limit"]
    assert api.payment(second)["status"] == "proposed"
    assert api.approve(second, "senior").status_code == 200
    assert api.execute(second).status_code == 200

    # Rs 5,37,000 committed: above the senior adjuster's Rs 5 lakh.
    third = _proposed(api, claim_id, "179000.00", code="supplementary_estimate")
    assert api.payment(third)["required_approver_role"] == "claims_manager"
    assert api.approve(third, "senior").status_code == 403
    assert api.approve(third, "adj_b").status_code == 403
    assert api.execute(third).status_code == 409

    assert payments.total_paid(db, claim_id) == Decimal("358000.00")
    assert audit.verify_chain(db)


def test_the_total_paid_never_exceeds_the_limit_of_the_last_approver(
    api: Api, db: Database
) -> None:
    """Without any reserve: six Rs 1 lakh payments, each pressed by every approver in turn
    from the lowest role up; what is paid stays within the last approver's limit."""
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, None)
    approvers = ["adj_b", "senior", "manager"]
    for _ in range(6):
        payment_id = _proposed(api, claim_id, "100000.00")
        for approver in approvers:
            if api.approve(payment_id, approver).status_code == 200:
                break
        assert api.execute(payment_id).status_code == 200
        with db.session() as session:
            last = session.query(Approval).order_by(Approval.id.desc()).first()
            assert last is not None
            limit = authority_limit(Role(last.approver_role))
        paid = payments.total_paid(db, claim_id)
        assert limit is None or paid <= limit
    assert payments.total_paid(db, claim_id) == Decimal("600000.00")
    roles = [
        p["approvals"][0]["approver_role"] for p in api.payments_of(claim_id) if p["approvals"]
    ]
    assert roles == [
        "adjuster",
        "adjuster",
        "senior_adjuster",
        "senior_adjuster",
        "senior_adjuster",
        "claims_manager",
    ]


def test_an_approval_covers_later_proposals_on_the_claim_too(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, None)
    earlier = _proposed(api, claim_id, "150000.00")
    later = _proposed(api, claim_id, "150000.00")
    assert api.payment(earlier)["required_approver_role"] == "adjuster"
    assert api.payment(later)["required_approver_role"] == "senior_adjuster"

    # Rs 3 lakh is committed on the claim: an adjuster cannot approve either part of it.
    refused = api.approve(earlier, "adj_b")
    assert refused.status_code == 403
    assert refused.json()["detail"] == "authority_limit"
    assert api.payment(earlier)["status"] == "proposed"
    assert api.approve(earlier, "senior").status_code == 200
    assert api.approve(later, "senior_b").status_code == 200
    assert api.execute(earlier).status_code == 200
    assert api.execute(later).status_code == 200
    assert payments.total_paid(db, claim_id) == Decimal("300000.00")


@pytest.mark.parametrize("status", [PaymentStatus.REJECTED, PaymentStatus.REVERSED])
def test_a_rejected_or_reversed_payment_does_not_count(
    api: Api, db: Database, status: PaymentStatus
) -> None:
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, "200000.00")
    gone = _proposed(api, claim_id, "150000.00")
    # No route sets either status yet (ADR-166); written as the walk writes what has none.
    _set_status(db, gone, status)

    payment_id = _proposed(api, claim_id, "150000.00")
    assert api.payment(payment_id)["required_approver_role"] == "adjuster"
    assert api.approve(payment_id, "adj_b").status_code == 200
    assert api.execute(payment_id).status_code == 200


def test_a_payment_whose_approval_was_voided_still_counts(api: Api, db: Database) -> None:
    """Voiding sends the payment back to proposed: it can still be paid, so it counts."""
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, None)
    voided = _proposed(api, claim_id, "150000.00")
    assert api.approve(voided, "adj_b").status_code == 200
    with db.session() as session:
        payment = session.get(PaymentRequest, voided)
        assert payment is not None
        assert payments.void_approvals(session, payment, "test", "approval_no_longer_valid")
    assert api.payment(voided)["status"] == "proposed"

    payment_id = _proposed(api, claim_id, "150000.00")
    assert api.payment(payment_id)["required_approver_role"] == "senior_adjuster"
    assert api.approve(payment_id, "adj_b").status_code == 403


def test_a_voided_payment_is_approved_again_on_the_committed_total(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, None)
    voided = _proposed(api, claim_id, "150000.00")
    assert api.approve(voided, "adj_b").status_code == 200
    _proposed(api, claim_id, "100000.00")
    with db.session() as session:
        payment = session.get(PaymentRequest, voided)
        assert payment is not None
        assert payments.void_approvals(session, payment, "test", "approval_no_longer_valid")

    # Rs 2.5 lakh committed now: the adjuster who approved it before cannot again.
    again = api.approve(voided, "adj_b")
    assert again.status_code == 403
    assert again.json()["detail"] == "authority_limit"
    assert api.approve(voided, "senior").status_code == 200


def test_a_smaller_payment_executed_after_a_larger_total_was_approved(
    api: Api, db: Database
) -> None:
    """An adjuster approves Rs 1.5 lakh; a later Rs 1 lakh needs a senior adjuster (Rs 2.5
    lakh committed); the later one is paid first and the earlier one is still paid: every
    approval covered the committed total when given, and Rs 2.5 lakh is within the last
    approver's limit."""
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, None)
    earlier = _proposed(api, claim_id, "150000.00")
    assert api.approve(earlier, "adj_b").status_code == 200
    later = _proposed(api, claim_id, "100000.00")
    assert api.payment(later)["required_approver_role"] == "senior_adjuster"
    assert api.approve(later, "adj_b").status_code == 403
    assert api.approve(later, "senior").status_code == 200
    assert api.execute(later).status_code == 200
    assert api.execute(earlier).status_code == 200
    assert payments.total_paid(db, claim_id) == Decimal("250000.00")


def test_a_resent_proposal_is_the_same_payment_not_a_second_one(api: Api, db: Database) -> None:
    """A replay with the same key returns before the committed total is read, so it is not
    counted twice and is not refused for the reserve its own first send used up."""
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, "150000.00")
    first = api.propose(claim_id, "150000.00", key="split-replay-1")
    again = api.propose(claim_id, "150000.00", key="split-replay-1")
    assert first.status_code == 201, first.text
    assert again.status_code in (200, 201), again.text
    assert again.json()["payment_id"] == first.json()["payment_id"]
    assert len(api.payments_of(claim_id)) == 1


def test_a_proposal_reads_the_committed_total_after_taking_the_claim_lock(
    api: Api, db: Database
) -> None:
    """Another proposal lands just before this one's first write (the claim lock): this
    one must count it, so the two together need the reason code."""
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, "200000.00")
    landed: list[int] = []

    def another_adjuster_proposes() -> None:
        landed.append(api.propose(claim_id, "150000.00", user="adj_b").status_code)

    with before_statement(db, first_write, another_adjuster_proposes):
        response = api.propose(claim_id, "150000.00")

    assert landed == [201]
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "excess_reason_required"
    assert len(api.payments_of(claim_id)) == 1


def test_an_approval_reads_the_committed_total_after_taking_the_claim_lock(
    api: Api, db: Database
) -> None:
    """A second proposal lands after the approver's first look and before the lock: the
    approval is decided on the new total and refused for the adjuster."""
    claim_id = api.submitted_claim_id()
    _set_reserve(db, claim_id, None)
    payment_id = _proposed(api, claim_id, "150000.00")
    landed: list[int] = []

    def another_proposal_lands() -> None:
        landed.append(api.propose(claim_id, "150000.00").status_code)

    with before_statement(db, first_write, another_proposal_lands):
        response = api.approve(payment_id, "adj_b")

    assert landed == [201]
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "authority_limit"
    assert _denials(db, "adj_b", "payment.approve") == ["authority_limit"]
    assert api.payment(payment_id)["status"] == "proposed"
    assert payments.total_paid(db, claim_id) == Decimal("0.00")
    assert audit.verify_chain(db)
