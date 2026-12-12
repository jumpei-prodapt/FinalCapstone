"""Regression tests for the second review of the intake change (Codex, agy).

Each test names the finding it pins (R01 and on).
"""

from __future__ import annotations

from typing import Any

import pypdf.filters
import pytest
from pydantic import ValidationError
from pypdf import _configuration
from sqlalchemy.exc import IntegrityError

from app import claims
from app.intake import documents as intake_documents
from app.intake import free_text, readers
from app.schemas import ClaimForm
from tests.support import documents
from tests.support.api import Api, new_key
from tests.support.forms import cl_30418_form

_DEFAULT_PDF_CONFIGURATION = _configuration.CURRENT_CONFIGURATION.get()


def _pdf_with_a_jbig2_image() -> bytes:
    """A short text layer and one JBIG2 image, so the page goes to OCR."""
    return documents._pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 6 0 R >> /XObject << /Im1 4 0 R >> >> "
            b"/Contents 5 0 R >>",
            documents._stream(
                "/Type /XObject /Subtype /Image /Width 8 /Height 8 "
                "/ColorSpace /DeviceGray /BitsPerComponent 1 /Filter /JBIG2Decode",
                b"\x97JB2\r\n\x1a\n" + b"\x00" * 32,
            ),
            documents._stream(
                "", b"BT /F1 11 Tf 50 800 Td (Scan) Tj ET q 100 0 0 100 0 0 cm /Im1 Do Q"
            ),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]
    )


# --- R01: pypdf's JBIG2 decoder writes the image to a temporary directory ---


def test_a_jbig2_scan_is_never_written_to_a_temporary_directory(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert readers.tesseract_path() is not None, "Tesseract is needed: brew install tesseract"
    claim_id = api.submitted_claim_id()
    real_get = pypdf.filters.get_configuration
    temp_dirs: list[str] = []

    def as_if_jbig2dec_were_installed() -> Any:
        current = real_get()
        if current is _DEFAULT_PDF_CONFIGURATION:  # nobody overrode the default
            return _configuration.Configuration(jbig2dec_binary="/nonexistent/jbig2dec")
        return current

    class RecordingTemporaryDirectory:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            temp_dirs.append("created")
            raise OSError("no temporary directory in this test")

    monkeypatch.setattr(pypdf.filters, "get_configuration", as_if_jbig2dec_were_installed)
    monkeypatch.setattr(pypdf.filters, "TemporaryDirectory", RecordingTemporaryDirectory)

    response = api.upload(
        "document", "scan.pdf", _pdf_with_a_jbig2_image(), documents.PDF, claim_id
    )

    assert temp_dirs == []
    assert response.status_code == 201, response.status_code
    # The image could not be read, so the page did not read: a short text layer is not
    # passed off as the page (second review of R09).
    assert response.json()["ocr_status"] == "failed"
    assert api.document(response.json()["document_id"])["text"] is None


# --- R02, R11, R12, R03: the multipart body ---


def _post_raw(api: Api, body: bytes, boundary: str) -> Any:
    return api.client.post(
        "/intake/documents",
        content=body,
        headers={
            "Authorization": f"Bearer {api.tokens['intake']}",
            "Idempotency-Key": new_key("raw"),
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )


def _part(boundary: str, name: str, data: bytes, filename: str | None = None) -> bytes:
    disposition = f'form-data; name="{name}"'
    if filename is not None:
        disposition += f'; filename="{filename}"'
    return f"--{boundary}\r\nContent-Disposition: {disposition}\r\n\r\n".encode() + data + b"\r\n"


def test_a_body_cut_off_before_the_closing_boundary_is_refused(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    b = "xYz"
    body = (
        _part(b, "kind", b"transcript")
        + _part(b, "claim_id", claim_id.encode())
        + f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'.encode()
        + b"Caller: the rear bumper is"  # no closing boundary
    )
    response = _post_raw(api, body, b)

    assert response.status_code == 422
    assert api.documents_of(claim_id) == []


def test_a_closing_boundary_followed_by_more_body_is_refused(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    b = "xYz"
    body = (
        _part(b, "kind", b"transcript")
        + _part(b, "claim_id", claim_id.encode())
        + _part(b, "file", b"first", "a.txt")[:-2]
        + f"\r\n--{b}--junk\r\nsecond\r\n--{b}--\r\n".encode()
    )
    response = _post_raw(api, body, b)

    assert response.status_code == 422
    assert response.json()["detail"] == "malformed_multipart"
    assert api.documents_of(claim_id) == []


def test_a_repeated_part_header_is_refused(api: Api) -> None:
    b = "xYz"
    body = (
        f"--{b}\r\n"
        'Content-Disposition: form-data; name="kind"; filename="k.txt"\r\n'
        'Content-Disposition: form-data; name="kind"\r\n\r\ntranscript\r\n'.encode()
        + _part(b, "file", b"Caller: hello", "a.txt")
        + f"--{b}--\r\n".encode()
    )
    response = _post_raw(api, body, b)
    assert response.status_code == 422
    assert response.json()["detail"] == "malformed_multipart"


def test_a_boundary_too_long_for_the_parser_is_422_not_500(api: Api) -> None:
    b = "b" * 257
    body = (
        _part(b, "kind", b"transcript") + _part(b, "file", b"hi", "a.txt") + f"--{b}--\r\n".encode()
    )
    assert _post_raw(api, body, b).status_code == 422


def test_the_kind_sent_as_a_file_part_is_refused(api: Api) -> None:
    b = "xYz"
    body = (
        _part(b, "kind", b"transcript", filename="kind.txt")
        + _part(b, "file", b"Caller: hello", "a.txt")
        + f"--{b}--\r\n".encode()
    )
    assert _post_raw(api, body, b).status_code == 422


def test_many_parts_are_refused(api: Api) -> None:
    b = "xYz"
    body = (
        _part(b, "kind", b"transcript")
        + _part(b, "file", b"Caller: hello", "a.txt")
        + b"".join(_part(b, f"extra{i}", b"x") for i in range(20))
        + f"--{b}--\r\n".encode()
    )
    response = _post_raw(api, body, b)
    assert response.status_code == 422
    assert response.json()["detail"] == "too_many_parts"


# --- R04: identifiers are counted as tokens count them ---


@pytest.mark.parametrize("value", ["X-١٢٣٤", "ABCD١٢٣٤"])
@pytest.mark.parametrize("field", ["policy_number", "vehicle_reg"])
def test_letters_and_digits_of_other_scripts_are_refused_in_an_identifier(
    field: str, value: str
) -> None:
    # Normalisation would drop them: "ABCD" plus any other-script digits would all match.
    with pytest.raises(ValidationError):
        ClaimForm.model_validate(cl_30418_form(**{field: value}))


# --- R05: a resend fills in text only when every page tokenises ---


def test_a_resend_keeps_text_withheld_unless_every_page_tokenises(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert readers.tesseract_path() is not None, "Tesseract is needed: brew install tesseract"
    claim_id = api.submitted_claim_id()
    with open("tests/fixtures/synthetic/claims/CL-30418/scan.pdf", "rb") as handle:
        scan = handle.read()
    monkeypatch.setattr(free_text, "_entry_point", lambda: None)  # I1 absent: withheld
    first = api.uploaded("document", "scan.pdf", scan, documents.PDF, claim_id)

    def page_two_fails(session: Any, tokenizer: Any, text: str, known: Any = None) -> str:
        if "REPAIR ESTIMATE" in text:
            raise RuntimeError("recogniser failed")
        return "tokenised page"

    monkeypatch.setattr(free_text, "_entry_point", lambda: page_two_fails)
    again = api.upload("document", "scan.pdf", scan, documents.PDF, claim_id)

    assert again.status_code == 200
    assert api.document(first["document_id"])["text"] is None


# --- R06: the same form for an incident under two keys at once ---


def test_a_racing_duplicate_form_under_another_key_answers_200_not_500(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api.submitted_claim_id()
    second = cl_30418_form(claim_id="CL-30500")
    assert api.submit_claim(second).status_code == 200  # the rival's form is stored
    real_store = intake_documents.store
    lost: list[bool] = []

    def store_that_loses_the_race(*args: Any, **kwargs: Any) -> Any:
        if not lost:
            lost.append(True)  # the rival committed between our check and our insert
            raise IntegrityError("insert", {}, Exception("uq_document_claim_fingerprint"))
        return real_store(*args, **kwargs)

    monkeypatch.setattr(intake_documents, "store", store_that_loses_the_race)
    response = api.submit_claim(second, key=new_key("other"))

    assert response.status_code == 200, response.status_code
    assert response.json()["claim_id"] == "CL-30418"
    assert [d["kind"] for d in api.documents_of("CL-30418")] == ["form"]


def test_a_form_that_loses_both_races_answers_200_not_500(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The incident's claim is filed by a rival between our check and our insert, and then
    # the same form under a third key stores its document before ours (review R06, second
    # path: the re-link after uq_claim_incident).
    real_submit, real_store = claims.submit, intake_documents.store
    lost: list[str] = []

    def submit_that_loses(db: Any, tokenizer: Any, form: Any, key: str, user: Any) -> Any:
        real_submit(db, tokenizer, ClaimForm.model_validate(cl_30418_form()), new_key("r"), user)
        lost.append("claim")
        raise IntegrityError("insert", {}, Exception("uq_claim_incident"))

    def store_that_loses(*args: Any, **kwargs: Any) -> Any:
        if lost == ["claim"]:
            lost.append("document")
            raise IntegrityError("insert", {}, Exception("uq_document_claim_fingerprint"))
        return real_store(*args, **kwargs)

    monkeypatch.setattr(claims, "submit", submit_that_loses)
    monkeypatch.setattr(intake_documents, "store", store_that_loses)
    response = api.submit_claim(cl_30418_form(claim_id="CL-30500"))

    assert lost == ["claim", "document"]
    assert response.status_code == 200, response.status_code
    assert response.json()["claim_id"] == "CL-30418"


# --- R18: a 409 for the same bytes under another kind tokenises nothing ---


def test_the_same_file_under_another_kind_is_refused_before_tokenising(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim_id = api.submitted_claim_id()
    text = documents.transcript("Caller: the rear bumper is dented")
    api.uploaded("transcript", "call.txt", text, documents.TEXT, claim_id)
    calls: list[str] = []

    def recording(*args: Any, **kwargs: Any) -> str | None:
        calls.append(kwargs.get("stage", ""))
        return None

    monkeypatch.setattr(free_text, "tokenise", recording)
    response = api.upload("email", "call.txt", text, documents.TEXT, claim_id)

    assert response.status_code == 409
    assert calls == []


# --- R19: an unclosed <head> does not hide the body ---


def test_an_unclosed_html_head_does_not_hide_the_body() -> None:
    raw = (
        b"From: a@example.com\r\nTo: claims@insurer.example\r\nSubject: Claim\r\n"
        b"MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
        b"<html><head><title>x</title><body><p>Rear bumper dented</p></body></html>\r\n"
    )
    reading = readers.read(readers.IntakeKind.EMAIL, raw, documents.EML)
    assert "Rear bumper dented" in (reading.pages[0].text or "")
