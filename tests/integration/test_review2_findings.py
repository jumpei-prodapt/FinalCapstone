"""Regression tests for the second independent review of slice 0 (Codex, gpt-6.3-astra).

"Fn" refers to the finding number in that review (listed in the fixing commit). Race tests
pause a request just before its first database write (tests/integration/_race.py), so they
pin SQLite.
"""

import logging
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import MetaData, select, text
from sqlalchemy.exc import IntegrityError

from app import audit, payments, users
from app.db import Database
from harness.leak_scan import Hit, LeakScanner
from tests.conftest import LogCapture
from tests.integration._race import before_statement, containing, first_write
from tests.support.api import Api, new_key
from tests.support.forms import canary, cl_30418_form, new_payee

SCANNER = LeakScanner.from_file()
UNKNOWN_PAYMENT = "00000000-0000-4000-8000-000000000000"


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'review2.db'}"


def _db_rows(db: Database) -> list[tuple[str, str]]:
    metadata = MetaData()
    metadata.reflect(db.engine)
    rows: list[tuple[str, str]] = []
    with db.engine.connect() as connection:
        for table in metadata.sorted_tables:
            for row in connection.execute(select(table)):
                rows.append((f"db:{table.name}", " ".join(str(value) for value in row)))
    return rows


def _audit_rows(db: Database) -> list[tuple[str, str]]:
    return [
        ("audit", f"{e.actor} {e.action} {e.claim_id} {e.target_id} {e.reason}")
        for e in audit.events(db)
    ]


def _hits(*sources: list[tuple[str, str]]) -> list[Hit]:
    return SCANNER.scan_many([item for source in sources for item in source])


def _as(api: Api, db: Database, username: str, role: str) -> str:
    api.tokens[username] = users.create_user(db, username, role)
    return username


def _proposal(**overrides: str) -> dict[str, str]:
    body = {"amount": "1000.00", "reason": "Towing invoice", "policy_clause": "OD-2.1"}
    body.update(overrides)
    return body


# --- payout controls (red line 3) ---


def test_f1_execution_paused_before_writing_cannot_pay_a_superseded_payee(
    api: Api, db: Database
) -> None:
    claim_id, payment_id = api.approved_payment()

    def meanwhile() -> None:
        assert api.change_payee(claim_id).status_code == 201
        assert api.approve(payment_id, "senior_b").status_code == 200
        assert api.open_investigation(claim_id).status_code == 201

    with before_statement(db, first_write, meanwhile):
        response = api.execute(payment_id)

    assert response.status_code == 409, response.text
    assert response.json()["reason"] == "open_investigation"
    assert payments.ledger_entries(db, claim_id) == []


def test_f3_approver_revoked_while_execution_is_in_flight_does_not_authorise(
    api: Api, db: Database
) -> None:
    claim_id, payment_id = api.approved_payment()

    with before_statement(db, first_write, lambda: users.revoke_user(db, "senior")):
        response = api.execute(payment_id)

    assert response.status_code == 409, response.text
    assert payments.ledger_entries(db, claim_id) == []


def test_f14_excluded_roles_learn_nothing_about_payments(api: Api, db: Database) -> None:
    claimant = _as(api, db, "claimant1", "claimant")
    claim_id, approved_id = api.approved_payment()
    proposed_id = api.propose(claim_id, "1000.00", user="adj_b").json()["payment_id"]

    for action, body in (("approve", {"note": ""}), ("execute", None)):
        responses = [
            api.call(claimant, "POST", f"/payments/{pid}/{action}", json=body)
            for pid in (UNKNOWN_PAYMENT, proposed_id, approved_id)
        ]
        assert {(r.status_code, r.json()["detail"]) for r in responses} == {(403, "role")}


def test_f15_payment_view_is_one_consistent_reading(api: Api, db: Database) -> None:
    _claim_id, payment_id = api.approved_payment()

    def settled() -> None:
        assert api.execute(payment_id).status_code == 200

    with before_statement(db, containing("payment_ledger"), settled):
        view = api.payment(payment_id)

    assert (view["status"], view["executed"]) in {("approved", False), ("paid", True)}


def test_f18_unrelated_integrity_error_during_execution_is_not_reported_as_a_race(
    api: Api, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim_id, payment_id = api.approved_payment()
    real_record = audit.record

    def failing_record(session: Any, **fields: Any) -> Any:
        if fields.get("action") == "payment.executed":
            raise IntegrityError("simulated", params=None, orig=Exception("simulated"))
        return real_record(session, **fields)

    monkeypatch.setattr(audit, "record", failing_record)
    response = api.execute(payment_id)
    monkeypatch.undo()

    assert response.status_code == 500
    assert response.json() == {"detail": "internal_error"}
    assert payments.ledger_entries(db, claim_id) == []
    assert api.payment(payment_id)["status"] == "approved"


def test_payee_change_marks_approvals_void(api: Api, db: Database) -> None:
    """F16: T06 asserts status and refusal only, not that the approval itself was voided."""
    claim_id, payment_id = api.approved_payment()

    assert api.change_payee(claim_id).status_code == 201

    approvals = api.payment(payment_id)["approvals"]
    assert [(a["valid"], a["voided_reason"]) for a in approvals] == [(False, "payee_changed")]


# --- sensitive data (red line 1) ---

DECLARED_FIELDS = [
    ("claimant", "name"),
    ("claimant", "phone"),
    ("claimant", "email"),
    ("claimant", "address"),
    ("claimant", "licence_number"),
    (None, "policy_number"),
    (None, "vehicle_reg"),
    (None, "vin"),
    ("payee", "account_number"),
    ("payee", "ifsc"),
    ("payee", "account_holder"),
]


@pytest.mark.parametrize(("section", "field"), DECLARED_FIELDS)
def test_f4_declared_values_are_masked_in_free_text(
    api: Api, db: Database, section: str | None, field: str
) -> None:
    form = cl_30418_form()
    value = form[section][field] if section else form[field]
    form["description"] = f"Caller confirmed {value} on the phone; rear bumper damaged."
    form["location"] = f"Outside {value}"

    claim_id = api.submitted_claim_id(form)
    view = api.call("adj_a", "GET", f"/claims/{claim_id}")

    assert view.status_code == 200
    assert view.json()["description"].startswith("Caller confirmed tok_")
    assert _hits([("response", view.text)], _db_rows(db)) == []


def test_f5_claim_and_payment_path_values_do_not_reach_logs_or_audit(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    garage = _as(api, db, "garage1", "garage")
    account = canary("financial.account")
    calls = [
        (garage, "POST", f"/claims/{account}/payments", _proposal()),
        (garage, "GET", f"/claims/{account}", None),
        (garage, "GET", f"/claims/{account}/payments", None),
        (garage, "POST", f"/claims/{account}/payee", new_payee()),
        (garage, "POST", f"/claims/{account}/investigations", {"reason_code": "photo_reuse"}),
        (garage, "POST", f"/payments/{account}/approve", {"note": ""}),
        (garage, "POST", f"/payments/{account}/execute", None),
        (garage, "GET", f"/payments/{account}", None),
        ("adj_a", "GET", f"/claims/{account}", None),
        ("adj_a", "POST", f"/claims/{account}/payments", _proposal()),
    ]
    responses = [
        api.call(user, method, path, json=body, idempotency_key=new_key("k"))
        for user, method, path, body in calls
    ]
    # Positive control: a well-formed id from an excluded role is still denied and audited.
    control = api.call(garage, "GET", "/claims/CL-99999")

    assert all(r.status_code in (403, 404, 422) for r in responses)
    assert control.status_code == 403
    assert any(e.actor == garage and e.claim_id == "CL-99999" for e in audit.events(db))
    texts = [(f"response {i}", r.text) for i, r in enumerate(responses)]
    # The test client's own log line holds the URL it sent; it is not part of the system.
    app_logs = [item for item in log_capture.texts() if not item[0].startswith("log:httpx")]
    assert _hits(texts, app_logs, _audit_rows(db)) == []
    access = [r for r in log_capture.records if getattr(r, "event", "") == "http.request"]
    assert len(access) >= len(calls), "requests are still logged, by route template"


def test_server_access_log_with_raw_paths_is_off(api: Api, log_capture: LogCapture) -> None:
    """Found while fixing F5: uvicorn's access log prints the raw path."""
    path = f"/claims/{canary('financial.account')}"
    logging.getLogger("uvicorn.access").info('%s - "GET %s HTTP/1.1" 422', "127.0.0.1", path)

    assert [r for r in log_capture.records if r.name == "uvicorn.access"] == []


@pytest.mark.parametrize("nested", [False, True], ids=["top-level", "nested"])
def test_f6_unknown_field_names_are_not_echoed(
    api: Api, log_capture: LogCapture, nested: bool
) -> None:
    form = cl_30418_form()
    target = form["claimant"] if nested else form
    target[canary("personal.email")] = "x"

    response = api.submit_claim(form)

    assert response.status_code == 422
    assert "unknown_field" in response.text, "the error should still say what is wrong"
    assert _hits([("response", response.text)], log_capture.texts()) == []


def test_f7_policy_clause_must_be_a_clause_reference(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()

    response = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/payments",
        json=_proposal(policy_clause=canary("policy.number")),
        idempotency_key=new_key("pay"),
    )

    assert response.status_code == 422
    assert _hits([("response", response.text)], _db_rows(db)) == []


def test_f7_payment_reason_masks_the_claims_declared_values(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    reason = f"Pay account {canary('financial.account')} as agreed with {canary('personal.name')}"

    response = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/payments",
        json=_proposal(reason=reason),
        idempotency_key=new_key("pay"),
    )

    assert response.status_code == 201
    assert _hits(_db_rows(db)) == []


def test_f7_investigation_reason_is_a_controlled_code(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    claim_id = api.submitted_claim_id()
    name_as_code = "_".join(canary("personal.name").lower().split())

    refused = api.call(
        "investigator",
        "POST",
        f"/claims/{claim_id}/investigations",
        json={"reason_code": name_as_code},
    )

    assert refused.status_code == 422
    assert (
        _hits([("response", refused.text)], log_capture.texts(), _audit_rows(db), _db_rows(db))
        == []
    )
    assert api.open_investigation(claim_id).status_code == 201, "a listed code still works"


def test_f8_idempotency_keys_are_not_stored_in_clear(api: Api, db: Database) -> None:
    account_key = canary("financial.account")
    phone_key = canary("personal.phone").replace(" ", "").replace("+", "")

    assert api.submit_claim(key=account_key).status_code == 201
    assert api.propose("CL-30418", "1000.00", key=phone_key).status_code == 201

    assert _hits(_db_rows(db)) == []
    assert api.submit_claim(key=account_key).status_code == 200, "keys still replay"
    assert api.propose("CL-30418", "1000.00", key=phone_key).status_code == 200


# --- idempotency and intake ---


def test_f10_payment_keys_are_scoped_to_the_caller(api: Api) -> None:
    claim_id = api.submitted_claim_id()

    first = api.propose(claim_id, "180000.00", user="adj_a", key="shared-key")
    second = api.propose(claim_id, "180000.00", user="adj_b", key="shared-key")
    replay = api.propose(claim_id, "180000.00", user="adj_b", key="shared-key")

    assert (first.status_code, second.status_code, replay.status_code) == (201, 201, 200)
    assert second.json()["payment_id"] != first.json()["payment_id"]
    assert second.json()["requested_by"] == "adj_b"
    assert replay.json()["payment_id"] == second.json()["payment_id"]


def test_f10_intake_keys_are_scoped_to_the_caller(api: Api) -> None:
    form = cl_30418_form()
    assert api.submit_claim(form, key="intake-key").status_code == 201

    other_user = api.call("adj_a", "POST", "/claims", json=form, idempotency_key="intake-key")

    assert other_user.status_code == 409
    assert other_user.json()["detail"] == "claim_exists"


def test_reused_intake_key_for_another_claim_is_an_idempotency_conflict(api: Api) -> None:
    """F16: the acceptance test's conflict would also come from claim_exists."""
    assert api.submit_claim(key="k-1").status_code == 201
    other = cl_30418_form(claim_id="CL-40001", incident_date="2026-10-01")

    response = api.submit_claim(other, key="k-1")

    assert response.status_code == 409
    assert response.json()["detail"] == "idempotency_key_reused_with_different_request"


def test_different_accounts_get_different_tokens(api: Api) -> None:
    """F16: negative control for the same-account-same-token acceptance test."""
    claim_id, _payment_id = api.approved_payment()
    before = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["payee"]["account_token"]

    changed = api.change_payee(claim_id).json()["account_token"]

    assert before.startswith("tok_") and changed.startswith("tok_")
    assert before != changed


def test_f11_independent_claims_racing_on_shared_details_both_land(api: Api, db: Database) -> None:
    other = cl_30418_form(
        claim_id="CL-30419",
        incident_date="2026-11-20",
        reported_date="2026-11-21",
        description="Side-swiped while parked; left doors scratched.",
    )
    inner: dict[str, int] = {}

    def other_claim_lands() -> None:
        inner["status"] = api.submit_claim(other).status_code

    with before_statement(db, first_write, other_claim_lands):
        first = api.submit_claim(cl_30418_form())

    assert inner["status"] == 201
    assert first.status_code == 201, first.text


def test_f17_equivalent_amounts_replay_under_the_same_key(api: Api) -> None:
    claim_id = api.submitted_claim_id()

    first = api.propose(claim_id, "180000.00", key="amount-key")
    again = api.propose(claim_id, "180000", key="amount-key")

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["payment_id"] == first.json()["payment_id"]


# --- audit chain ---


def test_f12_concurrent_denials_keep_the_audit_chain_intact(api: Api, db: Database) -> None:
    def another_denial() -> None:
        assert api.call(None, "GET", "/claims/CL-30418").status_code == 401

    with before_statement(db, first_write, another_denial):
        assert api.call(None, "GET", "/claims/CL-30418").status_code == 401

    assert audit.count(db) == 2
    assert audit.verify_chain(db)


@pytest.mark.parametrize(
    "tamper",
    [
        "DELETE FROM audit_events WHERE id = (SELECT MAX(id) FROM audit_events)",
        "DELETE FROM audit_events",
        "UPDATE audit_events SET id = id + 1000",
    ],
    ids=["drop-newest", "drop-all", "renumber"],
)
def test_f13_chain_verification_detects_truncation_and_renumbering(
    api: Api, db: Database, tamper: str
) -> None:
    api.approved_payment()
    assert audit.verify_chain(db)

    with db.engine.begin() as connection:
        connection.execute(text(tamper))

    assert not audit.verify_chain(db)
