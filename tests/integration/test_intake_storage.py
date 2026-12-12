"""Intake keeps originals encrypted and fails closed when text cannot be tokenised.

ADR-026: the original is encrypted with the document key (not the vault key) in the same
transaction as the document row; storage_ref is opaque. Task rule: if the free-text
recognisers are missing or fail, the text is neither stored nor returned, the original is
still kept, and a document without a claim id waits for a person.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from app.config import Settings
from app.db import Database
from app.models import Document, DocumentOriginal, DocumentPage
from app.privacy import free_text as privacy_free_text
from app.privacy.free_text import RecognitionFailed
from tests.support import documents
from tests.support import free_text as texts
from tests.support.api import Api, new_key
from tests.support.forms import cl_30418_form


def _fail(failure: Exception) -> Callable[..., object]:
    def recognise(*_args: object, **_kwargs: object) -> object:
        raise failure

    return recognise


@pytest.mark.parametrize(
    "failure", [RecognitionFailed("residue"), RuntimeError("inside")], ids=["refused", "error"]
)
def test_text_that_cannot_be_tokenised_is_not_kept_but_the_original_is(
    api: Api,
    db: Database,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
) -> None:
    # Inside the recognisers, so their own fail-closed wrapper is exercised too.
    monkeypatch.setattr(privacy_free_text, "_tokenise", _fail(failure))
    raw = texts.cl_30418_email()

    response = api.upload("email", "accident.eml", raw, documents.EML)

    assert response.status_code == 201
    body = response.json()
    assert (body["link"], body["claim_id"], body["filename"]) == ("needs_review", None, None)
    assert api.document(body["document_id"])["text"] is None
    with db.session() as session:
        document = session.get(Document, body["document_id"])
        assert document is not None
        pages = session.scalars(
            select(DocumentPage).where(DocumentPage.document_id == document.document_id)
        ).all()
        assert [page.text_tokenised for page in pages] == [None]
        original = session.get(DocumentOriginal, document.storage_ref)
        assert original is not None
        assert raw not in original.ciphertext
        assert Fernet(settings.document_key.encode()).decrypt(original.ciphertext) == raw
        with pytest.raises(InvalidToken):
            Fernet(settings.vault_key.encode()).decrypt(original.ciphertext)
        assert document.document_id not in document.storage_ref
        assert "accident" not in document.storage_ref


def test_a_failed_tokenisation_with_a_claim_id_still_attaches(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim_id = api.submitted_claim_id()
    monkeypatch.setattr(privacy_free_text, "_tokenise", _fail(RuntimeError("inside")))
    body = api.uploaded("email", "a.eml", texts.cl_30418_email(), documents.EML, claim_id)
    assert (body["claim_id"], body["link"]) == (claim_id, "attached")


def test_the_same_file_twice_on_one_claim_is_stored_once(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    first = api.uploaded("photo", "a.jpg", documents.damage_photo(1), documents.JPEG, claim_id)
    again = api.upload("photo", "b.jpg", documents.damage_photo(1), documents.JPEG, claim_id)
    assert again.status_code == 200
    assert again.json()["document_id"] == first["document_id"]
    assert len(api.documents_of(claim_id)) == 1


def test_a_resent_duplicate_form_replays_and_the_same_claim_id_is_still_claim_exists(
    api: Api,
) -> None:
    claim_id = api.submitted_claim_id()
    key = new_key("claim")
    again = cl_30418_form(claim_id="CL-30500", reported_date="2026-12-03")

    first = api.submit_claim(again, key=key)
    replay = api.submit_claim(again, key=key)
    same_id = api.submit_claim(cl_30418_form())

    assert first.status_code == replay.status_code == 200
    assert (
        replay.json()
        == first.json()
        == {
            "claim_id": claim_id,
            "status": "received",
            "created": False,
        }
    )
    assert same_id.status_code == 409 and same_id.json() == {"detail": "claim_exists"}
    assert [d["kind"] for d in api.documents_of(claim_id)] == ["form"]


def test_photo_reuse_is_audited_with_codes_only(api: Api, db: Database) -> None:
    from app import audit

    first = api.submitted_claim_id()
    api.uploaded("photo", "a.jpg", documents.damage_photo(1), documents.JPEG, first)
    second = api.submitted_claim_id(
        cl_30418_form(claim_id="CL-30419", incident_date="2026-11-20", reported_date="2026-11-21")
    )
    api.uploaded(
        "photo", "b.jpg", documents.damage_photo(1, quality_step=8), documents.JPEG, second
    )

    reused = [e for e in audit.events(db) if e.action == "document.photo_reused"]
    assert [(e.claim_id, e.reason) for e in reused] == [(second, "photo_reused")]
    assert audit.verify_chain(db)


def test_document_routes_refuse_unknown_ids_and_roles(api: Api) -> None:
    assert api.call("adj_a", "GET", "/claims/CL-99999/documents").status_code == 404
    missing = "00000000-0000-4000-8000-000000000000"
    assert api.call("adj_a", "GET", f"/documents/{missing}").status_code == 404
    assert api.call("adj_a", "GET", "/documents/not-a-uuid").status_code == 422
    assert api.call("settlement", "GET", "/claims").status_code == 403
    claim_id = api.submitted_claim_id()
    refused = api.upload(
        "photo", "a.jpg", documents.damage_photo(1), documents.JPEG, claim_id, user="settlement"
    )
    assert refused.status_code == 403
