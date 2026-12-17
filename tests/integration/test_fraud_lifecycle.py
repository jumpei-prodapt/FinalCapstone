"""ADR-155 beyond the contract (tests/acceptance/test_fraud_dismissal.py): wrong ids and
states, a payee change reopening a dismissed shared-account signal, the claim status
after a closure, the payee workflow's people kept out of a dismissal, and every check's
copies counting."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select, update

from app.db import Database
from app.fraud.models import FraudSignalDismissal
from app.models import AuditEvent, Payee
from tests.support import payee
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form, new_payee
from tests.support.fraud import another_persons_form

NO_SUCH_ID = "00000000-0000-4000-8000-000000000000"


def _family(api: Api) -> tuple[str, str, dict[str, Any]]:
    claim_id = api.submitted_claim_id(cl_30418_form())
    other = api.submitted_claim_id(another_persons_form(1, account=canary("financial.account", 0)))
    [signal] = api.fraud_signals(claim_id)
    return claim_id, other, signal


def _dismiss(api: Api, claim_id: str, signal_id: str, user: str = "investigator") -> Any:
    return api.call(
        user,
        "POST",
        f"/claims/{claim_id}/fraud-signals/{signal_id}/dismissal",
        json={"reason_code": "known_relationship"},
    )


def _close(api: Api, claim_id: str, case_id: str) -> Any:
    return api.call(
        "investigator",
        "POST",
        f"/claims/{claim_id}/investigations/{case_id}/closure",
        json={"reason_code": "evidence_explained"},
    )


def _status(api: Api, claim_id: str) -> str:
    response = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert response.status_code == 200, response.text
    return str(response.json()["status"])


def test_a_signal_of_another_claim_or_an_unknown_one_is_not_found(api: Api, db: Database) -> None:
    claim_id, other, signal = _family(api)

    assert _dismiss(api, other, signal["signal_id"]).json() == {"detail": "signal_not_found"}
    assert _dismiss(api, claim_id, NO_SUCH_ID).status_code == 404
    with db.session() as session:
        assert session.scalars(select(FraudSignalDismissal)).all() == []
        refused = session.scalars(
            select(AuditEvent.reason).where(
                AuditEvent.action == "fraud.signal_dismiss", AuditEvent.outcome != "allowed"
            )
        ).all()
    assert [str(reason) for reason in refused] == ["signal_not_found", "signal_not_found"]


def test_a_signal_is_dismissed_once(api: Api) -> None:
    claim_id, _, signal = _family(api)
    assert _dismiss(api, claim_id, signal["signal_id"]).status_code == 201

    again = _dismiss(api, claim_id, signal["signal_id"])

    assert (again.status_code, again.json()) == (409, {"detail": "signal_not_open"})


def test_a_case_is_closed_once_and_only_on_its_own_claim(api: Api) -> None:
    claim_id, other, signal = _family(api)
    opened = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])
    case_id = str(opened.json()["case_id"])

    assert _close(api, other, case_id).json() == {"detail": "case_not_found"}
    assert _close(api, claim_id, NO_SUCH_ID).status_code == 404
    assert _close(api, claim_id, case_id).status_code == 200
    again = _close(api, claim_id, case_id)
    assert (again.status_code, again.json()) == (409, {"detail": "case_not_open"})


def test_the_claim_stays_under_investigation_while_another_case_is_open(api: Api) -> None:
    claim_id, _, signal = _family(api)
    first = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])
    assert api.open_investigation(claim_id).status_code == 201

    assert _close(api, claim_id, str(first.json()["case_id"])).status_code == 200

    assert _status(api, claim_id) == "investigation"


def test_a_closure_never_rejects_the_claim(api: Api) -> None:
    claim_id, _, signal = _family(api)
    opened = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])

    closed = _close(api, claim_id, str(opened.json()["case_id"]))

    assert closed.status_code == 200
    assert _status(api, claim_id) == "in_review"


def test_a_payee_change_opens_a_dismissed_shared_account_signal_again(api: Api) -> None:
    """The rule reads the payee: a new payee version is new evidence (ADR-155, 3A)."""
    claim_id, _, signal = _family(api)
    assert _dismiss(api, claim_id, signal["signal_id"]).status_code == 201
    payee.requested(api, claim_id, new_payee())

    signals = api.fraud_signals(claim_id)
    open_ids = [s["signal_id"] for s in signals if s["code"] == "shared_bank_account"]
    assert len(open_ids) == 1
    assert _dismiss(api, claim_id, open_ids[0]).status_code == 201


@pytest.mark.parametrize("step", ["verified_by", "approved_by"])
def test_who_handled_a_payee_change_cannot_dismiss(api: Api, db: Database, step: str) -> None:
    claim_id, _, signal = _family(api)
    with db.session() as session:
        session.execute(
            update(Payee).where(Payee.claim_id == claim_id).values({step: "investigator"})
        )

    response = _dismiss(api, claim_id, signal["signal_id"])

    assert (response.status_code, response.json()) == (403, {"detail": "separation_of_duties"})


def test_a_signal_on_every_check_counts_until_a_person_acts(api: Api) -> None:
    """Two checks store two copies; one dismissal covers both, so none stays open."""
    claim_id, _, first = _family(api)
    [second] = api.fraud_signals(claim_id)
    assert second["signal_id"] != first["signal_id"]

    response = _dismiss(api, claim_id, first["signal_id"])

    assert response.status_code == 201
    assert response.json()["open_signals"] == []
