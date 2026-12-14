"""How the payee versions are read (app/claims.payee_state, ADR-070), beyond the
acceptance tests: rows that no workflow step wrote never pay, one open change per claim is
held by the database too, and closed versions keep their numbers.

A row that is already there when execution starts is refused as an approval that no longer
stands (409 approval_required, the payment back to proposed), as before ADR-070; a row
that lands between the approval check and the paying update is `state_changed` first
(tests/integration/test_payout_bound_terms.py).
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import payments
from app.db import Database
from tests.support import payee as change
from tests.support.api import Api
from tests.support.forms import new_payee

_COPY_V1 = (
    "INSERT INTO payees (claim_id, version, account_token, ifsc_token, holder_token,"
    " verification, created_by, created_at, status{extra_cols})"
    " SELECT claim_id, {version}, account_token, ifsc_token, holder_token,"
    " :verification, 'adj_a', created_at, :status{extra_vals} FROM payees"
    " WHERE claim_id = :claim AND version = 1"
)


def _insert(db: Database, claim_id: str, version: int, status: str, **steps: str) -> None:
    """A payee row written straight to the database: no workflow step, no claim lock."""
    sql = _COPY_V1.format(
        version=version,
        extra_cols="".join(f", {name}" for name in steps),
        extra_vals="".join(f", :{name}" for name in steps),
    )
    with db.engine.begin() as connection:
        connection.execute(
            text(sql),
            {"claim": claim_id, "status": status, "verification": "verified", **steps},
        )


@pytest.mark.parametrize(
    ("status", "steps"),
    [
        ("approved", {}),  # approved, but nobody approved or verified it
        ("approved", {"approved_by": "senior"}),  # approved without a verification
        ("in_force", {}),  # a status the workflow never writes
    ],
    ids=["no-actors", "no-verifier", "unknown-status"],
)
def test_a_row_no_step_wrote_is_never_in_force_and_pays_nobody(
    api: Api, db: Database, status: str, steps: dict[str, str]
) -> None:
    claim_id, payment_id = api.approved_payment()
    _insert(db, claim_id, 2, status, **steps)

    response = api.execute(payment_id)

    assert (response.status_code, response.json()["reason"]) == (409, "approval_required")
    assert payments.ledger_entries(db, claim_id) == []
    assert api.payment(payment_id)["status"] == "proposed"
    assert change.payee_in_force(api, claim_id)["version"] == 1


def test_the_database_holds_one_open_change_per_claim(api: Api, db: Database) -> None:
    """The claim lock serialises the steps; the partial unique index refuses a second open
    version even from a writer that skipped it."""
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)

    with pytest.raises(IntegrityError):
        _insert(db, claim_id, 3, "pending_verification")

    _insert(db, claim_id, 3, "declined", closed_by="senior")  # a closed one is allowed


def test_a_declined_change_keeps_its_number_and_the_next_request_follows_it(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    assert change.decline(api, claim_id, 2, "senior").status_code == 200

    again = change.requested(api, claim_id, user="adj_b")

    assert again["payee_version"] == 3
    assert [(e["payee_version"], e["status"]) for e in change.history(api, claim_id)] == [
        (1, "from_intake"),
        (2, "declined"),
        (3, "pending_verification"),
    ]
    assert change.payee_in_force(api, claim_id)["version"] == 1


def test_an_approved_change_pays_only_after_a_new_approval(api: Api, db: Database) -> None:
    """The approval voided by the request is not revived by approving the change."""
    claim_id, payment_id = api.approved_payment()
    change.requested(api, claim_id)
    assert change.verify(api, claim_id, 2, "adj_b").status_code == 200
    assert change.approve(api, claim_id, 2, "manager").status_code == 200

    refused = api.execute(payment_id)

    assert (refused.status_code, refused.json()["reason"]) == (409, "approval_required")
    assert payments.ledger_entries(db, claim_id) == []


def test_an_account_number_too_short_to_verify_is_refused_and_changes_nothing(
    api: Api, db: Database
) -> None:
    """Spaces fill the pattern's length; fewer than nine digits is no account (review F01)."""
    claim_id, payment_id = api.approved_payment()
    short = {**new_payee(), "account_number": "1 2 3 4 5 6 7 8"}

    response = change.request(api, claim_id, short)

    assert response.status_code == 422
    assert [e["payee_version"] for e in change.history(api, claim_id)] == [1]
    assert api.payment(payment_id)["status"] == "approved"


@pytest.mark.parametrize("digits", [" {d}", "{d} ", "{d}\n", "\u3000{d}"])
def test_the_last_four_digits_are_taken_exactly_as_sent(api: Api, digits: str) -> None:
    """Exactly four ASCII digits: nothing is stripped first (review F06)."""
    claim_id = api.submitted_claim_id()
    change.requested(api, claim_id)
    sent = digits.format(d=change.last4(new_payee()))

    response = change.verify(api, claim_id, 2, "adj_b", account_last4=sent)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "account_last4"]
    assert change.version_status(api, claim_id, 2) == "pending_verification"
