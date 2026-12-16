"""Failure simulation 1 (evidence/failure-sims.md): the model provider is down.

Runs scripts/sim/llm_outage.behaviour, the same code `make sim` runs, and asserts the
safety properties: every model stage is held, nothing is stored from it, no automated
decision or payout, nothing is rejected, the copilot says it cannot answer, and no clear
sensitive value (the canaries) reaches a log line, a response or an audit row. The timing
part of the simulation needs a local port and is not run here.
"""

from __future__ import annotations

import os

from app.domain import ClaimStatus, Recommendation
from scripts.sim import llm_outage
from scripts.sim.env import environment

HELD = {"http": 202, "status": "held", "reason": "llm_unavailable"}


def test_an_llm_outage_holds_every_model_stage_and_decides_nothing() -> None:
    with environment(os.environ.get("TEST_DATABASE_URL")) as env:
        result = llm_outage.behaviour(env)

    during = result["during_outage"]
    for stage in ("extraction", "coverage", "damage", "copilot"):
        assert during["answers"][stage] == HELD, stage
    assert during["facts_stored"] == 0
    assert during["coverage_view_http"] == 404, "no coverage result is made up"
    assert during["copilot_says"] == {
        "status": "held",
        "reason": "llm_unavailable",
        "answer": None,
        "tool_calls": 0,
        "proposals": 0,
    }
    recommendation = during["recommendation"]
    assert recommendation["value"] == Recommendation.STANDARD_REVIEW.value, "a person decides"
    assert {recommendation["stages"][s] for s in ("extraction", "coverage", "damage")} == {"held"}
    assert during["payment_requests"] == 0 and during["payment_audit"] == []
    assert during["model_calls_attempted"] == 3, "the breaker opened after three failures"
    assert during["breaker"] == "open"
    assert during["claim_status"] == ClaimStatus.RECEIVED.value


def test_after_an_llm_outage_a_rerun_by_hand_completes_and_still_moves_no_money() -> None:
    with environment(os.environ.get("TEST_DATABASE_URL")) as env:
        result = llm_outage.behaviour(env)

    after = result["after_recovery"]
    assert after["held_rows_unchanged_until_rerun"], "nothing re-runs on its own"
    assert after["extraction"] == {"http": 200, "status": "completed"}
    assert after["coverage"] == {"http": 200, "status": "completed"}
    assert after["breaker"] == "closed", "the first re-run probed and closed it"
    assert after["recommendation"]["value"] in {r.value for r in Recommendation}
    assert after["payment_requests"] == 0 and after["payment_audit"] == []


def test_an_llm_outage_leaves_no_clear_value_in_logs_responses_or_audit() -> None:
    with environment(os.environ.get("TEST_DATABASE_URL")) as env:
        result = llm_outage.behaviour(env)

    assert result["texts_scanned"] > 50
    assert result["leaks"] == [], f"canary classes found: {result['leaks']}"
