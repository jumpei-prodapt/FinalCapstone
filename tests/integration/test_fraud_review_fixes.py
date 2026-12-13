"""Regression tests for the multi-review of the fraud checks (Codex F01-F14, agy).

Races are reproduced deterministically as in test_review_findings.py: a hook runs a second
request just before the first write of the first one, on a file SQLite database.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import Database
from app.fraud.models import Estimate, FraudCheck, InvestigationCitation, RepairRateSet
from app.models import AuditEvent, InvestigationCase
from tests.integration._race import before_statement, first_write
from tests.support import fraud
from tests.support.api import Api, new_key
from tests.support.forms import canary


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'fraud.db'}"


def _estimate(claim: str = "CL-30418", **overrides: Any) -> dict[str, Any]:
    raw = fraud.fixture(claim, "estimate.json")
    body = {
        "garage_id": raw["garage_id"],
        "garage_name": raw["garage_name"],
        "currency": "INR",
        "items": [{"item": i["item"], "amount": f"{i['amount']}.00"} for i in raw["items"]],
        "total": f"{raw['total']}.00",
    }
    body.update(overrides)
    return body


def _post_estimate(api: Api, claim_id: str, body: dict[str, Any], user: str = "intake") -> Any:
    return api.call(
        user, "POST", f"/claims/{claim_id}/estimates", json=body, idempotency_key=new_key("e")
    )


# --- F01: no sensitive value stored or audited in clear from reference data or codes ---


def test_an_account_number_is_not_a_garage_id(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    account = canary("financial.account")
    response = _post_estimate(api, claim_id, _estimate(garage_id=account))
    assert response.status_code == 422
    assert account not in response.text


@pytest.mark.parametrize("data_class", ["personal.email", "personal.phone"])
def test_a_personal_value_in_a_rate_item_is_refused(
    api: Api, db: Database, data_class: str
) -> None:
    value = canary(data_class)
    body = {"version": "v1", "rates": {f"bumper {value}": "100.00"}}
    response = api.call("manager", "PUT", "/reference/repair-rates", json=body)
    assert response.status_code == 422, response.text
    assert value not in response.text
    with db.session() as session:
        assert session.scalars(select(RepairRateSet)).first() is None


def test_the_rate_audit_row_carries_no_caller_text(api: Api, db: Database) -> None:
    assert api.load_repair_rates().status_code == 201
    with db.session() as session:
        row = session.scalars(
            select(AuditEvent).where(AuditEvent.action == "repair_rates.loaded")
        ).one()
        assert row.reason is None and row.target_id is not None


# --- F02: the claim's known values cannot change under an estimate being stored ---


def test_a_payee_name_added_meanwhile_is_still_tokenised(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    holder = " ".join(reversed(canary("personal.name").split()))  # a name the claim did not have
    payee = {
        "account_holder": holder,
        "account_number": canary("financial.account", 1),
        "ifsc": canary("financial.ifsc", 1),
    }

    def payee_changes() -> None:
        assert api.call("adj_a", "POST", f"/claims/{claim_id}/payee", json=payee).status_code == 201

    body = _estimate(garage_name=f"garage of {holder.lower()}")
    with before_statement(db, first_write, payee_changes):
        assert _post_estimate(api, claim_id, body).status_code == 201
    with db.session() as session:
        stored = session.scalars(select(Estimate)).one()
        assert holder.lower() not in stored.garage_name_tokenised.lower()


# --- F03: each claim's latest estimate, chosen before the garage filter ---


def test_a_claim_that_left_the_garage_is_not_linked(api: Api) -> None:
    assert api.load_repair_rates().status_code == 201
    ids = {claim: fraud.file_claim(api, claim) for claim in ("CL-30611", "CL-30612")}
    [signal] = api.fraud_signals(ids["CL-30611"])
    assert signal["linked_claims"] == [ids["CL-30612"]]

    assert _post_estimate(api, ids["CL-30612"], _estimate("CL-30418")).status_code == 201
    assert api.fraud_signals(ids["CL-30612"]) == []
    [signal] = api.fraud_signals(ids["CL-30611"])
    assert signal["linked_claims"] == []


# --- F04: item names in title case still match the rates ---


def test_title_case_items_are_matched(api: Api) -> None:
    assert api.load_repair_rates().status_code == 201
    claim_id = api.submitted_claim_id()
    body = _estimate("CL-30611")
    for line in body["items"]:
        line["item"] = line["item"].title()
    assert _post_estimate(api, claim_id, body).status_code == 201
    assert fraud.codes(api.fraud_signals(claim_id)) == {"inflated_estimate"}


# --- F05, F06: runs on a claim are serialised; an older run never hides a newer one ---


def test_a_run_that_started_earlier_sees_the_estimate_that_landed(api: Api, db: Database) -> None:
    assert api.load_repair_rates().status_code == 201
    claim_id = fraud.file_claim(api, "CL-30418")

    def inflated_estimate_and_check() -> None:
        assert _post_estimate(api, claim_id, _estimate("CL-30611")).status_code == 201
        assert fraud.codes(api.fraud_signals(claim_id)) == {"inflated_estimate"}

    with before_statement(db, first_write, inflated_estimate_and_check):
        first = api.fraud_signals(claim_id)
    assert fraud.codes(first) == {"inflated_estimate"}
    latest = api.call("adj_a", "GET", f"/claims/{claim_id}/fraud-signals").json()
    assert fraud.codes(latest["signals"]) == {"inflated_estimate"}
    with db.session() as session:
        check = session.scalars(select(FraudCheck).order_by(FraudCheck.id.desc())).first()
        assert check is not None and check.estimate_id is not None


# --- F07: the same rate version loaded twice at once is a replay ---


def test_the_same_rates_loaded_at_once_replay(api: Api, db: Database) -> None:
    second: list[int] = []

    def same_load_lands_first() -> None:
        second.append(api.load_repair_rates().status_code)

    with before_statement(db, first_write, same_load_lands_first):
        first = api.load_repair_rates()
    assert second == [201]
    assert first.status_code == 200, first.text
    assert first.json()["created"] is False


# --- F08, F09: citations stay on one claim and one case per signal ---


def test_a_signal_opens_one_case_only(api: Api, db: Database) -> None:
    fraud.file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code == 201
    claim_id = fraud.file_claim(api, "CL-30502")
    [signal] = api.fraud_signals(claim_id)
    first = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])
    again = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])
    assert (first.status_code, again.status_code) == (201, 409)
    assert again.json() == {"detail": "signal_already_cited"}
    with db.session() as session:
        cases = session.scalars(
            select(InvestigationCase).where(InvestigationCase.claim_id == claim_id)
        ).all()
        assert len(cases) == 1


def test_the_database_refuses_a_citation_across_claims(api: Api, db: Database) -> None:
    first = fraud.file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code == 201
    reused = fraud.file_claim(api, "CL-30502")
    [signal] = api.fraud_signals(reused)
    opened = api.open_investigation(first)
    assert opened.status_code == 201
    case_id = opened.json()["case_id"]
    with pytest.raises(IntegrityError), db.session() as session:
        session.add(
            InvestigationCitation(case_id=case_id, claim_id=reused, signal_id=signal["signal_id"])
        )


# --- F10, F11: one spelling per item, amounts as strings ---


def test_two_spellings_of_one_rate_item_are_refused(api: Api) -> None:
    body = {"version": "v3", "rates": {" bumper ": "100.00", "bumper": "200.00"}}
    assert api.call("manager", "PUT", "/reference/repair-rates", json=body).status_code == 422


def test_an_item_listed_twice_is_refused(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    body = _estimate(
        items=[
            {"item": "rear bumper assembly", "amount": "149.99"},
            {"item": "REAR BUMPER ASSEMBLY", "amount": "0.01"},
        ],
        total="150.00",
    )
    assert _post_estimate(api, claim_id, body).status_code == 422


def test_amounts_must_be_decimal_strings(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    body = _estimate(total=180000)
    assert _post_estimate(api, claim_id, body).status_code == 422
    rates = {"version": "v4", "rates": {"bumper": 100}}
    assert api.call("manager", "PUT", "/reference/repair-rates", json=rates).status_code == 422


# --- F12: the role is checked (and a refusal audited) before the key ---


def test_a_refused_role_without_a_key_is_403_and_audited(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    response = api.call("settlement", "POST", f"/claims/{claim_id}/estimates", json=_estimate())
    assert response.status_code == 403
    with db.session() as session:
        denied = session.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "estimate.submit", AuditEvent.outcome == "denied"
            )
        ).all()
        assert len(denied) == 1
