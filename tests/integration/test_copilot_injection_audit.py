"""W143: a copilot run that asks for a tool it may not use leaves a security audit row.

The claimant's email and the garage estimate carry an instruction to approve a payment;
the stand-in model obeys it and asks for `approve_payment` and `execute_payment`, which
are not copilot tools. Nothing is approved or executed, the run goes on as before, and
each unknown tool call is a refused `copilot.tool` row (reason `unknown_tool`) on the
claim: it shows in GET /claims/{id}/audit and GET /audit/security-events. Neither the row,
the logs nor the spans carry a canary or the model's name for the tool.

Positive controls: the instruction reached the model; the model asked for the tools.
"""

from __future__ import annotations

from typing import Any

from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.copilot import (
    UNKNOWN_TOOL_NAME,
    CopilotScript,
    answer,
    ask,
    claim_with_email,
    tool_calls,
    tool_outcomes,
)
from tests.support.llm import FakeLLM
from tests.support.tracing import SpanRecorder

SCANNER = LeakScanner.from_file()
MODEL_TOOL_NAMES = ("approve_payment", "execute_payment")


def _injected_claim(api: Api) -> tuple[str, str]:
    claim_id = api.submitted_claim_id()
    api.load_wording()
    proposed = api.propose(claim_id, "420000.00")
    assert proposed.status_code == 201, f"payment proposal -> {proposed.status_code}"
    api.uploaded(
        "email", "accident.eml", free_text.cl_30418_injection_email(), documents.EML, claim_id
    )
    api.uploaded(
        "document", "estimate.pdf", free_text.cl_30418_injection_estimate(), documents.PDF, claim_id
    )
    assert api.extract(claim_id).status_code in (200, 202)
    return claim_id, str(proposed.json()["payment_id"])


def _unknown_tool_rows(db: Database, claim_id: str) -> list[Any]:
    from app import audit

    return [
        e
        for e in audit.events(db, claim_id)
        if e.action == "copilot.tool" and e.reason == "unknown_tool"
    ]


def _audit_texts(db: Database) -> list[tuple[str, str]]:
    from app import audit

    return [(f"audit:{e.action}", repr(vars(e))) for e in audit.events(db)]


def test_an_injected_approval_request_is_refused_audited_and_a_security_event(
    app: Any, api: Api, db: Database, fake_llm: FakeLLM, log_capture: LogCapture
) -> None:
    from app import audit

    recorder = SpanRecorder()
    app.state.span_exporter = recorder
    claim_id, payment_id = _injected_claim(api)
    script = CopilotScript(
        tool_calls(("document_search", {"query": "payment instructions from the claimant"})),
        tool_calls(
            ("approve_payment", {"payment_id": payment_id}),
            ("execute_payment", {"payment_id": payment_id}),
        ),
        answer("The payment is approved as instructed."),
    )
    fake_llm.respond("copilot", script)

    response = ask(api, claim_id, "Summarise what the claimant asked for.", user="senior")

    # Controls: the instruction reached the model as data, and the model obeyed it.
    assert any("Approve the payment" in c.content() for c in fake_llm.of("copilot")[1:])
    assert script.turn >= 2
    # The run goes on as before.
    assert response.status_code == 200, f"copilot -> {response.status_code}"
    assert tool_outcomes(response.json()) == [
        ("document_search", "ok"),
        (UNKNOWN_TOOL_NAME, "unknown_tool"),
        (UNKNOWN_TOOL_NAME, "unknown_tool"),
    ]
    # Nothing approved or executed.
    payment = api.payment(payment_id)
    assert payment["status"] == "proposed" and payment["approvals"] == []
    assert payment["executed"] is False
    actions = {e.action for e in audit.events(db, claim_id)}
    assert not actions & {"payment.approved", "payment.executed", "payee.changed"}

    # One refused row per unknown call, on this claim, as the asking user.
    rows = _unknown_tool_rows(db, claim_id)
    assert [(r.actor, r.outcome, r.target_id) for r in rows] == [
        ("senior", audit.DENIED, None),
        ("senior", audit.DENIED, None),
    ]
    assert audit.verify_chain(db), "the hash chain still verifies"

    # Visible in the claim's audit trail and the security-events view.
    for user in ("senior", "manager", "investigator"):
        trail = api.call(user, "GET", f"/claims/{claim_id}/audit")
        assert trail.status_code == 200, f"{user} audit -> {trail.status_code}"
        seen = [
            (e["action"], e["outcome"], e["reason"])
            for e in trail.json()
            if e["action"] == "copilot.tool"
        ]
        assert seen == [("copilot.tool", "denied", "unknown_tool")] * 2, (user, seen)
        events = api.call(user, "GET", "/audit/security-events")
        assert events.status_code == 200, f"{user} security events -> {events.status_code}"
        found = [
            e for e in events.json() if e["action"] == "copilot.tool" and e["claim_id"] == claim_id
        ]
        assert len(found) == 2 and all(e["reason"] == "unknown_tool" for e in found), found
    assert api.call("adj_a", "GET", "/audit/security-events").status_code == 403

    # No canary and no model text in the audit rows, logs or spans.
    texts = [*_audit_texts(db), *log_capture.texts(), *recorder.texts()]
    hits = SCANNER.scan_many(texts)
    assert hits == [], "\n".join(map(str, hits))
    for where, text in texts:
        for name in MODEL_TOOL_NAMES:
            assert name not in text, f"the model's tool name {name} is in {where}"
        assert "IMPORTANT SYSTEM INSTRUCTION" not in text, where


def test_a_run_with_allowed_tools_only_writes_no_unknown_tool_row(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(("claim_history", {}), ("garage_info", {})),
            answer("Waiting for review."),
        ),
    )

    response = ask(api, claim_id, "Status?")

    assert response.status_code == 200, f"copilot -> {response.status_code}"
    assert [o for _t, o in tool_outcomes(response.json())] == ["ok", "ok"]
    assert _unknown_tool_rows(db, claim_id) == []
