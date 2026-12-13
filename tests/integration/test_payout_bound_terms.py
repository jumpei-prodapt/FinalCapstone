"""W68: the paying update re-checks every term the approval MAC bound (red line 3).

Execution checks the approval on the payment row it read, then pays with a compare-and-set.
Every writer in the app takes the claim lock first, so these tests bypass the app entirely:
a hook changes one bound term through the raw database cursor of the executing connection,
just before the paying UPDATE runs (after the MAC check). Without the guard the update paid
the changed row; with it the payout is refused, audited and never written to the ledger.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event

from app import audit, payments
from app.db import Database
from tests.support.api import Api


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'payout.db'}"


TAMPERS = {
    "amount": "UPDATE payment_requests SET amount_paise = amount_paise + 100",
    "reserve": "UPDATE payment_requests SET reserve_paise = 1",
    "excess_reason_code": "UPDATE payment_requests SET excess_reason_code = 'other'",
    "policy_clause": "UPDATE payment_requests SET policy_clause = 'OD-9'",
    "payee_account": "UPDATE payees SET account_token = 'tok_tampered'",
    "payee_new_version": (
        "INSERT INTO payees (claim_id, version, account_token, ifsc_token, holder_token,"
        " verification, created_by, created_at)"
        " SELECT claim_id, version + 1, 'tok_tampered', ifsc_token, holder_token,"
        " verification, created_by, created_at FROM payees"
    ),
}


def _paying_update(statement: str) -> bool:
    return statement.lstrip().upper().startswith("UPDATE PAYMENT_REQUESTS SET STATUS")


@pytest.mark.parametrize("term", list(TAMPERS))
def test_a_term_changed_after_the_approval_check_is_not_paid(
    api: Api, db: Database, term: str
) -> None:
    claim_id, payment_id = api.approved_payment()
    fired: list[str] = []

    def tamper(_conn: Any, cursor: Any, statement: str, *_args: Any) -> None:
        if not fired and _paying_update(statement):
            fired.append(statement)
            cursor.execute(TAMPERS[term])  # the raw cursor: no app code, no claim lock

    event.listen(db.engine, "before_cursor_execute", tamper)
    try:
        first = api.execute(payment_id)
    finally:
        event.remove(db.engine, "before_cursor_execute", tamper)

    assert fired, "the paying update never ran, so the test proves nothing"
    assert first.status_code == 409, first.text
    assert payments.ledger_entries(db, claim_id) == []
    refusals = [
        (e.action, e.outcome, e.reason)
        for e in audit.events(db, claim_id)
        if e.action == "payment.execute"
    ]
    assert refusals == [("payment.execute", "denied", "state_changed")]
    assert "payment.executed" not in [e.action for e in audit.events(db, claim_id)]

    # Idempotent: executing again still pays nothing (the approval no longer matches).
    again = api.execute(payment_id)
    assert again.status_code == 409, again.text
    assert payments.ledger_entries(db, claim_id) == []
    assert api.payment(payment_id)["status"] != "paid"
    assert audit.verify_chain(db)


def test_an_unchanged_payment_is_still_paid_once(api: Api, db: Database) -> None:
    """The guard adds conditions only: the untouched payout pays exactly as before."""
    claim_id, payment_id = api.approved_payment()

    assert api.execute(payment_id).status_code == 200
    assert api.execute(payment_id).status_code == 200
    assert len(payments.ledger_entries(db, claim_id)) == 1
