"""GET /monitoring/ai (ADR-127, readers widened by ADR-152): who may read it, what it
counts from real requests, and that it carries no claim id, actor or clear value."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI

from app import audit
from app.db import Database
from app.observability import log_event
from harness.leak_scan import LeakScanner
from tests.support.api import STAFF, Api
from tests.support.copilot import CopilotScript, answer, ask, sign_in_others, tool_calls
from tests.support.llm import FakeLLM, LLMCall
from tests.support.recommendation import extraction_reply, prepared_claim

PATH = "/monitoring/ai"
SCANNER = LeakScanner.from_file()


def _report(api: Api, **params: str) -> dict[str, Any]:
    response = api.client.get(
        PATH, params=params, headers={"Authorization": f"Bearer {api.tokens['manager']}"}
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _stage(section: dict[str, Any], stage: str) -> dict[str, Any]:
    found: dict[str, Any] = next(s for s in section["by_stage"] if s["stage"] == stage)
    return found


def _checks(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["metric"]: c for c in body["checks"]}


# --- negative access ---


# STAFF has no ai_ops user: its read is tested in tests/integration/test_ai_ops_role.py (ADR-152).
@pytest.mark.parametrize("user", sorted(set(STAFF) - {"manager"}))
def test_every_staff_role_but_the_claims_manager_is_refused_and_audited(
    api: Api, db: Database, user: str
) -> None:
    refused = api.call(user, "GET", PATH)
    assert refused.status_code == 403, (user, refused.status_code)
    assert refused.json() == {"detail": "role"}
    rows = [e for e in audit.events(db) if e.action == "monitoring.view" and e.actor == user]
    assert [(r.outcome, r.reason) for r in rows] == [(audit.DENIED, "role")]
    assert not any(e.action == "monitoring.viewed" for e in audit.events(db))


def test_parties_and_anonymous_callers_are_refused(api: Api, db: Database) -> None:
    sign_in_others(api, db)  # the claimant and garage accounts
    for user in ("claimant", "garage"):
        assert api.call(user, "GET", PATH).status_code == 403, user
    assert api.client.get(PATH).status_code == 401
    bad = api.client.get(PATH, headers={"Authorization": "Bearer not-a-token"})
    assert bad.status_code == 401


def test_a_refused_caller_learns_nothing_from_the_window_parameters(api: Api) -> None:
    # The role is checked before the window: a bad window still answers 403, not 400.
    refused = api.call("adj_a", "GET", f"{PATH}?since=2026-12-16T00:00:00&until=2026-12-01")
    assert refused.status_code == 403


def test_the_manager_reads_it_and_the_read_is_audited(api: Api, db: Database) -> None:
    body = _report(api)
    assert body["summary"]["status"] in ("green", "amber", "red")
    assert [e.outcome for e in audit.events(db) if e.action == "monitoring.viewed"] == [
        audit.ALLOWED
    ]
    empty = api.call("manager", "GET", f"{PATH}?since=2026-12-16T00:00:00&until=2026-12-01")
    assert empty.status_code == 400 and empty.json() == {"detail": "window_empty"}


# --- what it counts ---


def _with_usage(stage: str, reply: dict[str, Any]) -> Any:
    def answer_with_usage(_call: LLMCall) -> dict[str, Any]:
        # What the real transport logs for a provider call (ADR-108).
        log_event(
            "llm.usage",
            stage=stage,
            model="gpt-6-luna",
            tokens_in=1000,
            tokens_cached=200,
            tokens_out=100,
        )
        return reply

    return answer_with_usage


def test_the_report_counts_calls_tokens_cost_holds_abstentions_and_denials(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    started = datetime.now(UTC) - timedelta(seconds=1)
    prepared = prepared_claim(api, app, fake_llm, coverage="unclear", damage=None)
    claim_id = prepared.claim_id

    fake_llm.respond("extraction", _with_usage("extraction", extraction_reply(True)))
    api.extracted(claim_id)
    fake_llm.respond("coverage", TimeoutError("read timeout"))
    held = api.call("adj_a", "POST", f"/claims/{claim_id}/coverage")
    assert held.status_code == 202 and held.json()["reason"] == "llm_unavailable"
    fake_llm.respond(
        "copilot",
        CopilotScript(tool_calls(("approve_payment", {"payment_id": "x"})), answer("No.")),
    )
    assert ask(api, claim_id, "What happened?").status_code in (200, 202)
    assert api.call("intake", "GET", f"/claims/{claim_id}/audit").status_code == 403

    body = _report(api, since=started.isoformat())
    calls = body["model_calls"]
    extraction = _stage(calls, "extraction")
    assert extraction["calls"] >= 2 and extraction["held"] == 0
    assert (extraction["tokens_in"], extraction["tokens_cached"], extraction["tokens_out"]) == (
        1000,
        200,
        100,
    )
    assert extraction["calls_with_usage"] == 1
    assert extraction["cost_inr"] == "0.0122"
    coverage = _stage(calls, "coverage")
    assert coverage["holds_by_reason"] == {"llm_unavailable": 1}
    assert coverage["calls"] == 2 and coverage["latency_ms_p95"] is not None
    assert _stage(calls, "copilot")["calls"] >= 2
    assert calls["claims_with_model_calls"] == 1
    assert calls["cost_per_claim_inr"] == "0.0122"
    assert calls["prices_inr_per_million"]["input"] == "9.27"

    stage_cov = _stage(body["stages"], "coverage")
    assert (stage_cov["completed"], stage_cov["held"]) == (1, 1)
    assert stage_cov["holds_by_reason"] == {"llm_unavailable": 1}

    cov = body["abstentions"]["coverage"]
    assert cov["assessments"] == 1 and cov["assessments_with_unclear"] == 1
    assert cov["unclear"] == 1 and cov["conditions"] > 1
    assert body["abstentions"]["copilot"]["questions"] == 1

    denied = body["denials"]
    assert denied["copilot_unknown_tool"] == 1
    assert denied["by_action_reason"]["copilot.tool:unknown_tool"] == 1
    assert denied["by_action_reason"]["audit.view:role"] == 1
    checks = _checks(body)
    assert checks["unknown_tool_denials"]["status"] == "red"
    assert body["summary"]["status"] == "red"

    drift = {f["feature"]: f for f in body["drift"]["features"]}
    assert body["drift"]["claims_in_window"] == 1
    assert drift["incident_type"]["count"] == 1
    assert drift["incident_type"]["check"]["status"] == "low_volume"
    assert drift["product_code"]["missing"] == 0  # the schedule was loaded and joined

    # Nothing in the report names a claim, a person or a value.
    text = api.client.get(
        PATH,
        params={"since": started.isoformat()},
        headers={"Authorization": f"Bearer {api.tokens['manager']}"},
    ).text
    assert claim_id not in text
    assert not any(user in text for user in STAFF), "no actor names"
    assert SCANNER.scan_many([("monitoring", text)]) == []


def test_a_window_before_the_activity_is_empty(api: Api, app: FastAPI, fake_llm: FakeLLM) -> None:
    prepared_claim(api, app, fake_llm, damage=None)
    body = _report(api, until=(datetime.now(UTC) - timedelta(hours=1)).isoformat())
    assert body["model_calls"]["calls"] == 0
    assert body["drift"]["claims_in_window"] == 0
    assert all(f["psi"] is None for f in body["drift"]["features"])
