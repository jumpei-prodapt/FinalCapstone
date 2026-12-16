"""The copilot's time budget per question (ADR-148): 20 s from the start of the run, across
turns and tool calls. No turn starts with less than 2 s left, and each turn's call is
limited to the time left. When the budget runs out the answer is held
(`copilot_time_budget`); what the run really did is still listed.

The run's clock is replaced, so the budget is spent by the scripted turns, not by
waiting."""

from __future__ import annotations

from typing import Any

import pytest

from app import audit
from app.copilot import agent
from app.db import Database
from app.llm.gateway import CALL_LIMIT
from tests.support.api import Api
from tests.support.copilot import CopilotScript, answer, ask, claim_with_email, tool_calls
from tests.support.llm import FakeLLM, LLMCall


class Clock:
    def __init__(self) -> None:
        self.now = 500.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(agent, "clock", fake)
    return fake


def _turn(clock: Clock, seconds: float, step: dict[str, Any], limits: list[float]) -> Any:
    """A model turn that takes `seconds` and records the time limit it was given."""

    def run(_call: LLMCall) -> dict[str, Any]:
        limit = CALL_LIMIT.get()
        limits.append(limit.timeout if limit is not None else -1.0)
        clock.now += seconds
        return step

    return run


def _claim(api: Api) -> str:
    claim_id, _ = claim_with_email(api)
    api.load_wording()
    return claim_id


def test_the_question_is_held_when_its_budget_runs_out_and_keeps_what_the_run_did(
    api: Api, fake_llm: FakeLLM, db: Database, clock: Clock
) -> None:
    claim_id = _claim(api)
    limits: list[float] = []
    proposal = {"amount": "1000.00", "reason": "Estimate", "policy_clause": "OD-2.1"}
    fake_llm.respond(
        "copilot",
        CopilotScript(
            _turn(clock, 9.5, tool_calls(("claim_history", {})), limits),
            _turn(clock, 9.5, tool_calls(("propose_payment", proposal)), limits),
            final=answer("Too late to be shown."),
        ),
    )

    response = ask(api, claim_id, "What happened on this claim?")

    assert response.status_code == 202, response.status_code
    body = response.json()
    assert (body["status"], body["reason"], body["answer"]) == (
        "held",
        "copilot_time_budget",
        None,
    )
    assert [t["tool"] for t in body["tool_calls"]] == ["claim_history", "propose_payment"]
    assert len(body["proposals"]) == 1, "the proposal the run made is still listed"
    assert len(fake_llm.of("copilot")) == 2, "no third turn with 1 s left"
    assert limits == [15.0, 10.5]
    held = [e for e in audit.events(db, claim_id) if e.action == "copilot.held"]
    assert [e.reason for e in held] == ["copilot_time_budget"]


def test_a_question_inside_its_budget_is_answered(
    api: Api, fake_llm: FakeLLM, clock: Clock
) -> None:
    claim_id = _claim(api)
    limits: list[float] = []
    fake_llm.respond(
        "copilot",
        CopilotScript(
            _turn(clock, 4.0, tool_calls(("claim_history", {})), limits),
            final=_turn(clock, 3.0, answer("The claim was received."), limits),
        ),
    )

    body = ask(api, claim_id, "What happened on this claim?").json()

    assert (body["status"], body["answer"]) == ("completed", "The claim was received.")
    assert limits == [15.0, 15.0]


def test_a_turn_starts_with_exactly_two_seconds_left_but_not_with_less(
    api: Api, fake_llm: FakeLLM, clock: Clock
) -> None:
    claim_id = _claim(api)
    limits: list[float] = []
    fake_llm.respond(
        "copilot",
        CopilotScript(
            _turn(clock, 18.0, tool_calls(("claim_history", {})), limits),
            final=_turn(clock, 0.5, answer("Done reading."), limits),
        ),
    )

    body = ask(api, claim_id, "What happened on this claim?").json()

    assert (body["status"], body["answer"]) == ("completed", "Done reading.")
    assert limits == [15.0, 2.0]
