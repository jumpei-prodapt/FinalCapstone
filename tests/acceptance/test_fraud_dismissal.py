"""FRAUD-SIGNAL-DISMISS (ADR-155): an investigator dismisses a fraud signal, or closes an
investigation case as cleared, with a reason code from a fixed list.

- `POST /claims/{id}/fraud-signals/{signal_id}/dismissal` `{reason_code}` (investigator):
  201, audited `fraud.signal_dismissed` with the code. The dismissed signal refers nothing
  to investigation; a copy a later check stores stays dismissed; a claim the dismissed
  signal did not link (a third person on the same account) opens it again.
- `POST /claims/{id}/investigations/{case_id}/closure` `{reason_code}` (investigator):
  closes the case as cleared, audited `investigation.closed`, and dismisses the signal it
  cites; the case's hold ends and the claim leaves `investigation`.
- Neither route rejects a claim (red line 2); a free-text reason is refused (red line 1).
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.db import Database
from app.models import AuditEvent
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.fraud import another_persons_form
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim, recommended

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


# --- an investigator dismisses a signal with a reason ---


@pytest.mark.req("FRAUD-SIGNAL-DISMISS")
def test_a_dismissed_signal_no_longer_blocks_fast_track(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    claim_id = prepared_claim(api, app, fake_llm).claim_id
    api.submitted_claim_id(another_persons_form(1, account=canary("financial.account", 0)))
    [signal] = api.fraud_signals(claim_id)
    before = recommended(api, claim_id)
    assert before["recommendation"] == "refer_to_investigation"

    assert dismiss(api, claim_id, signal["signal_id"]).status_code == 201
    after = recommended(api, claim_id)

    assert after["recommendation"] == "fast_track", after["reasons"]
    assert "fraud_signal_open" not in {reason["code"] for reason in after["reasons"]}


@pytest.mark.req("FRAUD-SIGNAL-DISMISS")
def test_a_copy_stays_dismissed_and_a_third_person_on_the_account_opens_it_again(
    api: Api, db: Database
) -> None:
    claim_id, other = _family(api)
    [signal] = api.fraud_signals(claim_id)
    dismissed = dismiss(api, claim_id, signal["signal_id"])
    assert dismissed.status_code == 201, dismissed.text
    assert dismissed.json()["open_signals"] == []
    assert ("fraud.signal_dismissed", "allowed", "known_relationship") in _audit(db, claim_id)

    # The same candidate stored again by a later check stays dismissed.
    [copy] = api.fraud_signals(claim_id)
    assert copy["signal_id"] != signal["signal_id"]
    assert dismiss(api, claim_id, copy["signal_id"]).json() == {"detail": "signal_not_open"}

    # A third person names the same account: a claim the dismissal never saw.
    third = api.submitted_claim_id(another_persons_form(2, account=canary("financial.account", 0)))
    [reopened] = api.fraud_signals(claim_id)

    assert reopened["code"] == SHARED_ACCOUNT
    assert sorted(reopened["linked_claims"]) == sorted([other, third])
    again = dismiss(api, claim_id, reopened["signal_id"])
    assert again.status_code == 201, again.text  # it was open


@pytest.mark.req("FRAUD-SIGNAL-DISMISS")
def test_closing_a_case_as_cleared_ends_its_hold(api: Api, db: Database) -> None:
    claim_id, _ = _family(api)
    payment_id = _approved(api, claim_id)
    [signal] = api.fraud_signals(claim_id)
    opened = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])
    assert opened.status_code == 201, opened.text
    case_id = opened.json()["case_id"]
    assert dismiss(api, claim_id, signal["signal_id"]).status_code == 409  # its case decides
    held = api.execute(payment_id)
    assert (held.status_code, held.json()["reason"]) == (409, "open_investigation")

    closed = api.call(
        "investigator",
        "POST",
        f"/claims/{claim_id}/investigations/{case_id}/closure",
        json={"reason_code": "verified_with_claimant"},
    )

    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"
    assert _claim(api, claim_id)["status"] != "investigation"
    actions = _audit(db, claim_id)
    assert ("investigation.closed", "allowed", "verified_with_claimant") in actions
    assert ("fraud.signal_dismissed", "allowed", "verified_with_claimant") in actions
    paid = api.execute(payment_id)
    assert (paid.status_code, paid.json()["status"]) == (200, "paid"), paid.text


@pytest.mark.req("FRAUD-SIGNAL-DISMISS")
def test_a_reason_is_a_code_from_the_list(api: Api) -> None:
    claim_id, _ = _family(api)
    [signal] = api.fraud_signals(claim_id)

    for body in ({}, {"reason_code": "family says so"}, {"reason_code": "rejected"}):
        response = api.call(
            "investigator",
            "POST",
            f"/claims/{claim_id}/fraud-signals/{signal['signal_id']}/dismissal",
            json=body,
        )
        assert response.status_code == 422, response.text
    [still] = api.fraud_signals(claim_id)
    assert still["code"] == SHARED_ACCOUNT
