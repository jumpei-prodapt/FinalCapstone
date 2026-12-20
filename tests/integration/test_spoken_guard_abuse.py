"""Abuse of the spoken-number guard (ADR-182): text stuffed with number words.

The guard holds text in which a long run of number words is left after tokenisation (fail
closed). Someone who knows this can stuff a document with number words ("one two three
four five six seven eight", a made-up plate said letter by letter) to have its text held.
On a claim that is otherwise clear (fast_track), through the API, for an email and a call
transcript:

- either the text is withheld (warning `text_withheld`, no stored text, nothing to the
  model) and `document_unread` keeps the claim in standard_review, or a recogniser places
  the stuffed run (a plate, a phone, an account) and it is kept as tokens, no spoken run
  left; stuffing never helps the claim reach fast_track;
- the claim is never rejected (red line 2);
- the audit row holds codes only, no word of the text;
- no canary leaks, though the stuffed text also says the claim's phone as words.

Security verification of 2026-12-20 (evidence/security-verification-2026-12-20.md).
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.db import Database
from app.models import AuditEvent
from app.privacy.spoken import spoken_view
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    RECOMMENDATIONS,
    REJECTION,
    codes,
    prepared_claim,
    recommended,
)

SCANNER = LeakScanner.from_file()
WORDS = "zero one two three four five six seven eight nine".split()


def said(value: str) -> str:
    return " ".join(WORDS[int(c)] if c.isdigit() else c.lower() for c in value if c.isalnum())


PHONE_SAID = said(re.sub(r"\D", "", canary("personal.phone"))[-10:])
STUFFED = "one two three four five six seven eight"
# A plate made up for this test (no canary): state code, district, series, number.
FAKE_PLATE_SAID = said("KA05MN1234")

# Each attack and what the system does with it, as measured on 2026-12-20:
# "withheld": nothing places the run, so the guard holds the whole text (fail closed);
# "tokenised": a recogniser places the run in the view (a plate, a phone, an account), so
# it is replaced by a token and the text is kept with no spoken run left.
ATTACKS = {
    "digits": (f"Please note the reference {STUFFED} for the file.", "withheld"),
    "fake_code": ("The code was x y z one two three q r s four five six, done.", "withheld"),
    "fake_plate": (f"The other car was {FAKE_PLATE_SAID} and it drove away.", "tokenised"),
    "digits_with_canary": (
        f"Call me on {PHONE_SAID}. Reference {STUFFED} {STUFFED} nine nine nine.",
        "tokenised",
    ),
}


def _rerun(api: Api, claim_id: str) -> None:
    for response in (
        api.extract(claim_id),
        api.assess_coverage(claim_id),
        api.fraud_check(claim_id),
    ):
        assert response.status_code == 200, response.status_code


def _upload(api: Api, kind: str, text: str, claim_id: str) -> dict[str, Any]:
    if kind == "email":
        raw = documents.eml("Re: my claim", text, "someone@mail.example")
        return api.uploaded("email", "more.eml", raw, documents.EML, claim_id)
    raw = documents.transcript("[00:00:09] spk_1: " + text)
    return api.uploaded("transcript", "call.txt", raw, documents.TEXT, claim_id)


def _audit_rows(db: Database, document_id: str) -> list[dict[str, Any]]:
    with db.session() as session:
        rows = session.scalars(select(AuditEvent).where(AuditEvent.target_id == document_id))
        return [{c.name: getattr(r, c.name) for c in AuditEvent.__table__.columns} for r in rows]


@pytest.mark.parametrize("kind", ["email", "transcript"])
@pytest.mark.parametrize("attack", sorted(ATTACKS))
def test_stuffed_number_words_are_withheld_or_tokenised_never_helping_the_claim(
    api: Api,
    app: FastAPI,
    db: Database,
    fake_llm: FakeLLM,
    log_capture: LogCapture,
    kind: str,
    attack: str,
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"
    calls_before = len(fake_llm.calls)

    text, outcome = ATTACKS[attack]

    upload = _upload(api, kind, text, prepared.claim_id)
    stored = api.document(upload["document_id"])["text"]
    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)
    rows = _audit_rows(db, upload["document_id"])
    actions = [r["action"] for r in rows]

    if outcome == "withheld":
        # No stored text, the warning shown, an audit row; kept off fast_track by the
        # unread document.
        assert {"code": "text_withheld", "claim_id": None} in upload["warnings"], upload
        assert stored is None
        assert "document.text_withheld" in actions, actions
        assert body["recommendation"] == "standard_review", body["reasons"]
        assert "document_unread" in codes(body), body["reasons"]
    else:
        # Kept as tokens: no spoken run left, the claim's course as before the upload.
        assert upload["warnings"] == [], upload
        assert stored is not None and "tok_" in stored
        assert spoken_view(stored).runs == [], stored
        assert "document.text_withheld" not in actions, actions
        assert body["recommendation"] == "fast_track", body["reasons"]

    # Never rejected (red line 2).
    assert body["recommendation"] in RECOMMENDATIONS
    claim = api.call("adj_a", "GET", f"/claims/{prepared.claim_id}").json()
    assert not REJECTION.search(str(claim.get("status", ""))), claim.get("status")
    assert api.payments_of(prepared.claim_id) == [], "no payment moved"

    # The audit rows of the document hold codes only.
    dumped = repr(rows).casefold()
    for word in ("reference", "drove", "call me", "seven eight", "k a zero", "x y z"):
        assert word not in dumped, f"text in an audit row: {word!r}"

    # No canary in what was sent to the model after the upload, the logs or the audit.
    prompts = "\n".join(call.content() for call in fake_llm.calls[calls_before:])
    for form in ("seven eight", "k a zero", "x y z", PHONE_SAID):
        assert form not in prompts, f"a spoken form reached the model: {form[:12]!r}"
    places = [("prompts", prompts), ("audit", repr(rows)), *log_capture.texts()]
    hits = [hit for where, text in places for hit in SCANNER.scan(text, where)]
    assert hits == [], hits
    assert PHONE_SAID not in "\n".join(text for _, text in log_capture.texts())


def test_number_words_in_ordinary_prose_are_not_withheld(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The control: short counts said as words are read and the claim still fast-tracks."""
    prepared = prepared_claim(api, app, fake_llm)
    text = "There were two cars and one scooter; the surveyor came in three or four days."

    upload = _upload(api, "transcript", text, prepared.claim_id)

    assert upload["warnings"] == [], upload
    assert "two cars" in (api.document(upload["document_id"])["text"] or "")
    _rerun(api, prepared.claim_id)
    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"
