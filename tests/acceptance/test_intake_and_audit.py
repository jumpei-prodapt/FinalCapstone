"""Slice 0: JSON intake (idempotent, tokenised) and the append-only audit chain."""

import pytest
from sqlalchemy import text

from app import audit
from app.db import Database
from tests.support.api import Api, new_key
from tests.support.forms import cl_30418_form


@pytest.mark.req("INTAKE-RESEND-ONE-CLAIM")
def test_same_submission_twice_creates_one_claim(api: Api) -> None:
    key = new_key("claim")
    first = api.submit_claim(key=key)
    second = api.submit_claim(key=key)

    assert first.status_code == 201, first.text
    assert first.json() == {"claim_id": "CL-30418", "status": "received", "created": True}
    assert second.status_code == 200, second.text
    assert second.json() == {"claim_id": "CL-30418", "status": "received", "created": False}


@pytest.mark.req("INTAKE-RESEND-ONE-CLAIM")
def test_reusing_a_key_with_a_different_body_is_refused(api: Api) -> None:
    key = new_key("claim")
    assert api.submit_claim(key=key).status_code == 201

    conflict = api.submit_claim(cl_30418_form(estimate_amount="999999.00"), key=key)

    assert conflict.status_code == 409


def test_intake_needs_an_idempotency_key(api: Api) -> None:
    response = api.call("intake", "POST", "/claims", json=cl_30418_form())
    assert response.status_code == 400


def test_claim_view_shows_tokens_and_facts(api: Api) -> None:
    claim_id = api.submitted_claim_id()

    response = api.call("adj_a", "GET", f"/claims/{claim_id}")

    assert response.status_code == 200, response.text
    claim = response.json()
    assert claim["claim_id"] == "CL-30418"
    assert claim["status"] == "received"
    assert claim["estimate_amount"] == "180000.00"
    assert claim["incident_type"] == "collision"
    assert claim["vehicle_reg"].startswith("tok_")
    assert claim["policy_number"].startswith("tok_")
    assert claim["payee"]["account_token"].startswith("tok_")


def test_same_account_gives_the_same_token_across_claims(api: Api) -> None:
    """Consistent tokens let fraud checks match shared bank accounts (PDF, financial data)."""
    first = api.submitted_claim_id(cl_30418_form(claim_id="CL-30418"))
    other_incident = cl_30418_form(
        claim_id="CL-30419",
        incident_date="2026-11-20",
        reported_date="2026-11-21",
        description="Side swipe in a parking lot; left doors scratched.",
    )
    second = api.submitted_claim_id(other_incident)

    token_1 = api.call("adj_a", "GET", f"/claims/{first}").json()["payee"]["account_token"]
    token_2 = api.call("adj_a", "GET", f"/claims/{second}").json()["payee"]["account_token"]

    assert token_1 == token_2


@pytest.mark.req("AUDIT-APPEND-ONLY-CHAIN")
def test_audit_chain_verifies_and_detects_tampering(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()
    api.execute(payment_id)
    assert len(audit.events(db, claim_id=claim_id)) >= 3
    assert audit.verify_chain(db) is True

    with db.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE audit_events SET action = 'payment.approved' "
                "WHERE id = (SELECT MIN(id) FROM audit_events)"
            )
        )

    assert audit.verify_chain(db) is False
