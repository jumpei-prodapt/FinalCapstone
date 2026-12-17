"""NEG-FRAUD-DISMISS (ADR-155): only an investigator may dismiss a fraud signal or close an
investigation case, and not one who proposed or approved a payout on that claim.

- Any other role gets 403 `role`, checked before the signal or case is looked up, and an
  audit row `fraud.signal_dismiss` or `investigation.close` with reason `role`.
- An investigator who requested or approved a payout on the claim gets 403
  `separation_of_duties`, audited the same way (the payee-change steps:
  tests/integration/test_fraud_lifecycle.py).
- A refusal changes nothing: the signal stays open; the case stays open and still holds
  the payout.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select, update

from app.db import Database
from app.models import Approval, AuditEvent, PaymentRequest
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.fraud import another_persons_form

NOT_INVESTIGATORS = ("intake", "adj_a", "senior", "manager", "settlement")


def _refusals(db: Database, claim_id: str, action: str) -> list[tuple[str, str | None]]:
    with db.session() as session:
        rows = session.scalars(
            select(AuditEvent)
            .where(AuditEvent.claim_id == claim_id, AuditEvent.action == action)
            .order_by(AuditEvent.id)
        ).all()
        return [(row.actor, row.reason) for row in rows if row.outcome != "allowed"]


def _signal_on_a_paid_for_claim(api: Api) -> tuple[str, str, str]:
    """A claim sharing an account with another person's claim, a payout proposed by adj_a
    and approved by the senior adjuster, and the shared-account signal."""
    claim_id = api.submitted_claim_id(cl_30418_form())
    api.submitted_claim_id(another_persons_form(1, account=canary("financial.account", 0)))
    proposed = api.propose(claim_id, "150000.00")
    assert proposed.status_code == 201, proposed.text
    payment_id = str(proposed.json()["payment_id"])
    assert api.approve(payment_id, "senior").status_code == 200
    [signal] = api.fraud_signals(claim_id)
    return claim_id, payment_id, str(signal["signal_id"])


def _dismiss(api: Api, user: str, claim_id: str, signal_id: str) -> Any:
    return api.call(
        user,
        "POST",
        f"/claims/{claim_id}/fraud-signals/{signal_id}/dismissal",
        json={"reason_code": "known_relationship"},
    )


def _close(api: Api, user: str, claim_id: str, case_id: str) -> Any:
    return api.call(
        user,
        "POST",
        f"/claims/{claim_id}/investigations/{case_id}/closure",
        json={"reason_code": "insufficient_evidence"},
    )


def _still_held(api: Api, payment_id: str, reason: str) -> None:
    executed = api.execute(payment_id)
    assert (executed.status_code, executed.json()["reason"]) == (409, reason), executed.text


@pytest.mark.req("NEG-FRAUD-DISMISS")
def test_no_other_role_dismisses_a_signal(api: Api, db: Database) -> None:
    claim_id, _, signal_id = _signal_on_a_paid_for_claim(api)

    for user in NOT_INVESTIGATORS:
        response = _dismiss(api, user, claim_id, signal_id)
        assert response.status_code == 403, (user, response.text)
        assert response.json() == {"detail": "role"}

    refused = _refusals(db, claim_id, "fraud.signal_dismiss")
    assert sorted(refused) == sorted((user, "role") for user in NOT_INVESTIGATORS)
    # Nothing changed: the signal is still open for the investigator to decide.
    assert _dismiss(api, "investigator", claim_id, signal_id).status_code == 201


@pytest.mark.req("NEG-FRAUD-DISMISS")
def test_no_other_role_closes_a_case(api: Api, db: Database) -> None:
    claim_id, payment_id, signal_id = _signal_on_a_paid_for_claim(api)
    opened = api.open_investigation_for(claim_id, "shared_bank_account", signal_id)
    assert opened.status_code == 201, opened.text
    case_id = str(opened.json()["case_id"])

    for user in NOT_INVESTIGATORS:
        response = _close(api, user, claim_id, case_id)
        assert response.status_code == 403, (user, response.text)
        assert response.json() == {"detail": "role"}

    refused = _refusals(db, claim_id, "investigation.close")
    assert sorted(refused) == sorted((user, "role") for user in NOT_INVESTIGATORS)
    _still_held(api, payment_id, "open_investigation")


@pytest.mark.req("NEG-FRAUD-DISMISS")
@pytest.mark.parametrize("involvement", ["requested", "approved"])
def test_an_investigator_who_handled_the_payout_cannot_clear_the_claim(
    api: Api, db: Database, involvement: str
) -> None:
    """Roles can change over time: the investigator account is recorded as having requested
    or approved the claim's payout (written in the database, as no route lets an
    investigator do either today)."""
    claim_id, payment_id, signal_id = _signal_on_a_paid_for_claim(api)
    with db.session() as session:
        if involvement == "requested":
            session.execute(
                update(PaymentRequest)
                .where(PaymentRequest.payment_id == payment_id)
                .values(requested_by="investigator")
            )
        else:
            session.execute(
                update(Approval)
                .where(Approval.payment_id == payment_id)
                .values(approver="investigator")
            )

    response = _dismiss(api, "investigator", claim_id, signal_id)

    assert response.status_code == 403, response.text
    assert response.json() == {"detail": "separation_of_duties"}
    assert _refusals(db, claim_id, "fraud.signal_dismiss") == [
        ("investigator", "separation_of_duties")
    ]
    opened = api.open_investigation_for(claim_id, "shared_bank_account", signal_id)
    assert opened.status_code == 201, opened.text
    closing = _close(api, "investigator", claim_id, str(opened.json()["case_id"]))
    assert closing.status_code == 403, closing.text
    assert closing.json() == {"detail": "separation_of_duties"}
    assert _refusals(db, claim_id, "investigation.close") == [
        ("investigator", "separation_of_duties")
    ]
