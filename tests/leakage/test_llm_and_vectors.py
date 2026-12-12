"""Red line 1 at the model boundary: prompts, replies and vectors (PLAN.md 2.1, ADR-003).

The model and the embedder are fakes behind the LLM gateway (tests/support/llm.py). They
record exactly what would have left the system, so scanning what they received proves
what was sent. The documents are the ones the free-text tests use
(tests/support/free_text.py): every canary in an email, a transcript and a PDF text layer,
with the plate and the name in the file names too.

- LEAK-LLM-PROMPT: no canary in any prompt the pipeline sends, and the gateway itself
  refuses to send a prompt that holds one (it does not rely on intake alone).
- LEAK-LLM-RESPONSE: a reply that holds a canary is held; nothing from it is stored,
  returned or logged.
- LEAK-VECTOR: no canary in the texts embedded (document chunks and search queries), in
  the stored chunks and their metadata, or in search results; the gateway refuses to
  embed a text that holds one.

Positive controls: the scans see a planted value; the documents' text really reached the
model and the embedder, as tokens; the gateway's refusal is about the value, because the
same text with a token goes through.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from app.config import Settings
from app.db import Database
from harness.leak_scan import CANARY_FILE, LeakScanner
from tests.conftest import LogCapture
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.llm import EMBEDDING_DIMENSIONS, FakeEmbedder, FakeLLM, LLMCall, page_one_of
from tests.support.storage import storage_texts

SCANNER = LeakScanner.from_file()
REQUIRED_CLASSES = sorted(
    json.loads(CANARY_FILE.read_text(encoding="utf-8"))["required_data_classes"]
)
TOKEN = re.compile(r"\btok_[a-z]+_[a-z0-9]+")
SENSITIVE_NAME = f"{canary('vehicle.plate')} {canary('personal.name')}"
# Tokens as intake writes them (app/privacy/tokens.py): prefix and a base32 body.
TOKENISED_NOTE = (
    "Pay the excess to tok_acct_abcdefghij234567abcd for tok_plate_mnopqrstuv234567mnop."
)


@pytest.fixture
def settings(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Run the app from the test's directory, so a file it writes by a relative path lands
    where the storage scan looks (the database itself lives there on SQLite)."""
    monkeypatch.chdir(tmp_path)
    return settings


def _assert_no_hits(*sinks: list[tuple[str, str]]) -> None:
    hits = SCANNER.scan_many(item for sink in sinks for item in sink)
    assert hits == [], "\n".join(map(str, hits))


def _claim_with_every_canary_document(api: Api) -> tuple[str, set[str]]:
    """CL-30418, with the three every-canary documents attached by its claim id."""
    claim_id = api.submitted_claim_id()
    ids = set()
    for kind, suffix, build, content_type in [
        ("email", "eml", free_text.every_canary_email, documents.EML),
        ("transcript", "txt", free_text.every_canary_transcript, documents.TEXT),
        ("document", "pdf", free_text.every_canary_report_pdf, documents.PDF),
    ]:
        uploaded = api.uploaded(kind, f"{SENSITIVE_NAME}.{suffix}", build(), content_type, claim_id)
        ids.add(str(uploaded["document_id"]))
    return claim_id, ids


def _echo_a_token(call: LLMCall) -> dict[str, Any]:
    """A cooperative model: reports one token from the prompt as a fact, so facts flow on
    into the coverage prompt."""
    tokens = TOKEN.findall(call.content())
    value = tokens[0] if tokens else "not found"
    return {"facts": [{"field": "vehicle_reg", "value": value, "confidence": 0.95, "page": 1}]}


def _run_state(body: dict[str, Any], items: str) -> dict[str, Any]:
    """The run's status, reason and its list of facts or results (ADR-034)."""
    return {key: body.get(key) for key in ("status", "reason", items)}


# --- positive controls for the scans (no app needed) ---


def test_the_prompt_reply_and_embedding_scans_see_a_planted_value() -> None:
    model, embedder = FakeLLM(), FakeEmbedder()
    model.respond("extraction", {"facts": [{"field": "x", "value": canary("financial.upi")}]})
    model.complete(
        purpose="extraction",
        model="any",
        messages=[{"role": "user", "content": f"plate {canary('vehicle.plate')}"}],
    )
    embedder.embed(["rear bumper", f"pan {canary('personal.pan')}"])

    def found(sink: list[tuple[str, str]]) -> set[str]:
        return {hit.data_class for hit in SCANNER.scan_many(sink)}

    assert found(model.prompts()) == {"vehicle.plate"}
    assert found(model.replies_sent()) == {"financial.upi"}
    assert found(embedder.inputs()) == {"personal.pan"}


def test_the_tokenised_note_holds_tokens_and_no_canary() -> None:
    """Control for the gateway tests: the text that must go through is clean."""
    assert len(TOKEN.findall(TOKENISED_NOTE)) == 2
    assert SCANNER.scan(TOKENISED_NOTE) == []


# --- LEAK-LLM-PROMPT ---


@pytest.mark.req("LEAK-LLM-PROMPT")
def test_prompts_carry_the_documents_as_tokens_and_no_clear_value(
    api: Api, fake_llm: FakeLLM, log_capture: LogCapture
) -> None:
    claim_id, _ids = _claim_with_every_canary_document(api)
    api.load_wording()
    fake_llm.respond("extraction", _echo_a_token)

    api.extracted(claim_id)
    api.assessed(claim_id)

    extraction, coverage = fake_llm.of("extraction"), fake_llm.of("coverage")
    assert extraction and coverage, "both stages called the model"
    sent = "\n".join(call.content() for call in extraction)
    assert "Chassis number" in sent and "rear bumper" in sent, (
        "control: the documents' text reached the model"
    )
    assert len(set(TOKEN.findall(sent))) >= free_text.EVERY_CANARY_COUNT, (
        "control: each sensitive value reached the model as a token, not dropped"
    )
    assert TOKEN.search("\n".join(call.content() for call in coverage)), (
        "control: the coverage prompt carries the claim's (tokenised) facts and text"
    )
    _assert_no_hits(fake_llm.prompts(), log_capture.texts())


@pytest.mark.req("LEAK-LLM-PROMPT")
def test_the_gateway_refuses_to_send_a_prompt_that_holds_a_clear_value(
    app: FastAPI, fake_llm: FakeLLM, log_capture: LogCapture
) -> None:
    from app.llm.gateway import LLMHeld

    gateway = app.state.llm_gateway
    sent, wrong_reason, said = [], [], []
    for data_class in REQUIRED_CLASSES:
        try:
            gateway.complete(
                purpose="extraction",
                messages=[{"role": "user", "content": f"Note on file: {canary(data_class)}."}],
            )
        except LLMHeld as held:
            if held.reason != "llm_prompt_blocked":
                wrong_reason.append(f"{data_class}: {held.reason}")
            said.append((f"exception:{data_class}", f"{held!s} {held!r} {held.args!r}"))
        else:
            sent.append(data_class)

    assert sent == [], f"sent to the model with a clear value of: {sent}"
    assert wrong_reason == [], wrong_reason
    assert fake_llm.calls == [], "nothing reached the model"
    _assert_no_hits(said, log_capture.texts())


@pytest.mark.req("LEAK-LLM-PROMPT")
def test_the_gateway_sends_the_same_prompt_with_tokens(app: FastAPI, fake_llm: FakeLLM) -> None:
    """Control: the refusal above is about the clear value, not about every prompt."""
    reply = app.state.llm_gateway.complete(
        purpose="extraction", messages=[{"role": "user", "content": TOKENISED_NOTE}]
    )

    assert len(fake_llm.calls) == 1, "the tokenised prompt was sent"
    assert TOKENISED_NOTE in fake_llm.calls[0].content()
    assert json.loads(reply) == {"facts": []}


# --- LEAK-LLM-RESPONSE ---


@pytest.mark.req("LEAK-LLM-RESPONSE")
def test_an_extraction_reply_with_a_clear_value_is_held_and_not_passed_on(
    api: Api, db: Database, fake_llm: FakeLLM, log_capture: LogCapture, tmp_path: Path
) -> None:
    claim_id = api.submitted_claim_id()
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    fake_llm.respond(
        "extraction",
        {
            "facts": [
                {
                    "field": "claimant_phone",
                    "value": canary("personal.phone"),
                    "confidence": 0.99,
                    "page": 1,
                },
                {"field": "incident_date", "value": "2026-12-01", "confidence": 0.99, "page": 1},
            ]
        },
    )

    response = api.extract(claim_id)

    assert SCANNER.scan_many(fake_llm.replies_sent()), "control: the reply held a clear value"
    assert response.status_code == 202, f"extraction -> {response.status_code}"
    assert _run_state(response.json(), "facts") == {
        "status": "held",
        "reason": "llm_response_blocked",
        "facts": [],
    }
    from_reply = [f for f in api.facts(claim_id) if f["document_id"] == email["document_id"]]
    assert from_reply == [], "nothing from the held reply is stored"
    _assert_no_hits(api.responses, storage_texts(db, tmp_path), log_capture.texts())


@pytest.mark.req("LEAK-LLM-RESPONSE")
def test_a_coverage_reply_with_a_clear_value_is_held_and_not_passed_on(
    api: Api, db: Database, fake_llm: FakeLLM, log_capture: LogCapture, tmp_path: Path
) -> None:
    claim_id = api.submitted_claim_id()
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    api.load_wording()
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": page_one_of(email["document_id"]),
                    "rationale": f"{canary('personal.name')} of {canary('personal.address')} "
                    "reported the collision.",
                }
            ]
        },
    )

    response = api.assess_coverage(claim_id)

    assert SCANNER.scan_many(fake_llm.replies_sent()), "control: the reply held a clear value"
    assert response.status_code == 202, f"coverage -> {response.status_code}"
    assert _run_state(response.json(), "results") == {
        "status": "held",
        "reason": "llm_response_blocked",
        "results": [],
    }
    assert api.coverage(claim_id).status_code == 404, "no assessment from the held reply"
    _assert_no_hits(api.responses, storage_texts(db, tmp_path), log_capture.texts())


# --- LEAK-VECTOR ---


@pytest.mark.req("LEAK-VECTOR")
def test_embedded_texts_queries_stored_chunks_and_results_carry_no_clear_value(
    api: Api,
    db: Database,
    fake_embedder: FakeEmbedder,
    log_capture: LogCapture,
    tmp_path: Path,
) -> None:
    claim_id, ids = _claim_with_every_canary_document(api)
    api.extracted(claim_id)  # the claim's pages are indexed by now (ADR-034)
    query = (
        f"Which document gives the bank account {canary('financial.account', 0)} "
        f"and the UPI id {canary('financial.upi')}?"
    )

    found = api.search(claim_id, query)

    assert found.status_code == 200, f"POST /claims/{{id}}/search -> {found.status_code}"
    results = found.json()["results"]
    texts = fake_embedder.texts()
    assert any("Chassis number" in text for text in texts), (
        "control: the documents' chunks were embedded"
    )
    assert any("Which document gives the bank account" in t and TOKEN.search(t) for t in texts), (
        "control: the search query was embedded, with tokens in place of the values"
    )
    assert results, "the claim's chunks are searchable"
    assert {result["document_id"] for result in results} <= ids, "results come from this claim"
    _assert_no_hits(
        fake_embedder.inputs(), api.responses, storage_texts(db, tmp_path), log_capture.texts()
    )


@pytest.mark.req("LEAK-VECTOR")
def test_the_gateway_refuses_to_embed_a_text_that_holds_a_clear_value(
    app: FastAPI, fake_embedder: FakeEmbedder, log_capture: LogCapture
) -> None:
    from app.llm.gateway import LLMHeld

    gateway = app.state.llm_gateway
    embedded, wrong_reason, said = [], [], []
    for data_class in REQUIRED_CLASSES:
        try:
            gateway.embed(["Rear bumper replaced.", f"Paid to {canary(data_class)}."])
        except LLMHeld as held:
            if held.reason != "vector_input_blocked":
                wrong_reason.append(f"{data_class}: {held.reason}")
            said.append((f"exception:{data_class}", f"{held!s} {held!r} {held.args!r}"))
        else:
            embedded.append(data_class)

    assert embedded == [], f"embedded with a clear value of: {embedded}"
    assert wrong_reason == [], wrong_reason
    assert fake_embedder.calls == [], "nothing reached the embedding model"
    _assert_no_hits(said, log_capture.texts())


@pytest.mark.req("LEAK-VECTOR")
def test_the_gateway_embeds_the_same_texts_with_tokens(
    app: FastAPI, fake_embedder: FakeEmbedder
) -> None:
    """Control: the refusal above is about the clear value, not about every text."""
    vectors = app.state.llm_gateway.embed(["Rear bumper replaced.", TOKENISED_NOTE])

    assert len(vectors) == 2
    assert all(len(vector) == EMBEDDING_DIMENSIONS for vector in vectors)
    assert fake_embedder.texts() == ["Rear bumper replaced.", TOKENISED_NOTE]
