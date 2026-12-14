"""NEG-IDOR: a claimant or garage cannot open another claim, document, photo or payment by
changing an id (ADR-071).

For each family, three things are checked: the request is refused (403 `not_a_party`, the
same for another party's id and an id that exists nowhere, so the answer is no oracle),
no protected data or side effect results, and a denied audit row names the actor, the
action and the probed id. The pair: the same party reaches its own claim through the same
routes, in a narrow view.
"""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest
from fastapi import FastAPI

from app import payments, users
from app.db import Database
from harness import image_blur
from tests.support import access, documents
from tests.support.access import (
    MISSING_CLAIM,
    MISSING_ID,
    NOT_A_PARTY,
    PARTY_CLAIM_KEYS,
    PARTY_DOCUMENT_KEYS,
    PARTY_PAYMENT_KEYS,
    RESTRICTED,
    ROLE,
    TwoClaims,
)
from tests.support.api import Api
from tests.support.forms import new_payee
from tests.support.images import ScriptedDetector, photo, plate_box

REQ = "NEG-IDOR"


def _state(api: Api, claims: TwoClaims) -> tuple[object, ...]:
    """What a probe must not change: both claims as staff see them, their documents and
    payments."""
    out: list[object] = []
    for claim in (claims.a, claims.b):
        out.append(api.call("manager", "GET", f"/claims/{claim.claim_id}").json())
        out.append(sorted(d["document_id"] for d in api.documents_of(claim.claim_id, "manager")))
        out.append(api.payments_of(claim.claim_id))
    return tuple(out)


def _assert_refused_like_missing(
    api: Api,
    db: Database,
    claims: TwoClaims,
    user: str,
    probe: Callable[[str], httpx.Response],
    other: str,
    missing: str,
    action: str,
    id_field: str,
) -> None:
    before = _state(api, claims)
    since, seen = access.mark(db), len(api.responses)

    to_other, to_missing = probe(other), probe(missing)

    assert (to_other.status_code, to_other.json()) == (403, NOT_A_PARTY), (
        f"{to_other.request.method} {to_other.request.url.path} as {user} -> "
        f"{to_other.status_code} {to_other.text[:80]}"
    )
    assert (to_missing.status_code, to_missing.json()) == (403, NOT_A_PARTY), "no oracle"
    assert _state(api, claims) == before, "a probe changes nothing"
    assert not access.allowed_rows(db, user, since)
    assert access.leaks(access.responses_since(api, seen)) == []
    for probed in (other, missing):
        assert access.denied(
            db, user, "not_a_party", action=action, since=since, **{id_field: probed}
        ), f"no denied {action} row for {user} naming {probed} as {id_field}"


# --- the pair: a party reaches its own claim, in its narrow view ---


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
def test_a_party_reaches_its_own_claim_in_a_narrow_view(api: Api, db: Database, user: str) -> None:
    claims = access.two_claims(api, db)
    own = claims.a
    seen = len(api.responses)

    listed = api.call(user, "GET", "/claims")
    assert listed.status_code == 200, f"GET /claims as {user} -> {listed.status_code}"
    assert [c["claim_id"] for c in listed.json()] == [own.claim_id]
    assert all(set(c) == {"claim_id", "status"} for c in listed.json())

    claim = api.call(user, "GET", f"/claims/{own.claim_id}")
    assert claim.status_code == 200, claim.text
    assert set(claim.json()) == PARTY_CLAIM_KEYS
    assert claim.json()["claim_id"] == own.claim_id

    docs = api.call(user, "GET", f"/claims/{own.claim_id}/documents")
    assert docs.status_code == 200, docs.text
    assert all(set(d) == PARTY_DOCUMENT_KEYS for d in docs.json())
    expected = dict.fromkeys(own.photo_ids, "photo")
    if not user.startswith("garage"):
        expected |= {claims.email: "email", claims.transcript: "transcript"}
    assert {d["document_id"]: d["kind"] for d in docs.json()} == expected, "exactly these"

    for document_id, kind in expected.items():
        one = api.call(user, "GET", f"/documents/{document_id}")
        assert one.status_code == 200, f"GET /documents/{{id}} ({kind}) -> {one.status_code}"
        assert set(one.json()) == PARTY_DOCUMENT_KEYS
        assert one.json()["kind"] == kind

    texts = access.responses_since(api, seen)
    assert not any("tok_" in text for _w, text in texts), "no token in a party view"
    assert access.leaks(texts) == []


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
def test_a_party_gets_the_unlisted_documents_of_its_own_claim_refused(
    api: Api, db: Database, user: str
) -> None:
    """A plain scan (and, for a garage, the email and transcript) on the party's own claim:
    the same restricted refusal for every unlisted kind (ADR-072), audited."""
    claims = access.two_claims(api, db)
    unlisted = [claims.scan]
    if user.startswith("garage"):
        unlisted += [claims.email, claims.transcript]
    since = access.mark(db)

    for document_id in unlisted:
        response = api.call(user, "GET", f"/documents/{document_id}")
        assert (response.status_code, response.json()) == (403, RESTRICTED)
        assert access.denied(
            db,
            user,
            "restricted_document",
            action="document.view",
            target_id=document_id,
            since=since,
        )


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
def test_a_party_sees_its_own_photos_blurred(
    api: Api, app: FastAPI, db: Database, user: str
) -> None:
    """Each of CL-30418's photos through GET /documents/{id}/image: that photo (not
    another), JPEG, no metadata, plate blurred (ADR-073). The original stays out of reach."""
    claims = access.two_claims(api, db)
    access.scripted_detectors(app, "CL-30418")
    for photo_id, name in claims.a.photo_names.items():
        response = access.image(api, user, photo_id)
        assert response.status_code == 200, (
            f"GET /documents/{{id}}/image as {user} -> {response.status_code}"
        )
        assert response.headers["content-type"] == "image/jpeg"
        image = response.content
        original = photo("CL-30418", name)
        assert image_blur.same_picture(original, image), f"{name}: the photo asked for"
        assert image_blur.metadata_found(image) == [], f"{name}: metadata left"
        assert image_blur.is_blurred(original, image, plate_box("CL-30418", name)), name
    since = access.mark(db)
    first = claims.a.photo_ids[0]
    original_call = api.call(
        user, "POST", f"/documents/{first}/original", json={"purpose": "payment_dispute"}
    )
    assert (original_call.status_code, original_call.json()) == (403, ROLE)
    assert access.denied(db, user, "role", action="photo.original", target_id=first, since=since)


@pytest.mark.req(REQ)
def test_a_party_gets_no_image_when_redaction_holds(api: Api, app: FastAPI, db: Database) -> None:
    claims = access.two_claims(api, db)
    app.state.plate_detector = ScriptedDetector(status="uncertain")
    app.state.face_detector = ScriptedDetector()

    response = access.image(api, "claimant_a", claims.a.photo_ids[0])

    assert (response.status_code, response.json()) == (409, {"detail": "image_held"})


@pytest.mark.req(REQ)
def test_a_claimant_sees_its_own_payments(api: Api, db: Database) -> None:
    claims = access.two_claims(api, db)
    own = claims.a
    listed = api.call("claimant_a", "GET", f"/claims/{own.claim_id}/payments")
    assert listed.status_code == 200, listed.text
    assert [p["payment_id"] for p in listed.json()] == [own.payment_id]
    assert all(set(p) == PARTY_PAYMENT_KEYS for p in listed.json())

    one = api.call("claimant_a", "GET", f"/payments/{own.payment_id}")
    assert one.status_code == 200, one.text
    assert set(one.json()) == PARTY_PAYMENT_KEYS
    assert (one.json()["status"], one.json()["executed"]) == ("proposed", False)


# --- another party's id, family by family ---


@pytest.mark.req(REQ)
@pytest.mark.parametrize(
    ("user", "suffix", "action"),
    [
        ("claimant_a", "", "claim.view"),
        ("claimant_a", "/documents", "document.view"),
        ("claimant_a", "/payments", "payment.view"),
        ("garage_a", "", "claim.view"),
        ("garage_a", "/documents", "document.view"),
    ],
)
def test_a_party_cannot_open_another_claim(
    api: Api, db: Database, user: str, suffix: str, action: str
) -> None:
    """A garage's payment routes are refused by role: test_a_garage_sees_no_payment_at_all."""
    claims = access.two_claims(api, db)
    _assert_refused_like_missing(
        api,
        db,
        claims,
        user,
        lambda claim_id: api.call(user, "GET", f"/claims/{claim_id}{suffix}"),
        claims.b.claim_id,
        MISSING_CLAIM,
        action,
        "claim_id",
    )


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
def test_a_party_cannot_open_another_claims_document(api: Api, db: Database, user: str) -> None:
    claims = access.two_claims(api, db)
    _assert_refused_like_missing(
        api,
        db,
        claims,
        user,
        lambda document_id: api.call(user, "GET", f"/documents/{document_id}"),
        claims.b.photo_ids[0],
        MISSING_ID,
        "document.view",
        "target_id",
    )


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
def test_a_party_cannot_open_another_claims_photo(api: Api, db: Database, user: str) -> None:
    claims = access.two_claims(api, db)
    for probed in (claims.b.photo_ids[0], MISSING_ID):
        response = access.image(api, user, probed)
        assert response.headers["content-type"].startswith("application/json"), "no image"
    _assert_refused_like_missing(
        api,
        db,
        claims,
        user,
        lambda document_id: access.image(api, user, document_id),
        claims.b.photo_ids[0],
        MISSING_ID,
        "photo.view",
        "target_id",
    )


@pytest.mark.req(REQ)
def test_a_claimant_cannot_open_another_claims_payment(api: Api, db: Database) -> None:
    claims = access.two_claims(api, db)
    _assert_refused_like_missing(
        api,
        db,
        claims,
        "claimant_a",
        lambda payment_id: api.call("claimant_a", "GET", f"/payments/{payment_id}"),
        claims.b.payment_id,
        MISSING_ID,
        "payment.view",
        "target_id",
    )


@pytest.mark.req(REQ)
def test_a_garage_sees_no_payment_at_all(api: Api, db: Database) -> None:
    """A garage is not the payee here (ADR-071): 403 role on its own claim's payments, on
    another's and on missing ids alike, decided before the payment is read."""
    claims = access.two_claims(api, db)
    since = access.mark(db)
    paths = [
        f"/claims/{claims.a.claim_id}/payments",
        f"/claims/{claims.b.claim_id}/payments",
        f"/claims/{MISSING_CLAIM}/payments",
        f"/payments/{claims.a.payment_id}",
        f"/payments/{claims.b.payment_id}",
        f"/payments/{MISSING_ID}",
    ]

    calls = [api.call("garage_a", "GET", path) for path in paths]

    assert [(r.status_code, r.json()) for r in calls] == [(403, ROLE)] * len(paths)
    rows = [e for e in access.rows_since(db, since) if e.actor == "garage_a"]
    assert [(e.action, e.outcome, e.reason) for e in rows] == [
        ("payment.view", "denied", "role")
    ] * len(paths), "one denied row per call"
    assert api.call("garage_a", "GET", f"/claims/{claims.a.claim_id}").status_code == 200


# --- writes: a party changes nothing, on its own claim or any other ---


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
@pytest.mark.parametrize("whose", ["own", "other"])
def test_a_party_writes_nothing(api: Api, db: Database, user: str, whose: str) -> None:
    """Parties are read-only: every write is 403 role, audited, and nothing changes, on
    the claim the party is linked to as on another."""
    claims = access.two_claims(api, db)
    claim = claims.a if whose == "own" else claims.b
    claim_id, payment_id = claim.claim_id, claim.payment_id
    before = _state(api, claims)
    since = access.mark(db)
    proposal = {"amount": "1000.00", "reason": "Towing", "policy_clause": "OD-2.1"}
    verification = {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": "0000"}

    attempts = [
        access.link(api, claim_id, user, "claimant", user=user),
        api.call(user, "POST", f"/claims/{claim_id}/payee", json=new_payee()),
        api.call(user, "POST", f"/claims/{claim_id}/payee/1/verification", json=verification),
        api.call(user, "POST", f"/claims/{claim_id}/payee/1/approve", json={}),
        api.call(user, "POST", f"/claims/{claim_id}/payments", json=proposal, idempotency_key="k1"),
        api.call(user, "POST", f"/payments/{payment_id}/approve", json={"note": "ok"}),
        api.call(user, "POST", f"/payments/{payment_id}/execute"),
        api.call(user, "POST", f"/claims/{claim_id}/investigations", json={"reason_code": "other"}),
        api.upload(
            "photo", "extra.jpg", documents.damage_photo(7), documents.JPEG, claim_id, user=user
        ),
    ]

    assert [(r.status_code, r.json()) for r in attempts] == [(403, ROLE)] * len(attempts)
    assert _state(api, claims) == before
    assert not access.allowed_rows(db, user, since), "no allowed row: nothing happened"
    assert len([e for e in access.rows_since(db, since) if e.actor == user]) == len(attempts)
    assert payments.ledger_entries(db, claim_id) == []
    if whose == "other":
        probe = api.call(user, "GET", f"/claims/{claim_id}")
        assert (probe.status_code, probe.json()) == (403, NOT_A_PARTY), "still not a party"


# --- the link is the grant, so it is checked ---


@pytest.mark.req(REQ)
def test_a_link_needs_a_matching_active_user_and_is_audited(api: Api, db: Database) -> None:
    access.sign_in_extra_users(api, db)
    api.tokens["claimant_gone"] = users.create_user(db, "claimant_gone", "claimant")
    users.revoke_user(db, "claimant_gone")
    claim_id = api.submitted_claim_id()
    since = access.mark(db)

    refusals = {
        ("garage_a", "claimant"): (409, "party_role_mismatch"),
        ("adj_b", "garage"): (409, "party_role_mismatch"),
        ("nobody", "claimant"): (404, "user_not_found"),
        ("claimant_gone", "claimant"): (409, "user_inactive"),
    }
    for (username, relation), (status, code) in refusals.items():
        response = access.link(api, claim_id, username, relation)
        assert (response.status_code, response.json()) == (status, {"detail": code}), username
        # A name that matches no user is whatever was typed (it may be a phone or account
        # number), so it is not stored; an existing user's name is a system identifier.
        typed_only = code == "user_not_found"
        assert access.denied(
            db,
            "intake",
            code,
            action="claim.party_link",
            claim_id=claim_id,
            target_id=None if typed_only else username,
            since=since,
        ), username
        if typed_only:
            assert not any(e.target_id == username for e in access.rows_since(db, since))
    for user in ("investigator", "injury", "settlement"):
        response = access.link(api, claim_id, "claimant_a", "claimant", user=user)
        assert (response.status_code, response.json()) == (403, ROLE), user
    assert api.call("garage_a", "GET", f"/claims/{claim_id}").status_code == 403
    assert api.call("claimant_a", "GET", f"/claims/{claim_id}").status_code == 403

    made = access.link(api, claim_id, "claimant_a", "claimant")
    assert made.status_code == 201, made.text
    assert made.json() == {"claim_id": claim_id, "username": "claimant_a", "relation": "claimant"}
    again = access.link(api, claim_id, "claimant_a", "claimant")
    assert (again.status_code, again.json()) == (200, made.json())
    assert any(
        (e.action, e.outcome, e.target_id) == ("claim.party_linked", "allowed", "claimant_a")
        for e in access.rows_since(db, since)
    )
    assert api.call("claimant_a", "GET", f"/claims/{claim_id}").status_code == 200
