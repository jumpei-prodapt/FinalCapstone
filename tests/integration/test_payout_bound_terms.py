"""W68: the paying update re-checks every term the approval MAC bound (red line 3).

Execution checks the approval on the payment row it read, then pays with a compare-and-set.
Every writer in the app takes the claim lock first, so these tests bypass the app entirely:
a hook changes one bound term through the raw database cursor of the executing connection,
just before the paying UPDATE runs (after the MAC check). Without the guard the update paid
the changed row; with it the payout is refused, audited and never written to the ledger.
The hook uses the executing connection, so the tests run on SQLite and on PostgreSQL alike;
they do not show a second transaction committing mid-statement (W70).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import event, text

from app import audit, idempotency, payments
from app.db import Database
from tests.support.api import Api

TAMPERS = {
    "amount": "UPDATE payment_requests SET amount_paise = amount_paise + 100",
    "reserve": "UPDATE payment_requests SET reserve_paise = 1",
    "excess_reason_code": "UPDATE payment_requests SET excess_reason_code = 'other'",
    "policy_clause": "UPDATE payment_requests SET policy_clause = 'OD-9'",
    "currency": "UPDATE payment_requests SET currency = 'USD'",
    "reason": "UPDATE payment_requests SET reason = 'changed'",
    "requested_by": "UPDATE payment_requests SET requested_by = 'adj_b'",
    "payee_account": "UPDATE payees SET account_token = 'tok_tampered'",
    "payee_ifsc": "UPDATE payees SET ifsc_token = 'tok_tampered'",
    "payee_holder": "UPDATE payees SET holder_token = 'tok_tampered'",
    "approval_voided": "UPDATE approvals SET valid = false",
    "approver_role": "UPDATE approvals SET approver_role = 'claims_manager'",
    "approver": "UPDATE approvals SET approver = 'senior_b'",
    "payee_new_version": (
        "INSERT INTO payees (claim_id, version, account_token, ifsc_token, holder_token,"
        " verification, created_by, created_at)"
        " SELECT claim_id, version + 1, 'tok_tampered', ifsc_token, holder_token,"
        " verification, created_by, created_at FROM payees"
    ),
}


def _paying_update(statement: str) -> bool:
    return statement.lstrip().upper().startswith("UPDATE PAYMENT_REQUESTS SET STATUS")


def _execute_with(api: Api, db: Database, payment_id: str, sql: str) -> Any:
    fired: list[str] = []

    def tamper(_conn: Any, cursor: Any, statement: str, *_args: Any) -> None:
        if not fired and _paying_update(statement):
            fired.append(statement)
            cursor.execute(sql)  # the raw cursor: no app code, no claim lock

    event.listen(db.engine, "before_cursor_execute", tamper)
    try:
        response = api.execute(payment_id)
    finally:
        event.remove(db.engine, "before_cursor_execute", tamper)
    assert fired, "the paying update never ran, so the test proves nothing"
    return response


def _with_reserve_and_code(api: Api, db: Database) -> tuple[str, str]:
    """A payment proposed above a reserve with its reason code, then approved: the nullable
    bound terms are set, so clearing them is a change too."""
    claim_id = api.submitted_claim_id()
    payment_id = str(api.propose(claim_id, "420000.00").json()["payment_id"])
    with db.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE payment_requests SET reserve_paise = 100,"
                " excess_reason_code = 'hidden_damage' WHERE payment_id = :p"
            ),
            {"p": payment_id},
        )
    assert api.approve(payment_id, "senior").status_code == 200
    return claim_id, payment_id


@pytest.mark.parametrize("term", list(TAMPERS))
def test_a_term_changed_after_the_approval_check_is_not_paid(
    api: Api, db: Database, term: str
) -> None:
    claim_id, payment_id = api.approved_payment()

    first = _execute_with(api, db, payment_id, TAMPERS[term])

    assert first.status_code == 409, first.text
    assert payments.ledger_entries(db, claim_id) == []
    refusals = [
        (e.action, e.outcome, e.reason)
        for e in audit.events(db, claim_id)
        if e.action == "payment.execute"
    ]
    assert refusals == [("payment.execute", "denied", "state_changed")]
    assert "payment.executed" not in [e.action for e in audit.events(db, claim_id)]

    # Idempotent: executing again still pays nothing; the approval no longer matches, so
    # it is voided and the payment goes back for approval.
    again = api.execute(payment_id)
    assert again.status_code == 409, again.text
    assert again.json()["reason"] == "approval_required"
    assert payments.ledger_entries(db, claim_id) == []
    assert api.payment(payment_id)["status"] == "proposed"
    assert audit.verify_chain(db)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE payment_requests SET excess_reason_code = NULL",
        "UPDATE payment_requests SET reserve_paise = NULL",
        "UPDATE payment_requests SET excess_reason_code = 'other'",
        "UPDATE payment_requests SET reserve_paise = 200",
    ],
    ids=["code-cleared", "reserve-cleared", "code-changed", "reserve-changed"],
)
def test_a_set_reserve_or_code_changed_after_the_check_is_not_paid(
    api: Api, db: Database, sql: str
) -> None:
    claim_id, payment_id = _with_reserve_and_code(api, db)

    assert _execute_with(api, db, payment_id, sql).status_code == 409
    assert payments.ledger_entries(db, claim_id) == []


def test_a_payment_with_a_reserve_and_code_is_paid_when_untouched(api: Api, db: Database) -> None:
    claim_id, payment_id = _with_reserve_and_code(api, db)

    assert api.execute(payment_id).status_code == 200
    assert len(payments.ledger_entries(db, claim_id)) == 1


def test_the_update_guards_every_term_the_mac_binds(
    api: Api, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """approval_mac and _bound_terms list the bound terms separately: a term added to one
    and not the other fails here."""
    seen: list[set[str]] = []
    canonical = idempotency.canonical

    def capture(value: Any) -> Any:
        if isinstance(value, dict) and "approver_role" in value:
            seen.append(set(value))
        return canonical(value)

    monkeypatch.setattr(payments.idempotency, "canonical", capture)
    api.approved_payment()

    guarded = {column.key for column in payments.BOUND_PAYMENT_COLUMNS}
    guarded |= set(payments.BOUND_PAYEE_COLUMNS)
    guarded |= {"payment_id", "approver", "approver_role"}  # the update's id; the approval row
    assert seen and all(keys == guarded for keys in seen)


def test_an_unchanged_payment_is_still_paid_once(api: Api, db: Database) -> None:
    """The guard adds conditions only: the untouched payout pays exactly as before."""
    claim_id, payment_id = api.approved_payment()

    assert api.execute(payment_id).status_code == 200
    assert api.execute(payment_id).status_code == 200
    assert len(payments.ledger_entries(db, claim_id)) == 1
