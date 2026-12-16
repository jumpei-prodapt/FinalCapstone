"""The AI monitoring screen (ADR-127) driven with streamlit.testing.v1.AppTest against the
real API in process: the claims manager sees the checks, model calls and drift; anyone
else sees the API's refusal. Every rendered text is scanned for the canary values."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from streamlit.testing.v1 import AppTest

from tests.support.api import Api
from tests.support.copilot import CopilotScript, answer, ask, tool_calls
from tests.support.forms import CANARIES
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim

UI = Path(__file__).resolve().parents[2] / "ui"
SCREEN = UI / "screens" / "monitoring.py"


@pytest.fixture(autouse=True)
def _workbench_on_path() -> Iterator[None]:
    sys.path.insert(0, str(UI))
    yield
    sys.path.remove(str(UI))


def _run(api: Api, user: str, role: str) -> AppTest:
    at = AppTest.from_file(str(SCREEN), default_timeout=60)
    at.session_state["api_http"] = api.client
    at.session_state["token"] = api.tokens[user]
    at.session_state["role"] = role
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    [show] = [b for b in at.button if b.label == "Show the report"]
    show.click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _texts(at: AppTest) -> str:
    parts: list[str] = []
    for kind in ("title", "subheader", "markdown", "caption", "error", "warning"):
        parts += [str(e.value) for e in getattr(at, kind)]
    parts += [t.value.to_string() for t in at.dataframe]
    parts += [f"{m.label} {m.value}" for m in at.metric]
    return "\n".join(parts)


def test_the_manager_sees_checks_calls_denials_and_drift(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    claim_id = prepared_claim(api, app, fake_llm, coverage="unclear", damage=None).claim_id
    fake_llm.respond("copilot", CopilotScript(tool_calls(("approve_payment", {})), answer("No.")))
    ask(api, claim_id, "What happened?")

    at = _run(api, "manager", "claims_manager")
    shown = _texts(at)
    assert "🔴 red" in shown, "the unknown-tool denial is red"
    for heading in ("Checks against thresholds", "Model calls", "Denials", "Input drift (PSI)"):
        assert heading in shown, heading
    assert "unknown_tool_denials" in shown and "psi.incident_type" in shown
    assert "copilot.tool:unknown_tool" in shown
    assert claim_id not in shown
    leaked = [c.data_class for c in CANARIES if c.value in shown]
    assert not leaked, f"clear values on screen: {leaked}"


def test_an_adjuster_sees_the_refusal(api: Api) -> None:
    at = _run(api, "adj_a", "adjuster")
    assert "role" in "\n".join(str(e.value) for e in at.error)
    assert not at.dataframe
