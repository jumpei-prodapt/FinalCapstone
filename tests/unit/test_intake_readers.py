"""Intake readers, date matching and the photo hash, without a database."""

from __future__ import annotations

import io
import itertools
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from app.domain import IntakeKind, OcrStatus
from app.intake import linking, photos, readers
from tests.support import documents


def test_email_text_is_subject_and_decoded_body_without_the_sender() -> None:
    raw = documents.eml("Accident on 1 December 2026", "The rear bumper is damaged.", "a@b.example")
    text = readers.email_text(raw)
    assert text.startswith("Accident on 1 December 2026")
    assert "rear bumper" in text
    assert "a@b.example" not in text


def test_an_email_without_headers_is_read_as_text() -> None:
    assert readers.email_text(b"just a pasted note") == "just a pasted note"


def test_a_pdf_with_a_text_layer_is_read_without_ocr() -> None:
    reading = readers.read(IntakeKind.DOCUMENT, documents.pdf_with_text(["Rear bumper: Rs 42,000"]))
    assert [page.ocr_status for page in reading.pages] == [OcrStatus.DONE]
    assert "Rear bumper" in (reading.pages[0].text or "")


def test_without_tesseract_a_scan_waits_instead_of_failing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(readers, "tesseract_path", lambda: None)
    reading = readers.read(IntakeKind.DOCUMENT, documents.scanned_estimate())
    assert reading.ocr_status is OcrStatus.PENDING
    assert all(page.text is None for page in reading.pages)


@pytest.mark.parametrize(
    ("kind", "content"),
    [
        (IntakeKind.PHOTO, b"%PDF-1.4 not a photo"),
        (IntakeKind.DOCUMENT, b"MZ an executable"),
        (IntakeKind.PHOTO, b""),
    ],
)
def test_files_that_do_not_match_their_kind_are_refused(kind: IntakeKind, content: bytes) -> None:
    with pytest.raises(readers.UnsupportedFile):
        readers.read(kind, content)


@pytest.mark.parametrize(
    "text",
    ["on 1 December 2026", "the 1st of December 2026", "loss: 01/12/2026", "loss 01-12-2026"],
)
def test_the_contract_date_forms_are_found(text: str) -> None:
    assert date(2026, 12, 1) in linking.dates_in(text)


def test_impossible_dates_are_ignored_not_guessed() -> None:
    assert linking.dates_in("31/02/2026 and 13/13/2026 and 32 December 2026") == set()


def test_a_resaved_photo_has_the_same_hash_and_another_photo_does_not() -> None:
    original = photos.perceptual_hash(documents.damage_photo(1))
    resaved = photos.perceptual_hash(documents.damage_photo(1, quality_step=16, comment="x"))
    other = photos.perceptual_hash(documents.damage_photo(2))
    assert photos.same_picture(original, resaved)
    assert not photos.same_picture(original, other)


def test_a_resized_and_recompressed_photo_is_the_same_picture() -> None:
    picture = Image.open(io.BytesIO(documents.damage_photo(3))).convert("RGB")
    smaller = io.BytesIO()
    picture.resize((128, 96)).save(smaller, "JPEG", quality=40)
    assert photos.same_picture(
        photos.perceptual_hash(documents.damage_photo(3)),
        photos.perceptual_hash(smaller.getvalue()),
    )


FIXTURE_CLAIMS = Path(__file__).resolve().parents[1] / "fixtures/synthetic/claims"
# The photo-reuse scenario in the fixtures: CL-30431 and CL-30502 reuse CL-30418's photos.
REUSE_CLAIMS = {"CL-30418", "CL-30431", "CL-30502"}


def test_the_threshold_separates_reused_from_different_fixture_photos() -> None:
    """ADR-035 evidence: on the committed (real) photos, re-used pictures are within the
    threshold and every other pair is far outside it."""
    hashes = {
        path.relative_to(FIXTURE_CLAIMS).as_posix(): photos.perceptual_hash(path.read_bytes())
        for path in sorted(FIXTURE_CLAIMS.glob("*/photo_*.jpg"))
    }
    assert len(hashes) >= 10
    close, far = [], []
    for (a, ha), (b, hb) in itertools.combinations(hashes.items(), 2):
        (close if photos.same_picture(ha, hb) else far).append((a, b, photos.distance(ha, hb)))
    assert close, "the fixtures hold re-used photos"
    assert all({a.split("/")[0], b.split("/")[0]} <= REUSE_CLAIMS for a, b, _ in close)
    assert min(d for _, _, d in far) > 3 * photos.SAME_PICTURE_MAX_DISTANCE


def test_a_pasted_note_with_header_like_lines_stays_text() -> None:
    """Review F16: "Policy:" and "Date:" lines are content, not mail headers."""
    note = b"Policy: P-1\nVehicle: V-2\nDate: 01/12/2026\n\nLoss details here"
    for content_type in ("text/plain", "application/octet-stream", None):
        text = readers.read(IntakeKind.EMAIL, note, content_type).pages[0].text or ""
        assert text.startswith("Policy: P-1") and "01/12/2026" in text


def test_an_eml_sent_as_octet_stream_is_still_decoded() -> None:
    raw = documents.eml("Accident", "The rear bumper is damaged.", "a@b.example")
    text = readers.read(IntakeKind.EMAIL, raw, "application/octet-stream").pages[0].text
    assert text is not None and "rear bumper" in text and "a@b.example" not in text


def test_a_text_layer_of_digits_only_is_kept() -> None:
    """Review F17: a page saying only the date has text; it is not sent to OCR."""
    page = readers.read(IntakeKind.DOCUMENT, documents.pdf_with_text(["01/12/2026"])).pages[0]
    assert (page.ocr_status, page.text) == (OcrStatus.DONE, "01/12/2026")


def test_html_mail_keeps_visible_text_only() -> None:
    assert readers._strip_html("<style>p{color:red}</style><p>Rear bumper</p>") == "Rear bumper"


def test_upper_case_word_dates_are_found() -> None:
    assert date(2026, 12, 1) in linking.dates_in("DATE OF LOSS: 1ST OF DECEMBER 2026")
