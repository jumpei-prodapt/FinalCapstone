"""PDF negative test: access through open sessions after a user's role is revoked.

Each refusal must fail, be logged (audit) and leave no side effect. The pair shows the same
user could act before the revocation.
"""

import pytest

from app import audit, payments, users
from app.db import Database
from tests.support.api import Api


@pytest.mark.req("NEG-REVOKED-ROLE")
def test_revoked_user_is_refused_on_the_next_request(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "420000.00").json()["payment_id"]
    assert api.call("senior", "GET", f"/claims/{claim_id}").status_code == 200

    users.revoke_user(db, "senior")

    assert api.call("senior", "GET", f"/claims/{claim_id}").status_code == 401
    assert api.approve(payment_id, "senior").status_code == 401
    assert api.payment(payment_id)["status"] == "proposed"
    assert payments.ledger_entries(db, claim_id) == []
    denied = [e for e in audit.events(db) if e.action == "access.denied" and e.actor == "senior"]
    assert len(denied) == 2


def test_requests_without_a_valid_token_are_refused(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()

    assert api.call(None, "GET", f"/claims/{claim_id}").status_code == 401
    forged = api.client.get(f"/claims/{claim_id}", headers={"Authorization": "Bearer forged"})
    assert forged.status_code == 401
    assert [e for e in audit.events(db) if e.action == "access.denied"]
