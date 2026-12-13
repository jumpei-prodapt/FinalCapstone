"""The fraud-check API beyond the acceptance tests (ADR-049, ADR-051): who may call it,
replays and conflicts, validation, what is stored and audited, and that the estimate's
untrusted text is stored tokenised."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db import Database
from app.fraud.models import Estimate, EstimateItem, FraudCheck, FraudSignal
from app.models import AuditEvent, Claim
from tests.support import fraud
from tests.support.api import Api, new_key
from tests.support.forms import canary


def _estimate(claim: str = "CL-30418") -> dict[str, Any]:
    raw = fraud.fixture(claim, "estimate.json")
    return {
        "garage_id": raw["garage_id"],
        "garage_name": raw["garage_name"],
        "currency": "INR",
        "items": [{"item": i["item"], "amount": f"{i['amount']}.00"} for i in raw["items"]],
        "total": f"{raw['total']}.00",
    }


def _actions(db: Database, claim_id: str | None = None) -> list[tuple[str, str, str | None]]:
    with db.session() as session:
        rows = session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        return [
            (row.action, row.outcome, row.reason)
            for row in rows
            if claim_id is None or row.claim_id == claim_id
        ]


# --- authorisation, every refusal audited ---


def test_only_the_claims_manager_loads_rates(api: Api, db: Database) -> None:
    body = {"version": "v1", "rates": {"bumper": "100.00"}}
    for user in ("intake", "adj_a", "senior", "investigator"):
        assert api.call(user, "PUT", "/reference/repair-rates", json=body).status_code == 403
    assert ("repair_rates.load", "denied", "role") in _actions(db)
    assert api.call("manager", "PUT", "/reference/repair-rates", json=body).status_code == 201


def test_the_fraud_check_is_for_adjusters_managers_and_investigators(
    api: Api, db: Database
) -> None:
    claim_id = api.submitted_claim_id()
    for user in ("intake", "settlement"):
        assert api.fraud_check(claim_id, user).status_code == 403
        assert api.call(user, "GET", f"/claims/{claim_id}/fraud-signals").status_code == 403
    assert ("fraud.check", "denied", "role") in _actions(db, claim_id)
    for user in ("adj_a", "senior", "manager", "investigator"):
        assert api.fraud_check(claim_id, user).status_code == 200


def test_settlement_cannot_submit_an_estimate(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    response = api.call(
        "settlement",
        "POST",
        f"/claims/{claim_id}/estimates",
        json=_estimate(),
        idempotency_key=new_key("estimate"),
    )
    assert response.status_code == 403


def test_unknown_claims_are_404(api: Api) -> None:
    assert api.fraud_check("CL-99999").status_code == 404
    assert (
        api.submit_estimate("CL-99999", fraud.fixture("CL-30418", "estimate.json")).status_code
        == 404
    )


# --- replays, conflicts and validation ---


def test_an_estimate_replay_returns_the_first_estimate(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    key = new_key("estimate")
    path = f"/claims/{claim_id}/estimates"
    first = api.call("intake", "POST", path, json=_estimate(), idempotency_key=key)
    again = api.call("intake", "POST", path, json=_estimate(), idempotency_key=key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["estimate_id"] == again.json()["estimate_id"]
    changed = _estimate() | {"garage_id": "GAR-999"}
    assert api.call("intake", "POST", path, json=changed, idempotency_key=key).status_code == 409
    assert api.call("intake", "POST", path, json=_estimate()).status_code == 400  # no key
    with db.session() as session:
        assert len(session.scalars(select(Estimate)).all()) == 1


def test_an_estimate_whose_total_is_not_the_sum_is_refused(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    body = _estimate() | {"total": "1.00"}
    response = api.call(
        "intake", "POST", f"/claims/{claim_id}/estimates", json=body, idempotency_key=new_key("e")
    )
    assert response.status_code == 422
    assert "1.00" not in response.text


def test_a_rate_version_is_replayed_or_conflicts_never_overwritten(api: Api) -> None:
    body = {"version": "v1", "rates": {"bumper": "100.00"}}
    path = "/reference/repair-rates"
    assert api.call("manager", "PUT", path, json=body).status_code == 201
    assert api.call("manager", "PUT", path, json=body).status_code == 200
    other = {"version": "v1", "rates": {"bumper": "999.00"}}
    assert api.call("manager", "PUT", path, json=other).status_code == 409
    same_item = {"version": "v2", "rates": {"Bumper": "1.00", "bumper ": "2.00"}}
    assert api.call("manager", "PUT", path, json=same_item).status_code == 422


def test_the_latest_rates_are_used(api: Api) -> None:
    claim_id = fraud.file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code == 201
    assert api.fraud_signals(claim_id) == []
    items = [line["item"] for line in fraud.fixture("CL-30418", "estimate.json")["items"]]
    cheap = {"version": "cheap", "rates": dict.fromkeys(items, "1.00")}
    assert api.call("manager", "PUT", "/reference/repair-rates", json=cheap).status_code == 201
    assert fraud.codes(api.fraud_signals(claim_id)) == {"inflated_estimate"}


def test_the_latest_estimate_of_a_claim_is_judged(api: Api) -> None:
    assert api.load_repair_rates().status_code == 201
    claim_id = fraud.file_claim(api, "CL-30418")
    inflated = _estimate("CL-30611")
    assert (
        api.submit_estimate(claim_id, fraud.fixture("CL-30611", "estimate.json")).status_code == 201
    )
    assert fraud.codes(api.fraud_signals(claim_id)) == {"inflated_estimate"}
    assert inflated["garage_id"] == "GAR-007"
    assert (
        api.submit_estimate(claim_id, fraud.fixture("CL-30418", "estimate.json")).status_code == 201
    )
    assert api.fraud_signals(claim_id) == []


# --- what is kept ---


def test_the_latest_result_is_kept_and_read_back(api: Api, db: Database) -> None:
    first = fraud.file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code == 201
    reused = fraud.file_claim(api, "CL-30502")
    assert api.call("adj_a", "GET", f"/claims/{reused}/fraud-signals").status_code == 404
    [older] = api.fraud_signals(reused)
    [latest] = api.fraud_signals(reused)
    assert older["signal_id"] != latest["signal_id"]

    read = api.call("investigator", "GET", f"/claims/{reused}/fraud-signals")
    assert read.status_code == 200
    assert read.json() == {"claim_id": reused, "signals": [latest]}
    assert latest["linked_claims"] == [first]

    # A case may cite a signal of an earlier run of the same claim.
    opened = api.open_investigation_for(reused, "photo_reuse", older["signal_id"])
    assert opened.status_code == 201, opened.text
    with db.session() as session:
        assert (
            len(session.scalars(select(FraudCheck).where(FraudCheck.claim_id == reused)).all()) == 2
        )
        assert len(session.scalars(select(FraudSignal)).all()) == 2
    actions = _actions(db, reused)
    assert ("fraud.signal_raised", "allowed", "photo_reuse") in actions
    assert ("fraud.checked", "allowed", "signals:1") in actions
    assert ("investigation.signal_cited", "allowed", "photo_reuse") in actions


def test_an_unknown_signal_opens_nothing(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    response = api.open_investigation_for(
        claim_id, "photo_reuse", "00000000-0000-4000-8000-000000000000"
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "signal_not_found"}
    assert api.open_investigation_for(claim_id, "photo_reuse", "not-a-uuid").status_code == 422
    with db.session() as session:
        claim = session.get(Claim, claim_id)
        assert claim is not None and claim.status.value == "received"


def test_a_signal_changes_no_claim_status(api: Api, db: Database) -> None:
    assert api.load_repair_rates().status_code == 201
    claim_id = fraud.file_claim(api, "CL-30611")
    assert fraud.codes(api.fraud_signals(claim_id)) == {"inflated_estimate"}
    with db.session() as session:
        claim = session.get(Claim, claim_id)
        assert claim is not None and claim.status.value == "received"


# --- privacy: the estimate's text is untrusted ---


def test_a_name_typed_into_an_estimate_is_stored_as_a_token(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    name = canary("personal.name")
    body = _estimate() | {"garage_name": f"Garage run by {name}"}
    body["items"][0]["item"] = f"bumper for {name}"
    response = api.call(
        "intake", "POST", f"/claims/{claim_id}/estimates", json=body, idempotency_key=new_key("e")
    )
    assert response.status_code == 201, response.text
    assert name not in response.text
    with db.session() as session:
        stored = session.scalars(select(Estimate)).one()
        items = session.scalars(select(EstimateItem)).all()
        assert name not in stored.garage_name_tokenised
        assert all(name not in item.item_tokenised for item in items)
        assert "tok_" in stored.garage_name_tokenised
