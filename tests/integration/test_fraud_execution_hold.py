"""ADR-155, the execution hold beyond the contract (tests/acceptance/test_fraud_auto_check.py):
a check that fails holds the payout with a fixed code, rolled back, audited, and leaks no
exception text."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app import payments
from app.db import Database
from app.fraud import lifecycle, service
from app.fraud.models import FraudCheck
from app.models import AuditEvent
from tests.support.api import Api


@pytest.mark.parametrize(
    ("module", "name"),
    [(service, "run_locked"), (lifecycle, "open_signals")],
    ids=["check", "read"],
)
def test_a_check_that_fails_holds_the_payout_with_a_fixed_code(
    api: Api, db: Database, monkeypatch: pytest.MonkeyPatch, module: object, name: str
) -> None:
    """The check itself, or the read of open signals after it, raises: both end held."""
    claim_id, payment_id = api.approved_payment()

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("canary text that must not leave the process")

    monkeypatch.setattr(module, name, broken)
    executed = api.execute(payment_id)

    assert executed.status_code == 409, executed.text
    assert executed.json()["status"] == "held"
    assert executed.json()["reason"] == "fraud_check_failed"
    assert "canary" not in executed.text
    assert payments.ledger_entries(db, claim_id) == []
    with db.session() as session:
        assert (
            session.scalars(select(FraudCheck).where(FraudCheck.claim_id == claim_id)).all() == []
        )
        held = session.scalars(
            select(AuditEvent.reason).where(
                AuditEvent.claim_id == claim_id, AuditEvent.action == "payment.held"
            )
        ).all()
    assert held == ["fraud_check_failed"]

    monkeypatch.undo()
    paid = api.execute(payment_id)
    assert (paid.status_code, paid.json()["status"]) == (200, "paid"), paid.text
