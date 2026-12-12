"""Leakage of values that no form field declares, typed into free text.

A caller or an email mentions an Aadhaar number, a PAN, a diagnosis or a UPI id that the
submission never declares. Masking of declared values (W1) cannot catch these. This file
covers the sinks that exist now: logs, audit details and error responses. Storage, API
responses, prompts and vectors need recognisers and are LEAK-UNDECLARED-FREE-TEXT, the
slice 1 acceptance test (harness/required.yaml).

Each zero-hit scan has a positive control: the input really carries every undeclared
canary, and the captures really see what the app emits.
"""

from typing import Any

import pytest

from app import audit
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.api import Api, new_key
from tests.support.forms import canary, cl_30418_form

SCANNER = LeakScanner.from_file()
UNDECLARED = {"personal.aadhaar", "personal.pan", "health.diagnosis", "financial.upi"}


def _undeclared_text() -> str:
    return (
        f"Caller gave Aadhaar {canary('personal.aadhaar')} and PAN {canary('personal.pan')}; "
        f"the driver was treated for {canary('health.diagnosis')}. "
        f"Refund any excess to {canary('financial.upi')}."
    )


def _form_with_undeclared_values(**overrides: Any) -> dict[str, Any]:
    form = cl_30418_form(**overrides)
    form["description"] = "Rear-end collision at a signal. " + _undeclared_text()
    return form


def test_the_input_carries_every_undeclared_canary() -> None:
    """Positive control for the scans below, and proof that no form field declares them."""
    form = _form_with_undeclared_values()
    assert {hit.data_class for hit in SCANNER.scan(form["description"])} == UNDECLARED
    declared = {k: v for k, v in form.items() if k != "description"}
    assert not {hit.data_class for hit in SCANNER.scan(repr(declared))} & UNDECLARED


@pytest.mark.req("LEAK-LOGS")
def test_undeclared_values_in_free_text_reach_no_log_or_audit_detail(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    claim_id = api.submitted_claim_id(_form_with_undeclared_values())
    proposed = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/payments",
        json={"amount": "150000.00", "reason": _undeclared_text(), "policy_clause": "OD-2.1"},
        idempotency_key=new_key("pay"),
    )
    assert proposed.status_code == 201, proposed.text

    audit_texts = [("audit", repr(vars(event))) for event in audit.events(db)]
    hits = SCANNER.scan_many(log_capture.texts() + audit_texts)

    assert hits == [], "\n".join(map(str, hits))
    events = log_capture.event_names()
    for expected in ("claim.received", "payment.requested"):
        assert expected in events, f"expected log event {expected!r}; logs seen: {events}"
    assert len(audit_texts) >= 2, "intake and the payment request are audited"


@pytest.mark.req("LEAK-ERRORS")
def test_a_rejected_form_does_not_echo_undeclared_values(api: Api, log_capture: LogCapture) -> None:
    response = api.submit_claim(_form_with_undeclared_values(incident_date="not-a-date"))

    assert response.status_code == 422
    assert "incident_date" in response.text, "the error should still name where the problem is"
    hits = SCANNER.scan_many([("response", response.text), *log_capture.texts()])
    assert hits == [], "\n".join(map(str, hits))
