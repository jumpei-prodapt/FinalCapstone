"""An undeclared document that reads as hospital paperwork is a medical report (ADR-181),
and hospital identifiers are tokens on every page the app keeps."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from app.db import Database
from app.intake import readers
from app.models import AuditEvent, DocumentPage
from tests.support import access, documents
from tests.support.access import MEDICAL_MARKER
from tests.support.api import Api
from tests.support.llm import FakeEmbedder, FakeLLM

UHID = "UHID451234567"
IP = "IP/2026/12345"
MLC = "MLC/123/26"
REG = "ZQMC/12345"


def _detections(db: Database, document_id: str) -> list[tuple[str, str | None]]:
    with db.session() as session:
        rows = session.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "document.medical_detected",
                AuditEvent.target_id == document_id,
            )
        )
        return [(row.action, row.reason) for row in rows]


def test_an_undeclared_discharge_summary_is_stored_as_a_medical_report(
    api: Api, db: Database
) -> None:
    access.sign_in_extra_users(api, db)
    claim_id = api.submitted_claim_id()

    response = access.upload_document(api, claim_id, access.medical_pdf(), document_kind=None)

    assert response.status_code == 201, response.status_code
    document_id = response.json()["document_id"]
    assert response.json()["kind"] == "medical_report"
    assert _detections(db, document_id) == [("document.medical_detected", "strong_signal")]
    adjuster = api.call("adj_a", "GET", f"/documents/{document_id}")
    assert (adjuster.status_code, adjuster.json()) == (403, {"detail": "medical_restricted"})
    injury = api.call("injury", "GET", f"/documents/{document_id}")
    assert injury.status_code == 200 and MEDICAL_MARKER in injury.json()["text"]
    assert access.leaks([], access.audit_texts(db)) == [], "the audit holds codes only"


def test_a_detected_report_never_reaches_the_model_the_embedder_or_search(
    api: Api, db: Database, fake_llm: FakeLLM, fake_embedder: FakeEmbedder
) -> None:
    claims = access.two_claims(api, db)
    claim_id = claims.a.claim_id
    report = access.upload_document(api, claim_id, access.medical_pdf(), document_kind=None)
    report_id = report.json()["document_id"]

    api.extracted(claim_id)
    query = "Advised rest for three weeks after the hospital discharge"
    found = api.search(claim_id, query)

    prompts = " ".join(text for _where, text in fake_llm.prompts())
    embedded = " ".join(t for t in fake_embedder.texts() if t != query)
    assert "Workshop job card" in prompts, "control: the plain scan was sent for extraction"
    assert MEDICAL_MARKER not in prompts and MEDICAL_MARKER not in embedded
    assert found.status_code == 200, found.text
    assert report_id not in {hit["document_id"] for hit in found.json()["results"]}


def test_a_plain_scan_is_not_detected(api: Api, db: Database) -> None:
    claim_id = api.submitted_claim_id()
    pdf = documents.pdf_with_text(["REPAIR ESTIMATE", "rear bumper assembly: Rs 48,000"])

    response = access.upload_document(api, claim_id, pdf, document_kind=None)

    assert response.status_code == 201, response.status_code
    assert response.json()["kind"] == "document"
    assert _detections(db, response.json()["document_id"]) == []


def test_hospital_identifiers_are_tokens_in_the_kept_text(api: Api, db: Database) -> None:
    access.sign_in_extra_users(api, db)
    claim_id = api.submitted_claim_id()
    pdf = documents.pdf_with_text(
        [
            "CITY HOSPITAL (fictional)",
            "MEDICO-LEGAL CERTIFICATE",
            f"MLC No.: {MLC}",
            f"UHID: {UHID}   IP No.: {IP}",
            "Dr. Arjun Rao",
            f"Reg. No. {REG}",
        ]
    )

    response = access.upload_document(api, claim_id, pdf)
    text = api.call("injury", "GET", f"/documents/{response.json()['document_id']}").json()["text"]

    for value in (UHID, IP, MLC, REG):
        assert value not in text
    for prefix in ("tok_uhid_", "tok_ipno_", "tok_mlc_", "tok_mreg_"):
        assert prefix in text, prefix


def test_a_page_read_later_that_shows_hospital_paperwork_stays_withheld(
    api: Api, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stored as a plain scan while its second page was unread; the resend that reads it
    as hospital paperwork fills nothing in and is audited (ADR-181, no change of kind)."""
    claim_id = api.submitted_claim_id()
    pdf = documents.pdf_with_text(["Workshop job card, page 1"])
    readings = iter(
        [
            readers.Reading(
                [
                    readers.PageText("Workshop job card, page 1", readers.OcrStatus.DONE),
                    readers.PageText(None, readers.OcrStatus.PENDING),
                ]
            ),
            readers.Reading(
                [
                    readers.PageText("Workshop job card, page 1", readers.OcrStatus.DONE),
                    readers.PageText("DISCHARGE SUMMARY", readers.OcrStatus.DONE),
                ]
            ),
        ]
    )

    def read(*_args: Any, **_kwargs: Any) -> readers.Reading:
        return next(readings)

    monkeypatch.setattr(readers, "read", read)
    first = access.upload_document(api, claim_id, pdf, document_kind=None)
    again = access.upload_document(api, claim_id, pdf, document_kind=None)

    assert first.status_code == 201 and again.status_code == 200
    document_id = first.json()["document_id"]
    assert again.json()["document_id"] == document_id
    assert again.json()["kind"] == "document"
    with db.session() as session:
        pages = session.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_no)
        ).all()
        assert [p.text_tokenised is None for p in pages] == [False, True]
    assert _detections(db, document_id) == [("document.medical_detected", "detected_on_refresh")]
