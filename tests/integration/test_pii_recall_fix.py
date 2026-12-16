"""ADR-138 and ADR-139 through the API, with the real local Tesseract.

- A scan's page records Tesseract's confidence, and a fact read from a poor page goes to
  a person while the same fact from a clean page does not (ADR-041, ADR-139, W198).
- A claim's own plate, misread in an email, is stored as the claim's plate token
  (ADR-138, W195).

Tesseract must be installed (CI installs it), as for tests/integration/test_intake_ocr.py.
Sensitive values are the canaries.
"""

from __future__ import annotations

import io
import random
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from sqlalchemy import select

from app.db import Database
from app.domain import IntakeKind
from app.extraction import OCR_REVIEW_THRESHOLD
from app.intake import readers
from app.models import Claim, DocumentPage
from app.privacy.misreads import fold_text
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.llm import FakeLLM, LLMCall

LINES = [
    "GARAGE ESTIMATE",
    "Date of loss: 01/12/2026",
    "Rear bumper replacement: Rs 42,000",
    "Labour: Rs 3,500",
    "Total: Rs 45,500",
]


def _poor_scan() -> bytes:
    """The page of documents.scanned_text_page, scanned badly: low resolution, blur,
    speckle noise and heavy JPEG. Tesseract still reads words, with low confidence."""
    width, height = 1240, 1754
    page = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=40)
    for number, line in enumerate(LINES):
        draw.text((100, 150 + 80 * number), line, fill=0, font=font)
    small = page.resize((int(width * 0.3), int(height * 0.3)))
    page = small.resize((width, height)).filter(ImageFilter.GaussianBlur(1.5))
    rng = random.Random(3)  # noqa: S311 - repeatable test image
    pixels = page.load()
    assert pixels is not None
    for _ in range(int(width * height * 0.05)):
        pixels[rng.randrange(width), rng.randrange(height)] = rng.choice((0, 255))
    out = io.BytesIO()
    page.save(out, "JPEG", quality=60)
    return documents.scanned_pdf(out.getvalue(), width=width, height=height)


def _require_tesseract() -> None:
    assert readers.tesseract_path() is not None, (
        "Tesseract is not installed: brew install tesseract or apt-get install tesseract-ocr"
    )


def test_a_scanned_page_records_its_ocr_confidence() -> None:
    _require_tesseract()

    clean = readers.read(IntakeKind.DOCUMENT, documents.scanned_text_page(LINES)).pages
    poor = readers.read(IntakeKind.DOCUMENT, _poor_scan()).pages

    assert clean[0].ocr_confidence is not None and clean[0].ocr_confidence >= 0.9
    assert poor[0].text and poor[0].ocr_confidence is not None
    assert poor[0].ocr_confidence < OCR_REVIEW_THRESHOLD


def _reply(call: LLMCall) -> dict[str, Any]:
    return {
        "facts": [{"field": "estimate_amount", "value": "45500.00", "confidence": 0.95, "page": 1}]
    }


def test_a_fact_from_a_poor_page_goes_to_a_person_and_from_a_clean_page_does_not(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    _require_tesseract()
    claim_id = api.submitted_claim_id(cl_30418_form())
    poor = api.uploaded("document", "poor.pdf", _poor_scan(), documents.PDF, claim_id)
    clean = api.uploaded(
        "document", "clean.pdf", documents.scanned_text_page(LINES), documents.PDF, claim_id
    )
    with db.session() as session:
        stored = {
            row.document_id: row.ocr_confidence
            for row in session.scalars(
                select(DocumentPage).where(
                    DocumentPage.document_id.in_([poor["document_id"], clean["document_id"]])
                )
            )
        }
    assert stored[poor["document_id"]] < OCR_REVIEW_THRESHOLD <= stored[clean["document_id"]]

    fake_llm.respond("extraction", _reply)
    api.extracted(claim_id)

    review = {f["document_id"]: f["needs_review"] for f in api.facts(claim_id)}
    assert review[poor["document_id"]] is True  # the model was sure; the page was not
    assert review[clean["document_id"]] is False


def test_a_misread_plate_of_the_claim_is_stored_as_the_claims_plate_token(
    api: Api, db: Database
) -> None:
    plate = canary("vehicle.plate")
    swap = {"0": "O", "1": "I", "5": "S", "8": "B"}
    i = next(k for k, c in enumerate(plate) if c in swap)
    misread = plate[:i] + swap[plate[i]] + plate[i + 1 :]
    claim_id = api.submitted_claim_id(cl_30418_form())
    email = (
        "From: claimant@example.com\r\nTo: claims@example.com\r\nSubject: claim\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        f"The car {misread} is at the garage.\r\n"
    ).encode()

    stored = api.uploaded("email", "plate.eml", email, documents.EML, claim_id)

    with db.session() as session:
        claim = session.get(Claim, claim_id)
        assert claim is not None
        page = session.scalars(
            select(DocumentPage).where(DocumentPage.document_id == stored["document_id"])
        ).one()
        assert page.text_tokenised is not None
        assert claim.vehicle_reg in page.text_tokenised
        assert fold_text(misread) not in fold_text(page.text_tokenised)
