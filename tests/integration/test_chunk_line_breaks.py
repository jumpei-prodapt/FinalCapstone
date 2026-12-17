"""W130: chunks keep the line breaks intake tokenised by (app/vectors.chunks).

Joining lines with spaces made one phrase of two lines that most recognisers keep apart
at a line break, and held extraction: a schedule's "India" + "Limitations" (the
wording-set claims) and CL-30418's invoice scan (I15's W114). A name split across two
lines is measured on both paths, the prompt and the embedding (W132, ADR-156)."""

from __future__ import annotations

import re

from app.intake import readers
from app.privacy.scan import holds_clear_value
from app.vectors import chunks
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.llm import FakeLLM

TOKEN = re.compile(r"\btok_[a-z]+_[a-z0-9]+")


def _reply(_messages: object) -> dict[str, object]:
    return {"facts": [{"field": "estimate_amount", "value": "1.00", "confidence": 0.9, "page": 1}]}


def test_cl_30418_invoice_scan_is_extracted_not_held(api: Api, fake_llm: FakeLLM) -> None:
    assert readers.tesseract_path() is not None, "Tesseract is needed: brew install tesseract"
    claim_id = api.submitted_claim_id()
    with open("tests/fixtures/synthetic/claims/CL-30418/scan.pdf", "rb") as handle:
        api.uploaded("document", "scan.pdf", handle.read(), documents.PDF, claim_id)
    fake_llm.respond("extraction", _reply)
    response = api.extract(claim_id)
    assert response.status_code == 200, response.json().get("reason")
    assert response.json()["status"] == "completed"
    assert len(fake_llm.of("extraction")) == 1, "the scan's OCR text was read and sent"


def test_an_undeclared_name_split_across_two_lines_measured(api: Api, fake_llm: FakeLLM) -> None:
    """A name the form does not declare, so only the recognisers can find it."""
    first, surname = "Meenakshi", "Sundaram"
    text = f"Call note\nThe witness is\n{first}\n{surname}\nwho saw the accident.\n"
    claim_id = api.submitted_claim_id()
    doc = api.uploaded("transcript", "note.txt", text.encode(), documents.TEXT, claim_id)
    stored = api.document(doc["document_id"])["text"] or ""
    fake_llm.respond("extraction", _reply)
    response = api.extract(claim_id)
    sent = " ".join(m["content"] for c in fake_llm.of("extraction") for m in c.messages)
    # Measured 2026-12-15 (W132): intake did not tokenise a name split over lines, and
    # both model paths held it. Since ADR-156 the listed word "Meenakshi" takes the
    # name-like word beside it, across the line break, so intake tokenises both parts:
    # neither is stored or sent, and the call goes ahead.
    assert first not in stored and surname not in stored
    assert first not in sent and surname not in sent
    assert TOKEN.search(stored)
    assert (response.status_code, response.json().get("status")) == (200, "completed")
    assert not any(holds_clear_value(piece) for piece in chunks(stored))


def test_a_name_split_across_two_lines(api: Api, fake_llm: FakeLLM) -> None:
    first, surname = canary("personal.name").split(" ", 1)
    text = f"Call note\nThe insured is\n{first}\n{surname}\nwho phoned about the claim.\n"
    claim_id = api.submitted_claim_id()
    doc = api.uploaded("transcript", "note.txt", text.encode(), documents.TEXT, claim_id)
    stored = api.document(doc["document_id"])["text"] or ""
    fake_llm.respond("extraction", _reply)
    response = api.extract(claim_id)
    body = response.json()
    sent = " ".join(m["content"] for c in fake_llm.of("extraction") for m in c.messages)
    # Measured: intake tokenises the name across the line break, so neither part reaches
    # the prompt, and the embedding path (chunks of the stored text) passes the check.
    assert first not in stored and surname not in stored
    assert first not in sent and surname not in sent
    assert TOKEN.search(stored)
    assert (response.status_code, body.get("status")) == (200, "completed")
