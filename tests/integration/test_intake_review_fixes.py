"""Regression tests for the independent review of the intake change (Codex, agy).

Each test names the finding it pins. Races are made deterministic by doing the competing
request inside the first one, at the moment the race would happen.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from typing import Any

import pytest
from PIL import Image
from sqlalchemy.exc import IntegrityError

from app import claims
from app.config import Settings
from app.intake import documents as intake_documents
from app.intake import free_text, readers
from tests.support import documents
from tests.support import free_text as texts
from tests.support.api import Api, new_key
from tests.support.forms import cl_30418_form

SCAN_PDF = "tests/fixtures/synthetic/claims/CL-30418/scan.pdf"
_STAND_IN = (
    ("policy.number", re.compile(r"\bPOL-[A-Z0-9-]+\d\b")),
    ("vehicle.plate", re.compile(r"\b[A-Z]{2} ?\d{1,2} ?[A-Z]{1,3} ?\d{4}\b")),
)


def _stand_in(fail_when: Callable[[str], bool] = lambda _text: False) -> Callable[..., str]:
    """Recognisers for the policy number and the registration only (patterns, no values)."""

    def tokenise(session: Any, tokenizer: Any, text: str, known: Any = None) -> str:
        if fail_when(text):
            raise RuntimeError("recogniser failed")
        for data_class, pattern in _STAND_IN:
            text = pattern.sub(lambda m, c=data_class: tokenizer.tokenise(session, c, m[0]), text)
        return text

    return tokenise


def _use(monkeypatch: pytest.MonkeyPatch, entry: Callable[..., str]) -> None:
    monkeypatch.setattr(free_text, "_entry_point", lambda: entry)


# --- F04: the same file under two keys at once ---


def test_a_racing_upload_of_the_same_file_answers_200_not_500(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim_id = api.submitted_claim_id()
    photo = documents.damage_photo(1)
    real_read, real_store = readers.read, intake_documents.store
    raced: dict[str, Any] = {}

    def read_while_a_rival_lands(*args: Any) -> Any:
        # Between our checks and our insert, another key stores the same file.
        if not raced:
            raced["started"] = True  # the rival's own read goes straight through
            raced["rival"] = api.uploaded("photo", "a.jpg", photo, documents.JPEG, claim_id)
        return real_read(*args)

    def store_that_loses_the_race(*args: Any, **kwargs: Any) -> Any:
        if "lost" not in raced and "rival" in raced:
            raced["lost"] = True  # as the insert does when the rival committed first
            raise IntegrityError("insert", {}, Exception("uq_document_claim_fingerprint"))
        return real_store(*args, **kwargs)

    monkeypatch.setattr(readers, "read", read_while_a_rival_lands)
    monkeypatch.setattr(intake_documents, "store", store_that_loses_the_race)
    response = api.upload("photo", "a.jpg", photo, documents.JPEG, claim_id)

    assert response.status_code == 200, response.status_code
    assert response.json()["document_id"] == raced["rival"]["document_id"]
    assert len(api.documents_of(claim_id)) == 1


# --- F03: two forms for the same incident at once ---


def test_a_racing_second_form_for_the_incident_is_linked_not_filed(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_submit = claims.submit
    rival = cl_30418_form()
    raced = {}

    def submit_after_a_rival(db: Any, tokenizer: Any, form: Any, key: str, user: Any) -> Any:
        if not raced:
            raced["done"] = True
            real_submit(db, tokenizer, type(form).model_validate(rival), new_key("r"), user)
        return real_submit(db, tokenizer, form, key, user)

    monkeypatch.setattr(claims, "submit", submit_after_a_rival)
    response = api.submit_claim(cl_30418_form(claim_id="CL-30500"))

    assert response.status_code == 200, response.status_code
    assert response.json() == {"claim_id": "CL-30418", "status": "received", "created": False}
    assert api.claim_ids() == ["CL-30418"]
    assert [d["kind"] for d in api.documents_of("CL-30418")] == ["form"]


# --- F06: one page fails tokenisation ---


def test_a_page_that_cannot_be_tokenised_withholds_the_whole_text_and_the_link(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert readers.tesseract_path() is not None, "Tesseract is needed: brew install tesseract"
    api.submitted_claim_id()
    # Page 1 (the claim form) names policy, plate and date; page 2 (the estimate) fails.
    _use(monkeypatch, _stand_in(fail_when=lambda text: "REPAIR ESTIMATE" in text))
    with open(SCAN_PDF, "rb") as handle:
        body = api.uploaded("document", "scan.pdf", handle.read(), documents.PDF)

    assert (body["claim_id"], body["link"]) == (None, "needs_review")
    assert api.document(body["document_id"])["text"] is None


# --- S1: after a content link, the claim's declared values are masked too ---


def test_a_content_linked_email_gets_the_claims_declared_tokens(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim_id = api.submitted_claim_id()
    phone_token = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["claimant"]["phone"]
    _use(monkeypatch, _stand_in())  # finds policy and plate, not the phone

    body = api.uploaded("email", "a.eml", texts.cl_30418_email(), documents.EML)

    assert (body["claim_id"], body["link"]) == (claim_id, "attached")
    assert phone_token in api.document(body["document_id"])["text"]


# --- F10: the document key must really differ from the vault key ---


def test_the_vault_key_spelled_differently_is_not_a_separate_document_key(
    settings: Settings,
) -> None:
    """Fernet uses the decoded bytes, so the same key with a trailing newline (which the
    base64 decoder ignores) must not pass as a separate key."""
    with pytest.raises(ValueError, match="document_key must differ"):
        _settings_with(settings, settings.vault_key)
    with pytest.raises(ValueError, match="document_key is not a valid Fernet key"):
        _settings_with(settings, settings.vault_key + "\n")


def _settings_with(settings: Settings, document_key: str) -> Settings:
    return Settings(
        database_url=settings.database_url,
        token_pepper=settings.token_pepper,
        vault_key=settings.vault_key,
        document_key=document_key,
    )


# --- F07, F15, U3: kinds, files and the claim id field ---


def test_the_same_bytes_under_another_kind_are_refused(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    picture = documents.damage_photo(1)
    api.uploaded("document", "a.jpg", picture, documents.JPEG, claim_id)
    again = api.upload("photo", "a.jpg", picture, documents.JPEG, claim_id)
    assert again.status_code == 409
    assert again.json() == {"detail": "document_exists_with_other_kind"}


def test_an_upload_with_two_files_is_refused_and_nothing_stored(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    response = api.client.post(
        "/intake/documents",
        data={"kind": "photo", "claim_id": claim_id},
        files=[
            ("file", ("a.jpg", documents.damage_photo(1), documents.JPEG)),
            ("file", ("b.jpg", documents.damage_photo(2), documents.JPEG)),
        ],
        headers={"Authorization": f"Bearer {api.tokens['intake']}", "Idempotency-Key": "k-2f"},
    )
    assert response.status_code == 422
    assert api.documents_of(claim_id) == []


def test_an_empty_claim_id_field_counts_as_none(api: Api) -> None:
    response = api.client.post(
        "/intake/documents",
        data={"kind": "transcript", "claim_id": ""},
        files={"file": ("a.txt", b"Caller: hello", documents.TEXT)},
        headers={"Authorization": f"Bearer {api.tokens['intake']}", "Idempotency-Key": "k-e"},
    )
    assert response.status_code == 201
    assert response.json()["link"] == "needs_review"


def test_a_binary_file_sent_as_an_email_is_refused(api: Api) -> None:
    response = api.upload("email", "a.eml", documents.damage_photo(1), documents.EML)
    assert response.status_code == 422


# --- F08: a scan stored while OCR was down is read when it is sent again ---


def test_a_pending_scan_is_read_when_resent(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    assert readers.tesseract_path() is not None, "Tesseract is needed: brew install tesseract"
    claim_id = api.submitted_claim_id()
    with open(SCAN_PDF, "rb") as handle:
        scan = handle.read()
    with monkeypatch.context() as down:
        down.setattr(readers, "tesseract_path", lambda: None)
        first = api.uploaded("document", "scan.pdf", scan, documents.PDF, claim_id)
    assert first["ocr_status"] == "pending"

    again = api.upload("document", "scan.pdf", scan, documents.PDF, claim_id)

    assert again.status_code == 200
    assert again.json()["document_id"] == first["document_id"]
    assert again.json()["ocr_status"] == "done"


# --- F09, U4: image limits ---


def test_a_picture_above_the_pixel_limit_is_refused_before_decoding(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    buffer = io.BytesIO()
    Image.new("1", (8000, 6000), 1).save(buffer, "PNG")  # 48 megapixels, a tiny file
    response = api.upload("photo", "big.png", buffer.getvalue(), "image/png", claim_id)
    assert response.status_code == 422
    assert api.documents_of(claim_id) == []
