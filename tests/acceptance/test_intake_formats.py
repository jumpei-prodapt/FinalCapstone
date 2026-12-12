"""Slice 1: intake of the other formats (PDF Requirement 1, multi-format intake).

The same claim, CL-30418, arrives as the web form (JSON), the claimant's email (EML), a
call-centre transcript, a scanned estimate and a damage photo. It must stay one claim with
every submission on it, and the same value must get the same token in every format.

The contract (docs/adr/ADR-027-intake-formats-and-linking.md): POST /intake/documents takes
one file as multipart/form-data with its kind (email | transcript | document | photo), an
optional claim_id and an Idempotency-Key. A document is linked to a claim by the claim_id
the sender gives, or else by its content (policy number, registration and incident date);
a document never opens a claim on its own.
"""

import pytest

from tests.support import documents, free_text
from tests.support.api import Api, new_key


def _attached_to(body: dict[str, object], claim_id: str, kind: str) -> None:
    summary = {k: body.get(k) for k in ("kind", "claim_id", "link")}
    assert summary == {"kind": kind, "claim_id": claim_id, "link": "attached"}, summary


@pytest.mark.req("INTAKE-4-FORMATS-ONE-CLAIM")
def test_the_same_claim_in_four_formats_is_one_claim(api: Api) -> None:
    claim_id = api.submitted_claim_id()  # the web form (JSON), CL-30418

    # The claimant's email and the call transcript name no claim id: they are linked by
    # what they say (policy number, registration, incident date).
    email = api.uploaded("email", "accident.eml", free_text.cl_30418_email(), documents.EML)
    call = api.uploaded(
        "transcript", "call-0412.txt", free_text.cl_30418_transcript(), documents.TEXT
    )
    # The scan and the photo carry no readable identifiers: the sender names the claim.
    scan = api.uploaded(
        "document", "estimate-scan.pdf", documents.scanned_estimate(), documents.PDF, claim_id
    )
    photo = api.uploaded("photo", "rear.jpg", documents.damage_photo(1), documents.JPEG, claim_id)

    _attached_to(email, claim_id, "email")
    _attached_to(call, claim_id, "transcript")
    _attached_to(scan, claim_id, "document")
    _attached_to(photo, claim_id, "photo")
    assert api.claim_ids() == [claim_id], "four more submissions, still one claim"

    on_claim = {d["document_id"]: d["kind"] for d in api.documents_of(claim_id)}
    assert on_claim == {
        email["document_id"]: "email",
        call["document_id"]: "transcript",
        scan["document_id"]: "document",
        photo["document_id"]: "photo",
    }


@pytest.mark.req("INTAKE-4-FORMATS-ONE-CLAIM")
def test_every_format_gets_the_tokens_of_the_one_claim(api: Api) -> None:
    """Normalised into one claim model: the policy number, registration and phone in the
    email and the transcript get the same tokens as the web form's fields (PDF: consistent
    pseudonymisation across forms, emails, transcripts and documents)."""
    claim_id = api.submitted_claim_id()
    claim = api.call("adj_a", "GET", f"/claims/{claim_id}").json()
    form_tokens = {
        "policy number": claim["policy_number"],
        "registration": claim["vehicle_reg"],
        "phone": claim["claimant"]["phone"],
    }
    assert all(token.startswith("tok_") for token in form_tokens.values()), form_tokens

    for kind, name, content, content_type in [
        ("email", "accident.eml", free_text.cl_30418_email(), documents.EML),
        ("transcript", "call.txt", free_text.cl_30418_transcript(), documents.TEXT),
    ]:
        uploaded = api.uploaded(kind, name, content, content_type)
        text = api.document(uploaded["document_id"])["text"]

        assert isinstance(text, str), f"{kind}: the document's text is kept, tokenised"
        assert "rear bumper" in text, f"{kind}: the text is decoded, not stored as raw MIME"
        missing = [field for field, token in form_tokens.items() if token not in text]
        assert missing == [], f"{kind}: no form token for {missing}"


@pytest.mark.req("INTAKE-RESEND-ONE-CLAIM")
def test_resending_a_document_with_its_key_stores_it_once(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    key = new_key("doc")
    photo = documents.damage_photo(1)

    first = api.upload("photo", "rear.jpg", photo, documents.JPEG, claim_id, key=key)
    again = api.upload("photo", "rear.jpg", photo, documents.JPEG, claim_id, key=key)

    assert first.status_code == 201, f"first upload -> {first.status_code}"
    assert again.status_code == 200, f"resend -> {again.status_code}"
    assert again.json()["document_id"] == first.json()["document_id"]
    assert [d["document_id"] for d in api.documents_of(claim_id)] == [first.json()["document_id"]]

    other = api.upload(
        "photo", "rear.jpg", documents.damage_photo(2), documents.JPEG, claim_id, key=key
    )
    assert other.status_code == 409, f"same key, other file -> {other.status_code}"
    assert other.json() == {"detail": "idempotency_key_reused_with_different_request"}
    assert len(api.documents_of(claim_id)) == 1


def test_a_document_upload_needs_an_idempotency_key(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    response = api.upload(
        "photo", "rear.jpg", documents.damage_photo(1), documents.JPEG, claim_id, with_key=False
    )
    assert response.status_code == 400, f"no key -> {response.status_code}"
    assert api.documents_of(claim_id) == []


def test_a_document_for_an_unknown_claim_is_refused_and_not_stored(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    response = api.upload(
        "photo", "rear.jpg", documents.damage_photo(1), documents.JPEG, claim_id="CL-99999"
    )
    assert response.status_code == 404, f"unknown claim -> {response.status_code}"
    assert response.json() == {"detail": "claim_not_found"}
    assert api.documents_of(claim_id) == []
    assert api.claim_ids() == [claim_id]


def test_an_upload_must_state_a_known_kind(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    response = api.upload("selfie", "rear.jpg", documents.damage_photo(1), documents.JPEG, claim_id)
    assert response.status_code == 422, f"unknown kind -> {response.status_code}"
    assert api.documents_of(claim_id) == []
