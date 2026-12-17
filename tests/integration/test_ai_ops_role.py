"""The read-only `ai_ops` role (ADR-152) where it is allowed: the AI monitoring report,
through the API. The web UI's monitoring screen as `ai_ops`:
tests/integration/test_web_replaces_workbench.py.

The read is audited, and the report holds no clear canary value (eval/canaries.json): the
claim is filed with the canary form and the copilot is asked about it first. Canary values
are never printed, only their data class. The refusals everywhere else, the security events
included: tests/access_negative/test_ai_ops_role.py.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from app import audit, users
from app.db import Database
from tests.support.api import Api
from tests.support.copilot import CopilotScript, answer, ask
from tests.support.forms import CANARIES
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim

USER = "ai_ops"
PATH = "/monitoring/ai"


def _leaked(text: str) -> list[str]:
    return [c.data_class for c in CANARIES if c.value in text]


@pytest.fixture
def ops(api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM) -> tuple[Api, str]:
    """The ai_ops user, and a claim with model calls behind it so the report is not empty."""
    api.tokens[USER] = users.create_user(db, USER, "ai_ops")
    claim_id = prepared_claim(api, app, fake_llm, coverage="unclear", damage=None).claim_id
    fake_llm.respond("copilot", CopilotScript(answer("The rear bumper is damaged.")))
    ask(api, claim_id, "What happened?")
    return api, claim_id


def test_ai_ops_reads_the_report_and_the_read_is_audited(
    ops: tuple[Api, str], db: Database
) -> None:
    api, claim_id = ops
    response = api.call(USER, "GET", PATH)
    assert response.status_code == 200, response.status_code
    assert response.json()["summary"]["status"] in ("green", "amber", "red")
    assert claim_id not in response.text
    assert not _leaked(response.text), "clear values in the report"
    reads = [(e.actor, e.outcome) for e in audit.events(db) if e.action == "monitoring.viewed"]
    assert reads == [(USER, audit.ALLOWED)]


def test_the_claims_manager_keeps_the_report(ops: tuple[Api, str]) -> None:
    api, _claim_id = ops
    assert api.call("manager", "GET", PATH).status_code == 200


def test_the_seed_creates_the_ai_ops_user() -> None:
    from scripts.demo import seed

    assert seed.USERS[USER] == "ai_ops"
