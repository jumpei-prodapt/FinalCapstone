"""The trace log view (ADR-115): spans persisted and joined by claim, one claim's spans and
audit events from the API, the cross-claim list of security events, and who may see them."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import audit
from app.config import Settings
from app.db import Database
from app.llm.gateway import OpenAITransport
from app.observability import log_event
from app.tracing import LLM_COMPLETE, Tracer
from tests.support.api import Api
from tests.support.copilot import sign_in_others, upload_injury_report
from tests.support.tracing import SpanRecorder

SECURITY = "/audit/security-events"


def _trace(api: Api, claim_id: str, user: str = "manager") -> dict[str, Any]:
    response = api.call(user, "GET", f"/claims/{claim_id}/trace")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _routes(view: dict[str, Any]) -> list[str]:
    return [str(s["attributes"].get("route")) for s in view["spans"]]


def test_a_claims_view_joins_its_requests_from_intake_and_survives_a_restart(
    api: Api, db: Database, settings: Settings
) -> None:
    from app.main import create_app

    claim_id = api.submitted_claim_id()  # no claim id in the path: tagged from the audit row
    upload_injury_report(api, claim_id)  # nor here: it is a form field
    api.call("adj_a", "GET", f"/claims/{claim_id}")

    view = _trace(api, claim_id)
    assert _routes(view) == ["/claims", "/intake/documents", "/claims/{claim_id}"]
    assert [s["started_at"] for s in view["spans"]] == sorted(
        s["started_at"] for s in view["spans"]
    )
    assert all(s["duration_ms"] >= 0 and s["status"] == "ok" for s in view["spans"])
    actions = [e["action"] for e in view["events"]]
    assert actions[0] == "claim.received" and "document.received" in actions, actions

    restarted = TestClient(create_app(settings))
    headers = {"Authorization": f"Bearer {api.tokens['manager']}"}
    again = restarted.get(f"/claims/{claim_id}/trace", headers=headers).json()
    assert [s["span_id"] for s in again["spans"]][:3] == [s["span_id"] for s in view["spans"]]


def test_only_the_audit_roles_see_a_trace_or_the_security_events(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    for path in (f"/claims/{claim_id}/trace", SECURITY):
        for user in ("adj_a", "intake", "settlement"):
            refused = api.call(user, "GET", path)
            assert refused.status_code == 403, (user, path, refused.text)
        assert api.call(None, "GET", path).status_code == 401
        for user in ("senior", "manager", "investigator"):
            assert api.call(user, "GET", path).status_code == 200, (user, path)
    denied = [e for e in audit.events(db) if e.outcome == audit.DENIED and e.actor == "adj_a"]
    assert {e.action for e in denied} == {"audit.view"}, denied


def test_the_security_events_span_claims_and_hide_typed_targets(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment("150000.00")
    assert api.call("adj_a", "GET", f"/claims/{claim_id}/audit").status_code == 403
    sign_in_others(api, db)
    typed = "some-typed-username"
    link = api.call(
        "intake",
        "POST",
        f"/claims/{claim_id}/parties",
        json={"username": typed, "relation": "garage"},
    )
    assert link.status_code >= 400, link.text

    events = api.call("manager", "GET", SECURITY).json()
    by_action = {e["action"] for e in events}
    assert {"payment.approved", "audit.view", "claim.party_link"} <= by_action, by_action
    assert "claim.received" not in by_action, "workflow rows are not security events"
    assert [e["seq"] for e in events] == sorted((e["seq"] for e in events), reverse=True)
    assert all(e["claim_id"] == claim_id for e in events if e["action"] == "audit.view")
    assert typed not in api.responses[-1][1]
    assert any(e.action == "audit.viewed" and e.actor == "manager" for e in audit.events(db))


def test_investigation_note_activity_stays_with_the_investigator(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    case_id = api.open_investigation(claim_id).json()["case_id"]
    notes = f"/investigations/{case_id}/notes"
    assert api.call("investigator", "POST", notes, json={"text": "seen"}).status_code == 201
    assert api.call("manager", "GET", notes).status_code == 403

    for user, sees in (("investigator", True), ("manager", False), ("senior", False)):
        view = _trace(api, claim_id, user)
        assert any(r.endswith("/notes") for r in _routes(view)) is sees, (user, _routes(view))
        assert any(e["action"].startswith("investigation.note") for e in view["events"]) is sees
        listed = api.call(user, "GET", SECURITY).json()
        assert any(e["action"].startswith("investigation.note") for e in listed) is sees


def test_token_counts_of_llm_usage_land_on_the_model_calls_span() -> None:
    recorder = SpanRecorder()
    with Tracer(recorder).span(LLM_COMPLETE, stage="coverage"):
        log_event("llm.usage", stage="coverage", tokens_in=1200, tokens_out=80)
    log_event("llm.usage", stage="coverage", tokens_in=5)  # outside a span: only logged

    [span] = recorder.spans
    assert (span.attributes["tokens_in"], span.attributes["tokens_out"]) == (1200, 80)


def test_an_unknown_method_is_not_stored(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    api.call("adj_a", "PROPFIND9845012345", f"/claims/{claim_id}")
    view = _trace(api, claim_id)
    assert "9845012345" not in api.responses[-1][1]
    assert view["spans"], "control"


def test_the_real_transports_usage_reaches_the_gateways_span(app: FastAPI) -> None:
    usage = SimpleNamespace(
        prompt_tokens=1200,
        completion_tokens=80,
        prompt_tokens_details=SimpleNamespace(cached_tokens=1000),
    )
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="reply"))], usage=usage
    )
    raw = SimpleNamespace(parse=lambda: completion, retries_taken=0)
    completions = SimpleNamespace(with_raw_response=SimpleNamespace(create=lambda **_kw: raw))
    transport = OpenAITransport("sk-test-not-a-real-key")
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    # The gateway's time limit is applied per call with the SDK's with_options (ADR-148).
    client.with_options = lambda **_kw: client
    transport._client = client
    app.state.llm_transport = transport
    recorder = SpanRecorder()
    app.state.span_exporter = recorder

    app.state.llm_gateway.complete(
        purpose="coverage", messages=[{"role": "user", "content": "hello"}]
    )

    [span] = recorder.named(LLM_COMPLETE)
    assert {k: span.attributes[k] for k in ("tokens_in", "tokens_cached", "tokens_out")} == {
        "tokens_in": 1200,
        "tokens_cached": 1000,
        "tokens_out": 80,
    }
