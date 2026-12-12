"""Leakage, sink 3 (logs, audit details, error messages) and API responses.

Each zero-hit assertion is paired with a positive control showing the capture really sees
what the code emits, so "no hits" cannot come from looking at nothing.
"""

import logging

import pytest
from fastapi import FastAPI
from sqlalchemy import MetaData, select

from app import audit
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form

SCANNER = LeakScanner.from_file()


def _form_with_canaries_in_free_text() -> dict[str, object]:
    """Declared values repeated in free text, as callers and emails do."""
    form = cl_30418_form()
    claimant, payee = form["claimant"], form["payee"]
    form["description"] = (
        f"Rear-end collision. {claimant['name']} ({claimant['phone']}, {claimant['email']}) "
        f"says vehicle {form['vehicle_reg']} was hit; pay to account {payee['account_number']}."
    )
    form["location"] = f"Outside {claimant['address']}"
    return form


def _full_flow(api: Api) -> str:
    """Every step must succeed as intended, so the scans below cover a real run."""
    claim_id = api.submitted_claim_id(_form_with_canaries_in_free_text())
    proposed = api.propose(claim_id, "420000.00")
    assert proposed.status_code == 201, proposed.text
    payment_id = proposed.json()["payment_id"]

    assert api.approve(payment_id, "senior").status_code == 200
    view = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert view.status_code == 200
    assert "tok_" in view.json()["description"], "declared values are replaced, not dropped"
    changed = api.change_payee(claim_id)
    assert changed.status_code == 201
    assert changed.json()["approvals_voided"] == 1
    assert api.approve(payment_id, "senior_b").status_code == 200
    assert api.open_investigation(claim_id).status_code == 201
    held = api.execute(payment_id)
    assert (held.status_code, held.json()["reason"]) == (409, "open_investigation")
    assert api.payment(payment_id)["status"] == "held"
    return claim_id


def _audit_texts(db: Database) -> list[tuple[str, str]]:
    return [("audit", repr(vars(event))) for event in audit.events(db)]


@pytest.mark.req("LEAK-LOGS")
def test_full_flow_puts_no_sensitive_value_in_logs_audit_or_responses(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    _full_flow(api)

    hits = SCANNER.scan_many(log_capture.texts() + _audit_texts(db) + api.responses)

    assert hits == [], "\n".join(map(str, hits))
    # Positive control: the app really logs through the captured handler.
    events = log_capture.event_names()
    for expected in ("claim.received", "payment.requested", "payment.held"):
        assert expected in events, f"expected log event {expected!r}; logs seen: {events}"


def test_log_capture_sees_a_planted_value(log_capture: LogCapture) -> None:
    logging.getLogger("app.anything").warning("planted %s", canary("vehicle.plate"))
    hits = SCANNER.scan_many(log_capture.texts())
    assert {hit.data_class for hit in hits} == {"vehicle.plate"}


def test_database_holds_no_clear_value_outside_the_encrypted_vault(api: Api, db: Database) -> None:
    _full_flow(api)
    metadata = MetaData()
    metadata.reflect(db.engine)
    texts = []
    with db.engine.connect() as connection:
        for table in metadata.sorted_tables:
            for row in connection.execute(select(table)):
                texts.append((f"db:{table.name}", repr(tuple(row))))

    assert texts, "the flow should have written rows"
    hits = SCANNER.scan_many(texts)
    assert hits == [], "\n".join(map(str, hits))


def _sensitive_fields_invalid() -> dict[str, object]:
    """Field errors on values that contain canaries (an echo of the input would leak them)."""
    form = cl_30418_form(incident_date="not-a-date")
    form["claimant"] = {**form["claimant"], "phone": canary("personal.phone") + " ext 12345678"}
    form["payee"] = {**form["payee"], "ifsc": canary("financial.ifsc") + "X"}
    form["vehicle_reg"] = canary("vehicle.plate") + " (temporary registration)"
    return form


def _dates_out_of_order() -> dict[str, object]:
    """A whole-model error: Pydantic's input for it is the entire form, canaries included."""
    return cl_30418_form(incident_date="2026-12-05", reported_date="2026-12-01")


@pytest.mark.req("LEAK-ERRORS")
@pytest.mark.parametrize(
    ("make_form", "named_field"),
    [(_sensitive_fields_invalid, "incident_date"), (_dates_out_of_order, "body")],
)
def test_validation_errors_do_not_echo_input(
    api: Api, log_capture: LogCapture, make_form: object, named_field: str
) -> None:
    assert callable(make_form)
    response = api.submit_claim(make_form())

    assert response.status_code == 422
    assert named_field in response.text, "the error should still name where the problem is"
    hits = SCANNER.scan_many([("response", response.text), *log_capture.texts()])
    assert hits == [], "\n".join(map(str, hits))


@pytest.mark.req("LEAK-ERRORS")
def test_idempotency_conflict_does_not_echo_input(api: Api, log_capture: LogCapture) -> None:
    assert api.submit_claim(key="dup").status_code == 201
    other = cl_30418_form(claim_id="CL-40001", incident_date="2026-10-01", estimate_amount="9.00")
    conflict = api.submit_claim(other, key="dup")

    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "idempotency_key_reused_with_different_request"}
    hits = SCANNER.scan_many([("response", conflict.text), *log_capture.texts()])
    assert hits == [], "\n".join(map(str, hits))


@pytest.mark.req("LEAK-ERRORS")
def test_unexpected_error_returns_a_generic_message_and_logs_no_value(
    app: FastAPI, api: Api, log_capture: LogCapture
) -> None:
    secret = canary("financial.account")

    def explode() -> None:
        raise RuntimeError(f"insert failed: duplicate key (account)=({secret})")

    app.add_api_route("/_test/explode", explode, methods=["GET"])

    response = api.call("adj_a", "GET", "/_test/explode")

    assert response.status_code == 500
    hits = SCANNER.scan_many([("response", response.text), *log_capture.texts()])
    assert hits == [], "\n".join(map(str, hits))
    assert "unhandled_error" in log_capture.event_names(), "the failure must still be logged"
