"""The file parsers log nothing that quotes an upload (review finding F01, red line 1).

pypdf logs the dictionary keys it repairs in a broken PDF, and Pillow logs chunk data at
debug level: clear text from the file that would bypass app.observability. Every record
the root logger sees during the uploads below is scanned for canaries. A positive control
shows the broken PDF really does make pypdf log a canary when its logger is not cut off.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator

import pytest
from PIL import Image, PngImagePlugin

from app.domain import IntakeKind
from app.intake import readers
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary

SCANNER = LeakScanner.from_file()


def _broken_pdf() -> bytes:
    """A PDF whose page dictionary repeats a key named after a PAN: pypdf repairs it in
    non-strict mode and logs the key."""
    pan = canary("personal.pan")
    good = documents.pdf_with_text(["Rear bumper damaged"])
    return good.replace(b"/Type /Page /Parent", f"/{pan} 1 /{pan} 2 /Type /Page /Parent".encode())


def _truncated_pdf() -> bytes:
    pdf = documents.pdf_with_text([f"Policy {canary('policy.number')}"])
    return pdf[: pdf.index(b"xref")]  # no cross-reference table: pypdf rebuilds it


def _png_with_text(grey: int = 200) -> bytes:
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", f"owner {canary('personal.name')} {canary('vehicle.plate')}")
    buffer = io.BytesIO()
    Image.new("L", (64, 48), grey).save(buffer, "PNG", pnginfo=info)
    return buffer.getvalue()


def _jpeg_with_comment() -> bytes:
    return documents.damage_photo(1, comment=f"plate {canary('vehicle.plate')}")


@pytest.fixture
def unsilenced_pypdf() -> Iterator[None]:
    logger = logging.getLogger("pypdf")
    saved = (logger.level, logger.propagate)
    logger.setLevel(logging.NOTSET)
    logger.propagate = True
    yield
    logger.setLevel(saved[0])
    logger.propagate = saved[1]


def test_positive_control_pypdf_logs_the_broken_key_when_not_cut_off(
    log_capture: LogCapture, unsilenced_pypdf: None
) -> None:
    readers.read(IntakeKind.DOCUMENT, _broken_pdf())
    found = {hit.data_class for hit in SCANNER.scan_many(log_capture.texts())}
    assert "personal.pan" in found


def test_uploads_of_broken_and_annotated_files_log_no_sensitive_value(
    api: Api, log_capture: LogCapture
) -> None:
    claim_id = api.submitted_claim_id()
    uploads = [
        ("document", _broken_pdf(), documents.PDF),
        ("document", _truncated_pdf(), documents.PDF),
        ("document", _png_with_text(), "image/png"),
        ("photo", _png_with_text(90), "image/png"),
        ("photo", _jpeg_with_comment(), documents.JPEG),
    ]
    for kind, content, content_type in uploads:
        response = api.upload(kind, "upload.bin", content, content_type, claim_id)
        assert response.status_code in (201, 422), (kind, response.status_code)

    assert len(log_capture.records) > 0, "the uploads were logged at all"
    hits = SCANNER.scan_many(log_capture.texts() + api.responses)
    assert hits == [], "\n".join(map(str, hits))
