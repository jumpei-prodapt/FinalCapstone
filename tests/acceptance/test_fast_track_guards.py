"""Fast-track guards (ADR-154): an attached document nobody has read keeps a claim off
fast_track (W112).

A document whose pages were not all read (OCR `pending`, `partial` or `failed`) gives
standard_review with `document_unread`, citing the document and its OCR status, even
after every stage is run again over the pages that have text (evidence/failure-sims.md
section 2). Each of these alone, on a claim that is otherwise clear, is enough. Once the
document is read and the stages rerun, the claim can fast-track again. Never a rejection.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from app.db import Database
from app.intake import readers
from app.models import Document
from tests.support import documents
from tests.support.api import Api
from tests.support.llm import FakeLLM
from tests.support.recommendation import codes, evidence, prepared_claim, recommended


def _scan() -> bytes:
    return documents.scanned_text_page(
        ["REPAIR ESTIMATE", "Rear bumper replace Rs 42000", "Total Rs 42000"]
    )


def _unread_scan(api: Api, monkeypatch: pytest.MonkeyPatch, claim_id: str) -> dict[str, Any]:
    """A scan uploaded while Tesseract is missing: attached, its pages `pending`."""
    with monkeypatch.context() as patched:
        patched.setattr(readers, "tesseract_path", lambda: None)
        scan = api.uploaded("document", "scan.pdf", _scan(), documents.PDF, claim_id)
    assert scan["claim_id"] == claim_id and scan["ocr_status"] == "pending", scan
    return scan


def _rerun(api: Api, claim_id: str) -> None:
    """The adjuster runs extraction, coverage and the fraud check again (the scan made
    them stale); each completes over the pages that have text."""
    for response in (
        api.extract(claim_id),
        api.assess_coverage(claim_id),
        api.fraud_check(claim_id),
    ):
        assert response.status_code == 200, response.status_code


@pytest.mark.req("RECOMMEND-UNREAD-DOCUMENT-NOT-FAST-TRACK")
@pytest.mark.req("RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR")
@pytest.mark.parametrize("status", ["pending", "partial", "failed"])
def test_one_unread_document_alone_keeps_a_clear_claim_off_fast_track(
    api: Api,
    app: FastAPI,
    db: Database,
    fake_llm: FakeLLM,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
) -> None:
    """The measured case of failure-sims §2 (pending), and a scan read in part or not at
    all: before ADR-154 the claim was fast_track again after the reruns."""
    prepared = prepared_claim(api, app, fake_llm)
    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"
    scan = _unread_scan(api, monkeypatch, prepared.claim_id)
    if status != "pending":
        with db.session() as session:
            session.execute(
                update(Document)
                .where(Document.document_id == scan["document_id"])
                .values(ocr_status=status)
            )
    _rerun(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"document_unread"}, body["reasons"]
    (reason,) = body["reasons"]
    assert reason["stage"] == "documents"
    assert evidence(body, "document_unread", "document") == [
        {"type": "document", "id": scan["document_id"], "ocr_status": status}
    ]
    assert set(body["stages"].values()) == {"completed"}, "the stages alone look clear"
    assert api.document(scan["document_id"])["text"] is None, "nothing is made up"


@pytest.mark.req("RECOMMEND-UNREAD-DOCUMENT-NOT-FAST-TRACK")
def test_once_the_scan_is_read_and_the_stages_rerun_it_can_fast_track_again(
    api: Api, app: FastAPI, fake_llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reason goes away only by reading the document: the same file sent again with
    Tesseract back fills in the stored document (failure-sims §2), then the stages rerun."""
    assert readers.tesseract_path() is not None, "Tesseract is needed for this test"
    prepared = prepared_claim(api, app, fake_llm)
    scan = _unread_scan(api, monkeypatch, prepared.claim_id)
    response = api.upload("document", "scan.pdf", _scan(), documents.PDF, prepared.claim_id)
    assert response.status_code == 200, response.status_code
    resent = response.json()
    assert resent["document_id"] == scan["document_id"] and resent["ocr_status"] == "done"
    _rerun(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert "document_unread" not in codes(body), body["reasons"]
    assert body["recommendation"] == "fast_track", body["reasons"]
