"""OCR with the real local Tesseract (ADR-027): a scan with no text layer is read.

Tesseract must be installed (brew install tesseract; apt-get install tesseract-ocr in CI).
Without it this test fails with that message: it is not skipped, because a scan that
cannot be read would otherwise go unnoticed.
"""

from __future__ import annotations

from pathlib import Path

from cryptography.fernet import Fernet
from pypdf import PdfReader

from app.config import Settings
from app.db import Database
from app.domain import IntakeKind, OcrStatus
from app.intake import readers
from app.models import Document, DocumentOriginal
from tests.support.api import Api
from tests.support.forms import cl_30418_form

SCAN = Path(__file__).resolve().parents[1] / "fixtures/synthetic/claims/CL-30418/scan.pdf"


def _require_tesseract() -> None:
    assert readers.tesseract_path() is not None, (
        "Tesseract is not installed, so scans cannot be read: "
        "brew install tesseract (macOS) or apt-get install tesseract-ocr (CI)"
    )


def test_the_fixture_scan_has_no_text_layer() -> None:
    """Positive control: the text below can only have come from OCR."""
    layer = "".join(page.extract_text() or "" for page in PdfReader(SCAN).pages)
    assert layer.strip() == ""


def test_tesseract_reads_the_scanned_claim_pdf() -> None:
    _require_tesseract()

    reading = readers.read(IntakeKind.DOCUMENT, SCAN.read_bytes())

    assert reading.ocr_status is OcrStatus.DONE
    text = "\n".join(page.text or "" for page in reading.pages)
    for phrase in ("MOTOR CLAIM FORM", "REPAIR ESTIMATE", "rear bumper", "CL-30418"):
        assert phrase in text, f"OCR text should contain {phrase!r}"


def test_a_scan_sent_without_a_claim_id_is_linked_by_its_ocr_text(
    api: Api, db: Database, settings: Settings
) -> None:
    """ADR-027 follow-up: the scan names policy, registration and date of loss; OCR finds
    them and intake links the scan to the claim with no claim id given."""
    _require_tesseract()

    claim_id = api.submitted_claim_id(cl_30418_form())

    response = api.upload("document", "scan.pdf", SCAN.read_bytes(), "application/pdf")

    assert response.status_code == 201, response.status_code
    body = response.json()
    assert (body["claim_id"], body["link"], body["ocr_status"]) == (claim_id, "attached", "done")
    with db.session() as session:
        document = session.get(Document, body["document_id"])
        assert document is not None
        original = session.get(DocumentOriginal, document.storage_ref)
        assert original is not None
        assert Fernet(settings.document_key.encode()).decrypt(original.ciphertext) == (
            SCAN.read_bytes()
        )
