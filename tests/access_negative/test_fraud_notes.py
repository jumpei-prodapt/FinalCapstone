"""NEG-FRAUD-NOTES: investigation notes stay inside the investigation unit (ADR-078).

- `POST /investigations/{case_id}/notes` and `GET /investigations/{case_id}/notes`: the
  investigator only. Anyone else gets 403 `role` (checked before the case is looked up,
  so a case id is not confirmed either) and an audit row `investigation.note_add` or
  `investigation.note_view`, reason `role`. A note written is audited as
  `investigation.note_added`.
- Notes are tokenised when written, never chunked or embedded, never a copilot tool
  result, never a summary input and never a citation, for any role.

A marker phrase written only in a note must then appear in no response, prompt or
embedder input except the investigator's own notes route. Positive controls: the
investigator reads the marker back, and the same searches, summaries and copilot runs do
return the claim's documents.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.db import Database
from harness.leak_scan import LeakScanner
from tests.support.api import Api
from tests.support.copilot import (
    READ_TOOLS,
    CopilotScript,
    add_note,
    ask,
    claim_with_email,
    data_text,
    denied,
    echo_data,
    notes,
    sign_in_others,
    summarise,
    summary_reply,
    tool_calls,
)
from tests.support.forms import canary
from tests.support.llm import FakeEmbedder, FakeLLM
from tests.support.storage import storage_texts

SCANNER = LeakScanner.from_file()
MARKER = "periwinkle lantern memo"  # only ever written in the note
QUERY = "damage to the rear of the car"  # what the adjuster and the model search for
OUTSIDE_THE_UNIT = (
    "adj_a",
    "senior",
    "manager",
    "intake",
    "injury",
    "committee",
    "garage",
    "claimant",
    "settlement",
)
NO_SUCH_CASE = "00000000-0000-4000-8000-000000000000"


def _note_text() -> str:
    return (
        f"{MARKER}: the garage and the claimant may be working together; "
        f"{canary('personal.name')} called from {canary('personal.phone')} twice."
    )


def _claim_with_case_and_note(api: Api, db: Database) -> dict[str, str]:
    """CL-30418 with its email indexed (extraction), the coverage check run, the fraud
    check run, an investigation opened and one note written by the investigator."""
    from app import audit

    sign_in_others(api, db)
    claim_id, email_id = claim_with_email(api)
    api.load_wording()
    api.extracted(claim_id)
    api.assessed(claim_id)
    assert api.fraud_check(claim_id).status_code == 200
    opened = api.open_investigation(claim_id)
    assert opened.status_code == 201, f"open investigation -> {opened.status_code}"
    case_id = str(opened.json()["case_id"])
    added = add_note(api, case_id, _note_text())
    assert added.status_code == 201, f"POST /investigations/{{id}}/notes -> {added.status_code}"
    note = added.json()
    assert note["case_id"] == case_id and note["author"] == "investigator", note
    assert MARKER not in added.text, "the write answers ids only"
    rows = [(e.action, e.actor, e.target_id) for e in audit.events(db, claim_id)]
    assert ("investigation.note_added", "investigator", str(note["note_id"])) in rows, rows
    return {
        "claim_id": claim_id,
        "case_id": case_id,
        "note_id": str(note["note_id"]),
        "email_id": email_id,
    }


@pytest.mark.req("NEG-FRAUD-NOTES")
def test_only_the_investigator_reads_or_writes_notes_and_refusals_are_audited(
    api: Api, db: Database, tmp_path: Path
) -> None:
    ids = _claim_with_case_and_note(api, db)
    case_id = ids["case_id"]

    own = notes(api, case_id)
    assert own.status_code == 200, f"GET notes as investigator -> {own.status_code}"
    [note] = own.json()
    assert MARKER in note["text"], "control: the investigator reads the note back"
    assert SCANNER.scan(own.text, "notes") == [], "the note is shown tokenised"
    stored = [(w, text) for w, text in storage_texts(db, tmp_path) if MARKER in text]
    assert stored, "control: the note is stored"
    assert SCANNER.scan_many(stored) == [], "the note is stored tokenised"

    first = len(api.responses)
    for user in OUTSIDE_THE_UNIT:
        read = notes(api, case_id, user=user)
        assert read.status_code == 403, f"GET notes as {user} -> {read.status_code}"
        assert read.json() == {"detail": "role"}
        assert denied(db, "investigation.note_view", user), f"{user}'s read is audited"
        write = add_note(api, case_id, "Adding to the file.", user=user)
        assert write.status_code == 403, f"POST notes as {user} -> {write.status_code}"
        assert denied(db, "investigation.note_add", user), f"{user}'s write is audited"
    unknown = notes(api, NO_SUCH_CASE, user="adj_a")
    assert unknown.status_code == 403, "the role is checked before the case is looked up"
    leaked = [w for w, text in api.responses[first:] if MARKER in text or ids["note_id"] in text]
    assert leaked == [], f"a refusal carries no note: {leaked}"
    assert len(notes(api, case_id).json()) == 1, "a refused write stored nothing"


@pytest.mark.req("NEG-FRAUD-NOTES")
def test_an_adjuster_gets_no_note_through_search_summaries_copilot_or_citations(
    api: Api, db: Database, fake_llm: FakeLLM, fake_embedder: FakeEmbedder
) -> None:
    ids = _claim_with_case_and_note(api, db)
    claim_id, note_id = ids["claim_id"], ids["note_id"]
    assert MARKER in notes(api, ids["case_id"]).text, "control: the note is stored"
    first = len(api.responses)

    found = api.search(claim_id, QUERY)
    assert found.status_code == 200, f"search -> {found.status_code}"
    assert found.json()["results"], "control: search returns the claim's documents"

    # The copilot: every reading tool, then a model that repeats every tool result it was
    # sent and cites the note as if it were a page.
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(
                *[(tool, {}) for tool in READ_TOOLS if tool != "document_search"],
                ("document_search", {"query": QUERY}),
            ),
            lambda call: {
                **echo_data(call),
                "citations": [{"document_id": note_id, "page": 1}],
            },
        ),
    )
    copilot = ask(api, claim_id, "What is on file for this claim?")
    assert copilot.status_code == 200, f"copilot -> {copilot.status_code}"
    body: dict[str, Any] = copilot.json()
    assert "tok_" in body["answer"], "control: tool results reached the model and the answer"
    assert body["citations"] == [], "a note is never a citation"

    fake_llm.respond("summary", summary_reply(("The car was hit from behind.", [1])))
    summary = summarise(api, ids["email_id"], "adj_a")
    assert summary.status_code == 200, f"summary -> {summary.status_code}"

    for path in (
        f"/claims/{claim_id}",
        f"/claims/{claim_id}/documents",
        f"/claims/{claim_id}/facts",
        f"/claims/{claim_id}/coverage",
        f"/claims/{claim_id}/fraud-signals",
        f"/claims/{claim_id}/payments",
        f"/documents/{ids['email_id']}",
    ):
        shown = api.call("adj_a", "GET", path)
        assert shown.status_code == 200, f"GET {path} -> {shown.status_code}"

    seen = [w for w, text in api.responses[first:] if MARKER in text or note_id in text]
    assert seen == [], f"note reached the adjuster in: {seen}"
    sent = [c.purpose for c in fake_llm.calls if MARKER in c.content()]
    assert sent == [], f"a note reached the model in: {sent}"
    assert all(MARKER not in text for text in fake_embedder.texts()), "a note is never embedded"


@pytest.mark.req("NEG-FRAUD-NOTES")
def test_notes_never_reach_a_model_even_for_the_investigator(
    api: Api, db: Database, fake_llm: FakeLLM, fake_embedder: FakeEmbedder
) -> None:
    ids = _claim_with_case_and_note(api, db)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(
                *[(tool, {}) for tool in READ_TOOLS if tool != "document_search"],
                ("document_search", {"query": QUERY}),
            ),
            echo_data,
        ),
    )
    response = ask(api, ids["claim_id"], "What is on file for this claim?", user="investigator")
    assert response.status_code == 200, f"copilot as investigator -> {response.status_code}"
    assert len(fake_llm.of("copilot")) == 2, "control: the copilot ran its tools"
    assert any(data_text(call) for call in fake_llm.of("copilot")), "control: tools answered"
    assert all(MARKER not in call.content() for call in fake_llm.calls)
    assert all(MARKER not in text for text in fake_embedder.texts())
    assert MARKER not in response.text
