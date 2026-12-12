"""Regression tests for the independent review of slice 0 (Codex, model gpt-6.3-astra).

Races are reproduced deterministically: a hook runs a second request just before a chosen
SQL statement of the first, usually its first write, so the first request acts on what it
read before the second one landed. These tests pin SQLite, where reads take no locks, so
the interleaving is possible; on PostgreSQL the claim row lock would make the second
request wait instead (threaded tests to come, docs/weaknesses.md W2).
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event, text

from app import audit, payments, users
from app.db import Database
from tests.support.api import Api, new_key
from tests.support.forms import cl_30418_form


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'race.db'}"


def first_write(statement: str) -> bool:
    return statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))


def containing(needle: str) -> Callable[[str], bool]:
    return lambda statement: needle in statement


@contextmanager
def before_statement(
    db: Database, matches: Callable[[str], bool], action: Callable[[], None]
) -> Iterator[None]:
    """Run action once, just before the first SQL statement that matches."""
    fired = False

    def hook(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        nonlocal fired
        if not fired and matches(statement):
            fired = True
            action()

    event.listen(db.engine, "before_cursor_execute", hook)
    try:
        yield
    finally:
        event.remove(db.engine, "before_cursor_execute", hook)


def test_late_approval_cannot_reopen_a_paid_payment(api: Api, db: Database) -> None:
    """Finding 1: an approval racing a completed payout flipped status back to approved."""
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00", user="adj_a").json()["payment_id"]

    def senior_approves_and_it_is_paid() -> None:
        assert api.approve(payment_id, "senior").status_code == 200
        assert api.execute(payment_id).status_code == 200

    with before_statement(db, first_write, senior_approves_and_it_is_paid):
        late = api.approve(payment_id, "adj_b")

    assert late.status_code == 409
    assert api.payment(payment_id)["status"] == "paid"
    assert len(payments.ledger_entries(db, claim_id)) == 1
    actions = [e.action for e in audit.events(db, claim_id=claim_id) if e.outcome == "allowed"]
    assert actions[-1] == "payment.executed"


@pytest.mark.parametrize(
    "tamper",
    [
        "UPDATE payment_requests SET policy_clause = 'EXCL-9'",
        "UPDATE payment_requests SET reason = 'different justification'",
        "UPDATE payment_requests SET requested_by = 'manager'",
        "UPDATE payment_requests SET claim_id = 'CL-40001'",
    ],
)
def test_approval_does_not_cover_a_changed_payment(api: Api, db: Database, tamper: str) -> None:
    """Finding 2: approvals were bound to amount and payee version only."""
    other = cl_30418_form(
        claim_id="CL-40001",
        incident_date="2026-10-01",
        reported_date="2026-10-02",
        description="Hail damage on the roof.",
    )
    api.submitted_claim_id(other)
    claim_id, payment_id = api.approved_payment()

    with db.engine.begin() as connection:
        connection.execute(text(tamper + " WHERE payment_id = :p"), {"p": payment_id})

    response = api.execute(payment_id)

    assert response.status_code == 409
    assert response.json()["reason"] == "approval_required"
    assert payments.ledger_entries(db, claim_id) == []
    assert payments.ledger_entries(db, "CL-40001") == []


@pytest.mark.parametrize(
    "window",
    [containing("FROM claims"), first_write],
    ids=["before-exists-check", "before-first-write"],
)
def test_identical_resend_racing_the_first_submission_is_a_replay(
    api: Api, db: Database, window: Callable[[str], bool]
) -> None:
    """Finding 3: a resend that raced the first request got 409 claim_exists, not a replay."""
    key = new_key("claim")
    form = cl_30418_form()
    inner: dict[str, Any] = {}

    def first_request_lands() -> None:
        response = api.submit_claim(form, key=key)
        inner["status"] = response.status_code

    with before_statement(db, window, first_request_lands):
        resend = api.submit_claim(form, key=key)

    assert inner["status"] == 201
    assert resend.status_code == 200, resend.text
    assert resend.json() == {"claim_id": "CL-30418", "status": "received", "created": False}


def test_revoked_approver_no_longer_authorises_execution(api: Api, db: Database) -> None:
    """Review probe: an approval by a user revoked before execution still paid out."""
    claim_id, payment_id = api.approved_payment()
    users.revoke_user(db, "senior")

    response = api.execute(payment_id)

    assert response.status_code == 409
    assert response.json()["reason"] == "approval_required"
    assert payments.ledger_entries(db, claim_id) == []
    payment = api.payment(payment_id)
    assert payment["status"] == "proposed", "the payment goes back for approval"
    assert [a["voided_reason"] for a in payment["approvals"]] == ["approval_no_longer_valid"]
    voided = [
        e for e in audit.events(db, claim_id=claim_id) if e.action == "payment.approval_voided"
    ]
    assert [e.reason for e in voided] == ["approval_no_longer_valid"]


def test_another_approver_can_approve_after_revocation(api: Api, db: Database) -> None:
    """Positive control for the test above: the payment is not stuck."""
    claim_id, payment_id = api.approved_payment()
    users.revoke_user(db, "senior")
    assert api.execute(payment_id).status_code == 409

    assert api.approve(payment_id, "senior_b").status_code == 200

    assert api.execute(payment_id).status_code == 200
    entries = payments.ledger_entries(db, claim_id)
    assert [e.payment_id for e in entries] == [payment_id]
