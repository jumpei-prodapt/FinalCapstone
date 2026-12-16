"""ADR-143 option 4, part A: every payout refusal leaves a row; a replay leaves none.

The audit log holds every state change and every refusal. A replay that changes nothing
and returns the first result is logged (ids only), not audited. Each refusal is checked
with its reason code, which the random walk's I4 does not look at.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app import audit, payments
from app.db import Database
from tests.conftest import LogCapture
from tests.integration._race import before_statement, first_write
from tests.support.api import Api, new_key


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    # The race below needs SQLite, where reads take no locks (tests/integration/_race.py).
    return f"sqlite:///{tmp_path / 'attempts.db'}"


def _denials(db: Database, actor: str) -> list[str]:
    return [
        e.reason or ""
        for e in audit.events(db)
        if e.outcome == "denied" and e.actor == actor and e.action == "payment.approve"
    ]


def _logged(capture: LogCapture, event: str) -> list[dict[str, object]]:
    return [dict(r.fields) for r in capture.records if getattr(r, "event", "") == event]


@pytest.mark.parametrize("state", ["approved", "paid"])
@pytest.mark.parametrize(
    ("presser", "status", "reason"),
    [
        ("adj_a", 403, "self_approval"),  # the requester
        ("adj_b", 403, "authority_limit"),  # an adjuster: Rs 2 lakh, the payment is 4.2
        ("manager", 409, "payment_not_awaiting_approval"),  # has the authority
    ],
)
def test_a_stale_approve_is_refused_under_its_real_reason_and_audited(
    api: Api, db: Database, state: str, presser: str, status: int, reason: str
) -> None:
    claim_id, payment_id = api.approved_payment("420000.00")
    if state == "paid":
        assert api.execute(payment_id).status_code == 200
    before = len(audit.events(db))

    response = api.approve(payment_id, presser)

    assert response.status_code == status, response.text
    assert response.json()["detail"] == reason
    assert _denials(db, presser) == [reason]
    assert len(audit.events(db)) == before + 1
    payment = api.payment(payment_id)
    assert payment["status"] == state
    assert [a["approver"] for a in payment["approvals"]] == ["senior"]
    assert len(payments.ledger_entries(db, claim_id)) == (1 if state == "paid" else 0)
    assert audit.verify_chain(db)


def test_the_loser_of_an_approval_race_is_refused_and_audited(api: Api, db: Database) -> None:
    """adj_b reads `proposed`, then senior approves and the payment is paid before adj_b's
    first write: the compare-and-set refuses adj_b, and the refusal is a row."""
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00", user="adj_a").json()["payment_id"]

    def senior_approves_and_it_is_paid() -> None:
        assert api.approve(payment_id, "senior").status_code == 200
        assert api.execute(payment_id).status_code == 200

    with before_statement(db, first_write, senior_approves_and_it_is_paid):
        late = api.approve(payment_id, "adj_b")

    assert late.status_code == 409
    assert late.json()["detail"] == "payment_not_awaiting_approval"
    assert _denials(db, "adj_b") == ["payment_not_awaiting_approval"]
    assert api.payment(payment_id)["status"] == "paid"
    assert len(payments.ledger_entries(db, claim_id)) == 1
    assert audit.verify_chain(db)


def test_a_resent_proposal_returns_the_first_payment_and_is_logged_not_audited(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    claim_id = api.submitted_claim_id()
    key = new_key("pay")
    first = api.propose(claim_id, "150000.00", key=key)
    assert first.status_code == 201, first.text
    before = len(audit.events(db))

    again = api.propose(claim_id, "150000.00", key=key)

    assert again.status_code == 200, again.text
    payment_id = first.json()["payment_id"]
    assert again.json()["payment_id"] == payment_id
    assert len(audit.events(db)) == before, "a replay changes nothing and writes no row"
    assert _logged(log_capture, "payment.request_replayed") == [
        {"claim_id": claim_id, "payment_id": payment_id, "actor": "adj_a"}
    ]
    assert len(api.payments_of(claim_id)) == 1


def test_an_execution_resent_after_payment_answers_paid_and_is_logged_not_audited(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    """Also the test W218 asked for: without the "already paid" return in `_execute`, the
    second call is refused (and audited) instead of answering the first result."""
    claim_id, payment_id = api.approved_payment("150000.00")
    assert api.execute(payment_id).status_code == 200
    before = len(audit.events(db))

    again = api.execute(payment_id)

    assert again.status_code == 200, again.text
    assert again.json()["status"] == "paid"
    assert len(audit.events(db)) == before, "a replay changes nothing and writes no row"
    assert _logged(log_capture, "payment.execute_replayed") == [
        {"claim_id": claim_id, "payment_id": payment_id, "actor": "settlement"}
    ]
    assert len(payments.ledger_entries(db, claim_id)) == 1
