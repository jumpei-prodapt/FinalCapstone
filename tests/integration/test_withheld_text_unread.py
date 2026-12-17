"""A document whose text intake withheld counts as unread (ADR-167, W327).

When a page cannot be tokenised, intake keeps no page text (fail closed, review F06). Before
ADR-167 the document's OCR status stayed `not_required` or `done`, so the recommendation
counted it as read and a clear claim stayed `fast_track` with evidence nobody had read
(reproduced on main 2ff25a9, 2026-12-17). Now "withheld" is derived from the stored pages
(not a photo, a page read with no text): the document shows the warning `text_withheld`,
intake audits it without any text, and the recommendation gives standard_review with
`document_unread`. A photo, or a document whose text was kept,
changes nothing. Never a rejection.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from app.db import Database
from app.intake import free_text
from app.models import AuditEvent, DocumentPage
from tests.support import documents
from tests.support.api import Api
from tests.support.llm import FakeLLM
from tests.support.recommendation import codes, evidence, prepared_claim, recommended

# One zero-width space (U+200B) is enough to make a page fail tokenisation.
WITHHELD_NOTE = "Police note:​ the driver was not licensed at the time."
READABLE_NOTE = "Police note: the driver was licensed at the time."


def _rerun(api: Api, claim_id: str) -> None:
    for response in (
        api.extract(claim_id),
        api.assess_coverage(claim_id),
        api.fraud_check(claim_id),
    ):
        assert response.status_code == 200, response.status_code


def _audit(db: Database, document_id: str, action: str) -> list[AuditEvent]:
    with db.session() as session:
        return list(
            session.scalars(
                select(AuditEvent).where(
                    AuditEvent.target_id == document_id, AuditEvent.action == action
                )
            )
        )


def _withheld(api: Api, claim_id: str, text: str = WITHHELD_NOTE) -> dict[str, Any]:
    raw = documents.transcript(text)
    return api.uploaded("transcript", "police.txt", raw, "text/plain", claim_id)


def test_a_withheld_transcript_keeps_a_clear_claim_off_fast_track(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"

    upload = _withheld(api, prepared.claim_id)

    assert upload["link"] == "attached", upload
    assert upload["warnings"] == [{"code": "text_withheld", "claim_id": None}], upload
    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)
    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"document_unread"}, body["reasons"]
    assert evidence(body, "document_unread", "document") == [
        {
            "type": "document",
            "id": upload["document_id"],
            "ocr_status": upload["ocr_status"],
            "text": "withheld",
        }
    ]
    assert api.document(upload["document_id"])["text"] is None, "nothing is made up"


def test_the_withheld_text_is_audited_with_codes_only(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    upload = _withheld(api, prepared.claim_id)

    (row,) = _audit(db, upload["document_id"], "document.text_withheld")
    assert row.claim_id == prepared.claim_id
    assert row.reason == "text_withheld"
    dumped = repr({c.name: getattr(row, c.name) for c in AuditEvent.__table__.columns})
    assert "licensed" not in dumped and "Police" not in dumped, "no text in the audit row"


def test_a_resend_that_now_tokenises_clears_the_warning_and_can_fast_track(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same bytes withheld once (the recogniser failing) and read on a resend: the
    stored document gets its text, the warning goes, and the stages rerun clear."""
    prepared = prepared_claim(api, app, fake_llm)
    with monkeypatch.context() as patched:
        patched.setattr(free_text, "tokenise", lambda *args, **kwargs: None)
        first = _withheld(api, prepared.claim_id, READABLE_NOTE)
    assert first["warnings"] == [{"code": "text_withheld", "claim_id": None}], first

    response = api.upload(
        "transcript",
        "police.txt",
        documents.transcript(READABLE_NOTE),
        "text/plain",
        prepared.claim_id,
    )
    assert response.status_code == 200, response.status_code
    resent = response.json()
    assert resent["document_id"] == first["document_id"]
    assert resent["warnings"] == [], resent
    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)
    assert "document_unread" not in codes(body), body["reasons"]
    assert body["recommendation"] == "fast_track", body["reasons"]


def test_a_readable_transcript_still_fast_tracks(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    upload = _withheld(api, prepared.claim_id, READABLE_NOTE)

    assert upload["warnings"] == [], upload
    assert _audit(db, upload["document_id"], "document.text_withheld") == []
    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)
    assert body["recommendation"] == "fast_track", body["reasons"]


def test_a_photo_without_text_is_not_withheld(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    """A photo has no text to withhold: no warning, no audit row, and it does not count as
    unread."""
    prepared = prepared_claim(api, app, fake_llm)
    body = recommended(api, prepared.claim_id)
    picture = api.document(prepared.photo_id)
    assert body["recommendation"] == "fast_track", body["reasons"]
    assert picture["text"] is None and picture["warnings"] == [], picture
    assert _audit(db, prepared.photo_id, "document.text_withheld") == []


def test_a_read_page_with_no_stored_text_counts_as_withheld(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    """The derivation, not the upload path: a document already stored before ADR-167 with a
    read page and no text is caught as well, with no backfill."""
    prepared = prepared_claim(api, app, fake_llm)
    upload = _withheld(api, prepared.claim_id, READABLE_NOTE)
    with db.session() as session:
        session.execute(
            update(DocumentPage)
            .where(DocumentPage.document_id == upload["document_id"])
            .values(ocr_status="done", text_tokenised=None)
        )

    assert api.document(upload["document_id"])["warnings"] == [
        {"code": "text_withheld", "claim_id": None}
    ]
    body = recommended(api, prepared.claim_id)
    assert body["recommendation"] == "standard_review", body["reasons"]
    assert [item["id"] for item in evidence(body, "document_unread", "document")] == [
        upload["document_id"]
    ]


def test_a_blank_transcript_counts_as_unread(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    """Blank text says nothing either: counted as withheld, the safe direction (ADR-167)."""
    prepared = prepared_claim(api, app, fake_llm)
    upload = _withheld(api, prepared.claim_id, " \n\n ")

    assert upload["warnings"] == [{"code": "text_withheld", "claim_id": None}], upload
    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)
    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"document_unread"}, body["reasons"]
