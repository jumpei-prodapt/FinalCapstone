"""Red line 1 for the copilot and summaries (ADR-075, ADR-076): what an adjuster types into
the copilot, what its tools return and what the model answers.

- LEAK-LLM-PROMPT: a question carrying clear values is tokenised before any prompt; the
  question still reaches the model (a marker word in it is seen) with the values as
  tokens. Tool results over the every-canary documents carry no value either.
- LEAK-LLM-RESPONSE: a copilot or summary reply that repeats a clear value is held
  (`llm_response_blocked`): no answer or point, nothing stored, no side effect, and the
  value is in no response, log or audit row.

Positive controls: the fake model really sent the value back, and the question's marker
word really reached the model.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import Settings
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.copilot import (
    READ_TOOLS,
    CopilotScript,
    answer,
    ask,
    echo_data,
    summarise,
    summary_reply,
    tool_calls,
)
from tests.support.forms import canary
from tests.support.llm import FakeLLM
from tests.support.storage import storage_texts

SCANNER = LeakScanner.from_file()
QUESTION_MARKER = "marmalade"


@pytest.fixture
def settings(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Run the app from the test's directory, so the storage scan sees what it writes."""
    monkeypatch.chdir(tmp_path)
    return settings


def _every_canary_claim(api: Api) -> tuple[str, str]:
    claim_id = api.submitted_claim_id()
    for kind, suffix, build, content_type in [
        ("email", "eml", free_text.every_canary_email, documents.EML),
        ("transcript", "txt", free_text.every_canary_transcript, documents.TEXT),
    ]:
        api.uploaded(kind, f"letter.{suffix}", build(), content_type, claim_id)
    report = api.uploaded(
        "document", "letter.pdf", free_text.every_canary_report_pdf(), documents.PDF, claim_id
    )
    api.load_wording()
    api.extracted(claim_id)
    return claim_id, str(report["document_id"])


def _audit_texts(db: Database) -> list[tuple[str, str]]:
    from app import audit

    return [(f"audit:{e.action}", repr(vars(e))) for e in audit.events(db)]


@pytest.mark.req("LEAK-LLM-PROMPT")
def test_the_copilot_question_and_tool_results_reach_the_model_as_tokens(
    api: Api, db: Database, fake_llm: FakeLLM, log_capture: LogCapture
) -> None:
    claim_id, _report_id = _every_canary_claim(api)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(
                *[(tool, {}) for tool in READ_TOOLS if tool != "document_search"],
                ("document_search", {"query": "where should the claim be paid"}),
            ),
            echo_data,
        ),
    )
    question = (
        f"{QUESTION_MARKER}: is {canary('vehicle.plate')} covered, and can we pay account "
        f"{canary('financial.account')} for {canary('personal.name')}?"
    )

    response = ask(api, claim_id, question)

    assert response.status_code == 200, f"copilot -> {response.status_code}"
    first = fake_llm.of("copilot")[0].content()
    assert QUESTION_MARKER in first, "control: the question reached the model"
    assert "tok_acct_" in first and "tok_plate_" in first, "its values as tokens"
    hits = SCANNER.scan_many(
        [*fake_llm.prompts(), *api.responses, *log_capture.texts(), *_audit_texts(db)]
    )
    assert hits == [], "\n".join(map(str, hits))


@pytest.mark.req("LEAK-LLM-RESPONSE")
def test_a_copilot_or_summary_reply_with_a_clear_value_is_held_and_leaves_nothing(
    api: Api, db: Database, fake_llm: FakeLLM, log_capture: LogCapture, tmp_path: Path
) -> None:
    claim_id, report_id = _every_canary_claim(api)
    payments_before = api.payments_of(claim_id)
    phone = canary("personal.phone")
    fake_llm.respond(
        "copilot",
        CopilotScript(
            answer(f"Call the claimant on {phone}.", [{"document_id": report_id, "page": 1}])
        ),
    )
    fake_llm.respond("summary", summary_reply((f"The claimant's phone is {phone}.", [1])))
    first = len(api.responses)

    copilot = ask(api, claim_id, "How do I reach the claimant?")
    summary = summarise(api, report_id, "adj_a")

    assert copilot.status_code == 202, f"copilot -> {copilot.status_code}"
    assert any(phone in text for _w, text in fake_llm.replies_sent()), (
        "control: the model really sent the value back"
    )
    body = copilot.json()
    assert (body["status"], body["reason"], body["answer"]) == (
        "held",
        "llm_response_blocked",
        None,
    )
    assert body["citations"] == [] and body["proposals"] == []
    assert summary.status_code == 202, f"summary -> {summary.status_code}"
    assert (summary.json()["reason"], summary.json()["points"]) == ("llm_response_blocked", [])
    assert api.payments_of(claim_id) == payments_before, "no side effect"
    hits = SCANNER.scan_many(
        [
            *api.responses[first:],
            *log_capture.texts(),
            *_audit_texts(db),
            *storage_texts(db, tmp_path),
        ]
    )
    assert hits == [], "\n".join(map(str, hits))
