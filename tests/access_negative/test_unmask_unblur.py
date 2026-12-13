"""NEG-UNMASK-UNBLUR: clear bank details and original (unblurred) photos go only to an
entitled role, through an explicit audited action with a purpose code (ADR-073).

Entitled: the claims manager on any claim, the investigator on a claim with an open case
on that claim. Other staff get 403 `entitlement`, parties 403 `role`, audited. Everyone
else sees the token or the blurred image. The clear values never reach a log or an audit
row.
"""

from __future__ import annotations

import io

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image
from sqlalchemy import update

from app import audit
from app.db import Database
from app.models import AuditEvent, InvestigationCase
from harness import image_blur
from tests.conftest import LogCapture
from tests.support import access, documents, fraud
from tests.support import payee as change
from tests.support.api import Api
from tests.support.forms import new_payee, original_payee
from tests.support.images import FACE_BOX, ScriptedDetector, photo, plate_box

REQ = "NEG-UNMASK-UNBLUR"
NOT_ENTITLED = ["intake", "adj_a", "senior", "committee", "injury", "settlement"]
PURPOSES = ["fraud_investigation", "payment_dispute", "regulatory_request"]
PHOTO = "photo_1.jpg"  # CL-30418's photo with GPS Exif
ENTITLEMENT = {"detail": "entitlement"}
UNMASK_KEYS = {"claim_id", "payee_version", "account_number", "ifsc", "account_holder"}


def _claim_with_photo(
    api: Api, db: Database, name: str = PHOTO, fixture_claim: str = "CL-30418"
) -> tuple[str, str]:
    access.sign_in_extra_users(api, db)
    # CL-30418 is filed with the canary form (its payee is original_payee()); another
    # fixture claim with its own form, so it is a second claim.
    form = None if fixture_claim == "CL-30418" else fraud.fixture(fixture_claim, "form.json")
    claim_id = api.submitted_claim_id(form)
    picture = photo(fixture_claim, name)
    uploaded = api.uploaded("photo", name, picture, documents.JPEG, claim_id)
    return claim_id, str(uploaded["document_id"])


def _unmask(
    api: Api, user: str, claim_id: str, purpose: str = "payment_dispute", version: int = 1
) -> httpx.Response:
    return api.call(
        user, "POST", f"/claims/{claim_id}/payee/{version}/unmask", json={"purpose": purpose}
    )


def _original(
    api: Api, user: str, document_id: str, purpose: str = "fraud_investigation"
) -> httpx.Response:
    """POST /documents/{id}/original. Image bytes stay out of api.responses."""
    response = api.client.post(
        f"/documents/{document_id}/original",
        json={"purpose": purpose},
        headers={"Authorization": f"Bearer {api.tokens[user]}"},
    )
    if not response.headers.get("content-type", "").startswith("image/"):
        api.responses.append(
            (f"POST /documents/{{id}}/original -> {response.status_code}", response.text)
        )
    return response


def _event(db: Database, action: str, actor: str) -> list[AuditEvent]:
    return [e for e in audit.events(db) if (e.action, e.actor) == (action, actor)]


def _close_cases(db: Database, claim_id: str) -> None:
    """No route closes a case yet (W71): the test closes it in the database."""
    with db.session() as session:
        session.execute(
            update(InvestigationCase)
            .where(InvestigationCase.claim_id == claim_id)
            .values(status="closed")
        )


def _png(jpeg: bytes) -> bytes:
    out = io.BytesIO()
    with Image.open(io.BytesIO(jpeg)) as image:
        image.convert("RGB").save(out, format="PNG")
    return out.getvalue()


# --- the entitled path ---


@pytest.mark.req(REQ)
@pytest.mark.parametrize("purpose", PURPOSES)
def test_the_claims_manager_unmasks_bank_details_and_it_is_audited(
    api: Api, db: Database, log_capture: LogCapture, purpose: str
) -> None:
    claim_id, _photo = _claim_with_photo(api, db)

    response = _unmask(api, "manager", claim_id, purpose)

    assert response.status_code == 200, (
        f"POST /claims/{{id}}/payee/{{version}}/unmask -> {response.status_code}, expected 200"
    )
    payee = original_payee()
    assert response.json() == {
        "claim_id": claim_id,
        "payee_version": 1,
        "account_number": payee["account_number"],
        "ifsc": payee["ifsc"],
        "account_holder": payee["account_holder"],
    }
    assert "no-store" in response.headers.get("cache-control", "")
    [event] = _event(db, "payee.unmasked", "manager")
    assert (event.outcome, event.claim_id, event.reason, event.target_id) == (
        "allowed",
        claim_id,
        f"purpose:{purpose}",
        "version:1",
    )
    [record] = [r for r in log_capture.records if getattr(r, "event", "") == "payee.unmasked"]
    assert getattr(record, "reason", None) == f"purpose:{purpose}"
    assert access.leaks(access.audit_texts(db), log_capture.texts()) == [], "never logged"


@pytest.mark.req(REQ)
def test_any_existing_payee_version_can_be_unmasked_and_no_other(api: Api, db: Database) -> None:
    """A requested change is version 2: it can be unmasked to check it (ADR-073); version 3
    does not exist."""
    claim_id, _photo = _claim_with_photo(api, db)
    change.requested(api, claim_id)

    first = _unmask(api, "manager", claim_id)
    second = _unmask(api, "manager", claim_id, version=2)
    third = _unmask(api, "manager", claim_id, version=3)

    assert (first.status_code, second.status_code) == (200, 200), (first.text, second.text)
    assert first.json()["account_number"] == original_payee()["account_number"]
    assert second.json()["account_number"] == new_payee()["account_number"]
    assert set(second.json()) == UNMASK_KEYS
    assert (third.status_code, third.json()) == (404, {"detail": "payee_version_not_found"})
    targets = [e.target_id for e in _event(db, "payee.unmasked", "manager")]
    assert targets == ["version:1", "version:2"]


@pytest.mark.req(REQ)
@pytest.mark.parametrize("purpose", PURPOSES)
def test_the_claims_manager_gets_the_original_photo_and_it_is_audited(
    api: Api, db: Database, log_capture: LogCapture, purpose: str
) -> None:
    claim_id, photo_id = _claim_with_photo(api, db)

    response = _original(api, "manager", photo_id, purpose)

    assert response.status_code == 200, (
        f"POST /documents/{{id}}/original -> {response.status_code}, expected 200"
    )
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content == photo("CL-30418", PHOTO), "the photo as uploaded"
    assert "no-store" in response.headers.get("cache-control", "")
    [event] = _event(db, "photo.original_viewed", "manager")
    assert (event.outcome, event.claim_id, event.reason, event.target_id) == (
        "allowed",
        claim_id,
        f"purpose:{purpose}",
        photo_id,
    )
    assert access.leaks(access.audit_texts(db), log_capture.texts()) == []


@pytest.mark.req(REQ)
def test_a_png_original_comes_back_as_png(api: Api, db: Database) -> None:
    claim_id, _photo = _claim_with_photo(api, db)
    png = _png(photo("CL-30418", "photo_3.jpg"))
    uploaded = api.uploaded("photo", "photo_3.png", png, "image/png", claim_id)

    response = _original(api, "manager", str(uploaded["document_id"]))

    assert response.status_code == 200, response.status_code
    assert response.headers["content-type"] == "image/png"
    assert response.content == png


@pytest.mark.req(REQ)
def test_only_photos_have_an_original_or_an_image(api: Api, db: Database) -> None:
    claim_id, _photo = _claim_with_photo(api, db)
    transcript = api.uploaded(
        "transcript",
        "call.txt",
        documents.transcript("Caller asked when the surveyor will visit."),
        documents.TEXT,
        claim_id,
    )
    transcript_id = str(transcript["document_id"])

    original = _original(api, "manager", transcript_id)
    image = access.image(api, "adj_a", transcript_id)
    refused = _original(api, "adj_a", transcript_id)

    assert (original.status_code, original.json()) == (409, {"detail": "not_a_photo"})
    assert (image.status_code, image.json()) == (409, {"detail": "not_a_photo"})
    assert (refused.status_code, refused.json()) == (403, ENTITLEMENT), "entitlement first"


@pytest.mark.req(REQ)
def test_the_investigator_is_entitled_only_on_a_claim_with_an_open_case(
    api: Api, db: Database
) -> None:
    claim_id, photo_id = _claim_with_photo(api, db)
    other_id, other_photo = _claim_with_photo(api, db, "photo_1.jpg", "CL-30611")

    def calls(claim: str, picture: str) -> list[httpx.Response]:
        return [_unmask(api, "investigator", claim), _original(api, "investigator", picture)]

    before = calls(claim_id, photo_id)
    assert [(r.status_code, r.json()) for r in before] == [(403, ENTITLEMENT)] * 2
    assert [e.reason for e in _event(db, "payee.unmask", "investigator")] == ["entitlement"]
    assert [e.reason for e in _event(db, "photo.original", "investigator")] == ["entitlement"]

    assert api.open_investigation(claim_id).status_code == 201
    during = calls(claim_id, photo_id)
    elsewhere = calls(other_id, other_photo)

    assert [r.status_code for r in during] == [200, 200]
    assert during[0].json()["account_number"] == original_payee()["account_number"]
    assert [(r.status_code, r.json()) for r in elsewhere] == [(403, ENTITLEMENT)] * 2, (
        "a case on another claim grants nothing here"
    )

    _close_cases(db, claim_id)
    after = calls(claim_id, photo_id)
    assert [(r.status_code, r.json()) for r in after] == [(403, ENTITLEMENT)] * 2, "closed"
    assert len(_event(db, "payee.unmasked", "investigator")) == 1
    assert len(_event(db, "photo.original_viewed", "investigator")) == 1


# --- everyone else ---


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", NOT_ENTITLED)
def test_other_staff_are_refused_and_audited(api: Api, db: Database, user: str) -> None:
    claim_id, photo_id = _claim_with_photo(api, db)
    seen = len(api.responses)

    refused = [_unmask(api, user, claim_id), _original(api, user, photo_id)]

    assert [(r.status_code, r.json()) for r in refused] == [(403, ENTITLEMENT)] * 2
    assert access.leaks(access.responses_since(api, seen)) == []
    unmask = _event(db, "payee.unmask", user)
    original = _event(db, "photo.original", user)
    assert [(e.outcome, e.reason, e.claim_id) for e in unmask] == [
        ("denied", "entitlement", claim_id)
    ]
    assert [(e.outcome, e.reason, e.target_id) for e in original] == [
        ("denied", "entitlement", photo_id)
    ]
    assert not _event(db, "payee.unmasked", user) and not _event(db, "photo.original_viewed", user)


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
def test_parties_are_refused_by_role_even_on_their_own_claim(
    api: Api, db: Database, user: str
) -> None:
    claims = access.two_claims(api, db)
    since, seen = access.mark(db), len(api.responses)

    refused = [
        _unmask(api, user, claims.a.claim_id),
        _original(api, user, claims.a.photo_ids[0]),
        api.call(user, "GET", f"/claims/{claims.a.claim_id}/payee-changes"),
    ]

    assert [(r.status_code, r.json()) for r in refused] == [(403, access.ROLE)] * 3
    assert access.denied(db, user, "role", action="payee.unmask", since=since)
    assert access.denied(db, user, "role", action="photo.original", since=since)
    assert access.leaks(access.responses_since(api, seen)) == []


# --- the blurred form ---


@pytest.mark.req(REQ)
def test_staff_see_the_photo_blurred_and_without_metadata(
    api: Api, app: FastAPI, db: Database
) -> None:
    _claim_id, photo_id = _claim_with_photo(api, db)
    access.scripted_detectors(app, "CL-30418")
    original = photo("CL-30418", PHOTO)
    assert image_blur.metadata_found(original), "positive control: the fixture has GPS Exif"

    response = access.image(api, "adj_a", photo_id)

    assert response.status_code == 200, (
        f"GET /documents/{{id}}/image -> {response.status_code}, expected 200"
    )
    assert response.headers["content-type"] == "image/jpeg"
    blurred = response.content
    assert image_blur.same_picture(original, blurred), "the photo asked for"
    assert image_blur.metadata_found(blurred) == []
    assert image_blur.is_blurred(original, blurred, plate_box("CL-30418", PHOTO))
    assert not any(e.action == "photo.original_viewed" for e in audit.events(db))


@pytest.mark.req(REQ)
def test_a_face_is_blurred_too(api: Api, app: FastAPI, db: Database) -> None:
    _claim_id, photo_id = _claim_with_photo(api, db, "photo_2.jpg")
    access.scripted_detectors(app, "CL-30418", faces=(FACE_BOX,))
    original = photo("CL-30418", "photo_2.jpg")

    response = access.image(api, "adj_a", photo_id)

    assert response.status_code == 200, response.status_code
    assert image_blur.is_blurred(original, response.content, FACE_BOX)
    plate = plate_box("CL-30418", "photo_2.jpg")
    assert image_blur.is_blurred(original, response.content, plate)


@pytest.mark.req(REQ)
def test_a_held_redaction_gives_no_image(api: Api, app: FastAPI, db: Database) -> None:
    """The redactor fails closed (ADR-047): an unsure plate detector means no image at all,
    never the original."""
    _claim_id, photo_id = _claim_with_photo(api, db)
    app.state.plate_detector = ScriptedDetector(status="uncertain")
    app.state.face_detector = ScriptedDetector()

    response = access.image(api, "adj_a", photo_id)

    assert (response.status_code, response.json()) == (409, {"detail": "image_held"})
    assert response.headers["content-type"].startswith("application/json")


# --- the purpose is a code ---


@pytest.mark.req(REQ)
@pytest.mark.parametrize("route", ["unmask", "original"])
def test_an_unknown_purpose_is_refused_without_echo(
    api: Api, db: Database, log_capture: LogCapture, route: str
) -> None:
    claim_id, photo_id = _claim_with_photo(api, db)
    typed = f"customer said {original_payee()['account_number']}"

    response = (
        _unmask(api, "manager", claim_id, purpose=typed)
        if route == "unmask"
        else _original(api, "manager", photo_id, purpose=typed)
    )

    assert response.status_code == 422, response.status_code
    assert access.leaks([("response", response.text)], access.audit_texts(db)) == []
    assert access.leaks(log_capture.texts()) == []
    assert not _event(db, "payee.unmasked", "manager")
    assert not _event(db, "photo.original_viewed", "manager")


@pytest.mark.req(REQ)
def test_every_other_view_stays_tokenised_for_the_manager_too(api: Api, db: Database) -> None:
    """Unmasking is the explicit action; the ordinary views never carry clear values."""
    claim_id, _photo = _claim_with_photo(api, db)
    proposed = api.propose(claim_id, "100000.00")
    assert proposed.status_code == 201
    seen = len(api.responses)

    views = [
        api.call("manager", "GET", f"/claims/{claim_id}"),
        api.call("manager", "GET", f"/claims/{claim_id}/payments"),
        api.call("manager", "GET", f"/claims/{claim_id}/documents"),
        api.call("manager", "GET", f"/claims/{claim_id}/payee-changes"),
    ]

    assert [r.status_code for r in views] == [200] * len(views), [r.status_code for r in views]
    assert access.leaks(access.responses_since(api, seen)) == []
