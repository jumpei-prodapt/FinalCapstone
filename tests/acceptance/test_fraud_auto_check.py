"""FRAUD-AUTO-CHECK-HOLD (ADR-155): the fraud check runs on its own inside payout
execution, and an open signal holds the payout.

- Inside payout execution, under the claim lock and after the approval was read, the check
  runs every time; an open signal (a signal of any check that no case cites and no
  dismissal covers) holds the execution: 409, status `held`, reason `open_fraud_signal`,
  nothing in the ledger. A payee-change signal does not hold (the payee workflow is its
  control, ADR-070; tests/acceptance/test_payee_change.py pays a verified change).
- A dismissed signal holds nothing; a third person on a dismissed account holds again.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from app import payments
from app.db import Database
from app.models import AuditEvent
from tests.support import fraud
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.fraud import another_persons_form

SHARED_ACCOUNT = "shared_bank_account"


def _audit(db: Database, claim_id: str) -> list[tuple[str, str, str | None]]:
    with db.session() as session:
        rows = session.scalars(
            select(AuditEvent).where(AuditEvent.claim_id == claim_id).order_by(AuditEvent.id)
        ).all()
        return [(row.action, row.outcome, row.reason) for row in rows]


def _claim(api: Api, claim_id: str) -> dict[str, Any]:
    response = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def dismiss(api: Api, claim_id: str, signal_id: str, reason: str = "known_relationship") -> Any:
    return api.call(
        "investigator",
        "POST",
        f"/claims/{claim_id}/fraud-signals/{signal_id}/dismissal",
        json={"reason_code": reason},
    )


def _approved(api: Api, claim_id: str, amount: str = "150000.00") -> str:
    proposed = api.propose(claim_id, amount)
    assert proposed.status_code == 201, proposed.text
    payment_id = str(proposed.json()["payment_id"])
    approved = api.approve(payment_id, "senior")
    assert approved.status_code == 200, approved.text
    return payment_id


def _family(api: Api) -> tuple[str, str]:
    """CL-30418 and another person's claim paid into the same account (ADR-145)."""
    claim_id = api.submitted_claim_id(cl_30418_form())
    other = api.submitted_claim_id(another_persons_form(1, account=canary("financial.account", 0)))
    return claim_id, other


# --- the check runs on its own, and an open signal holds the payout ---


@pytest.mark.req("FRAUD-AUTO-CHECK-HOLD")
def test_a_payout_on_a_claim_nobody_checked_is_held_by_the_check_execution_runs(
    api: Api, db: Database
) -> None:
    """Nobody calls the fraud check: execution runs it and holds on the reused photo."""
    fraud.file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code in (200, 201)
    claim_id = fraud.file_claim(api, "CL-30502")
    payment_id = _approved(api, claim_id, "177000.00")

    executed = api.execute(payment_id)

    assert executed.status_code == 409, executed.text
    assert executed.json()["status"] == "held"
    assert executed.json()["reason"] == "open_fraud_signal"
    assert payments.ledger_entries(db, claim_id) == []
    actions = _audit(db, claim_id)
    assert ("fraud.checked", "allowed", "signals:1;trigger:execution") in actions
    assert ("fraud.signal_raised", "allowed", "photo_reuse") in actions
    assert ("payment.held", "allowed", "open_fraud_signal") in actions
    # A candidate, not a verdict: the claim is not moved to investigation or rejected.
    assert _claim(api, claim_id)["status"] != "investigation"


@pytest.mark.req("FRAUD-AUTO-CHECK-HOLD")
def test_a_claim_with_no_signal_is_paid_after_the_check_execution_runs(
    api: Api, db: Database
) -> None:
    claim_id, payment_id = api.approved_payment()

    executed = api.execute(payment_id)

    assert executed.status_code == 200, executed.text
    assert executed.json()["status"] == "paid"
    assert ("fraud.checked", "allowed", "signals:0;trigger:execution") in _audit(db, claim_id)


# --- an investigator dismisses a signal with a reason ---


@pytest.mark.req("FRAUD-AUTO-CHECK-HOLD")
def test_a_signal_a_later_check_no_longer_raises_still_holds(api: Api, db: Database) -> None:
    """Every check's signals count (owner, 2026-12-13): a new estimate at market rates does
    not take back the inflated one's candidate; a person does."""
    assert api.load_repair_rates().status_code in (200, 201)
    claim_id = fraud.file_claim(api, "CL-30611")
    assert [s["code"] for s in api.fraud_signals(claim_id)] == ["inflated_estimate"]
    normal = api.submit_estimate(claim_id, fraud.fixture("CL-30418", "estimate.json"))
    assert normal.status_code == 201, normal.text
    assert api.fraud_signals(claim_id) == []
    payment_id = _approved(api, claim_id)

    executed = api.execute(payment_id)

    assert (executed.status_code, executed.json()["reason"]) == (409, "open_fraud_signal")
    assert payments.ledger_entries(db, claim_id) == []


@pytest.mark.req("FRAUD-AUTO-CHECK-HOLD")
def test_a_dismissed_signal_no_longer_holds_the_payout(api: Api, db: Database) -> None:
    claim_id, _ = _family(api)
    payment_id = _approved(api, claim_id)
    held = api.execute(payment_id)
    assert (held.status_code, held.json()["reason"]) == (409, "open_fraud_signal")
    [signal] = api.fraud_signals(claim_id)

    dismissed = dismiss(api, claim_id, signal["signal_id"])

    assert dismissed.status_code == 201, dismissed.text
    assert dismissed.json()["open_signals"] == []
    assert ("fraud.signal_dismissed", "allowed", "known_relationship") in _audit(db, claim_id)
    paid = api.execute(payment_id)
    assert (paid.status_code, paid.json()["status"]) == (200, "paid"), paid.text
    assert len(payments.ledger_entries(db, claim_id)) == 1


@pytest.mark.req("FRAUD-AUTO-CHECK-HOLD")
def test_a_third_person_on_a_dismissed_account_holds_the_payout_again(
    api: Api, db: Database
) -> None:
    claim_id, _ = _family(api)
    [signal] = api.fraud_signals(claim_id)
    assert dismiss(api, claim_id, signal["signal_id"]).status_code == 201
    payment_id = _approved(api, claim_id)
    api.submitted_claim_id(another_persons_form(2, account=canary("financial.account", 0)))

    executed = api.execute(payment_id)

    assert (executed.status_code, executed.json()["reason"]) == (409, "open_fraud_signal")
    assert payments.ledger_entries(db, claim_id) == []
