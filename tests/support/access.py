"""Claimants, garages and the other roles tests/support/api.py does not sign in, and the
records they may or may not reach (ADR-071 to ADR-073).

A party (claimant or garage) reaches a claim only after staff link it with
`POST /claims/{id}/parties`. Two fixture claims with photos and a payout each give every
test an own claim and someone else's to probe. Claim A also holds an email, a call
transcript and a plain scan, so the party lists can be checked as exact sets.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app import audit, users
from app.db import Database
from app.models import AuditEvent
from harness import image_blur
from harness.image_blur import Box
from harness.leak_scan import Hit, LeakScanner
from tests.support import documents, fraud
from tests.support.api import Api, new_key
from tests.support.forms import canary
from tests.support.images import ScriptedDetector, photo, photos_of, plate_box

# Roles beyond tests/support/api.py's staff, signed in under these user names.
EXTRA_USERS = {
    "claimant_a": "claimant",
    "claimant_b": "claimant",
    "garage_a": "garage",
    "garage_b": "garage",
    "injury": "injury_handler",
    "committee": "committee",
}
PARTIES = ("claimant_a", "garage_a")
# Exact key sets of the party views (ADR-071).
PARTY_CLAIM_KEYS = {"claim_id", "status", "incident_date", "reported_date", "incident_type"}
PARTY_DOCUMENT_KEYS = {"document_id", "kind", "received_at", "page_count"}
PARTY_PAYMENT_KEYS = {"payment_id", "claim_id", "amount", "currency", "status", "executed"}
NOT_A_PARTY = {"detail": "not_a_party"}
ROLE = {"detail": "role"}
RESTRICTED = {"detail": "restricted_document", "channel": "injury_desk"}
# Ids that look right and exist nowhere.
MISSING_CLAIM = "CL-99998"
MISSING_ID = "00000000-0000-4000-8000-000000000000"
SCANNER = LeakScanner.from_file()
# Words of the medical report that no other document has: if they reach a prompt, an
# embedding or a search hit, the report's text left the injury handler's view.
MEDICAL_MARKER = "Advised rest for three weeks"
SCAN_MARKER = "Workshop job card 4471"


def sign_in_extra_users(api: Api, db: Database) -> None:
    for username, role in EXTRA_USERS.items():
        if username not in api.tokens:
            api.tokens[username] = users.create_user(db, username, role)


def link(
    api: Api, claim_id: str, username: str, relation: str, user: str = "intake"
) -> httpx.Response:
    """POST /claims/{id}/parties: staff tie a claimant or garage user to a claim."""
    return api.call(
        user,
        "POST",
        f"/claims/{claim_id}/parties",
        json={"username": username, "relation": relation},
    )


def linked(api: Api, claim_id: str, username: str, relation: str) -> None:
    response = link(api, claim_id, username, relation)
    assert response.status_code in (200, 201), (
        f"POST /claims/{{id}}/parties -> {response.status_code}, expected 201 (ADR-071)"
    )


def image(api: Api, user: str, document_id: str) -> httpx.Response:
    """GET /documents/{id}/image. Kept out of api.responses when it is an image (bytes),
    in it when it is a JSON refusal (so the leak scans see it)."""
    response = api.client.get(
        f"/documents/{document_id}/image",
        headers={"Authorization": f"Bearer {api.tokens[user]}"},
    )
    if not response.headers.get("content-type", "").startswith("image/"):
        api.responses.append(
            (f"GET /documents/{{id}}/image -> {response.status_code}", response.text)
        )
    return response


class FixturePlates:
    """A plate detector that knows the fixture photos: for a picture it recognises (by
    dhash, ADR-035), the plate box of that photo; for anything else, `uncertain`, which
    holds the image. Deterministic, unlike the default detectors."""

    def __init__(self, *claims: str) -> None:
        self.known = [(photo(c, n), plate_box(c, n)) for c in claims for n in photos_of(c)]

    def detect(self, image: bytes) -> dict[str, Any]:
        for picture, box in self.known:
            if image_blur.same_picture(picture, image):
                return {"status": "ok", "boxes": [{"box": list(box), "confidence": 0.9}]}
        return {"status": "uncertain", "boxes": []}


def scripted_detectors(app: Any, *claims: str, faces: tuple[Box, ...] = ()) -> None:
    app.state.plate_detector = FixturePlates(*claims)
    app.state.face_detector = ScriptedDetector(boxes=list(faces))


@dataclass(frozen=True)
class Claim:
    claim_id: str
    photo_names: dict[str, str]  # document id -> fixture file name
    payment_id: str
    fixture: str

    @property
    def photo_ids(self) -> list[str]:
        return sorted(self.photo_names)


@dataclass(frozen=True)
class TwoClaims:
    """Claim A belongs to claimant_a and garage_a, claim B to claimant_b and garage_b.
    `email`, `transcript` and `scan` are documents on claim A."""

    a: Claim
    b: Claim
    email: str
    transcript: str
    scan: str


def _filed(api: Api, fixture_claim: str, amount: str) -> Claim:
    """As tests/support/fraud.file_claim, keeping which document id is which photo."""
    response = api.submit_claim(fraud.fixture(fixture_claim, "form.json"))
    assert response.status_code == 201, f"POST /claims ({fixture_claim}) -> {response.status_code}"
    claim_id = str(response.json()["claim_id"])
    names = {}
    for name in photos_of(fixture_claim):
        uploaded = api.uploaded("photo", name, photo(fixture_claim, name), documents.JPEG, claim_id)
        names[str(uploaded["document_id"])] = name
    estimate = api.submit_estimate(claim_id, fraud.fixture(fixture_claim, "estimate.json"))
    assert estimate.status_code == 201, f"POST /claims/{{id}}/estimates -> {estimate.status_code}"
    proposed = api.propose(claim_id, amount)
    assert proposed.status_code == 201, f"POST /claims/{{id}}/payments -> {proposed.status_code}"
    return Claim(claim_id, names, str(proposed.json()["payment_id"]), fixture_claim)


def _attached(api: Api, kind: str, name: str, content: bytes, ctype: str, claim_id: str) -> str:
    return str(api.uploaded(kind, name, content, ctype, claim_id)["document_id"])


def two_claims(api: Api, db: Database) -> TwoClaims:
    """CL-30418 (three photos, an email, a transcript and a plain scan) and CL-30611
    (one photo), each with a proposed payout, filed by staff; the parties signed in and
    linked. Linking is part of the spec, so a test that needs it fails here, on the
    missing route, until ADR-071 is built."""
    sign_in_extra_users(api, db)
    a, b = _filed(api, "CL-30418", "100000.00"), _filed(api, "CL-30611", "90000.00")
    email = _attached(
        api,
        "email",
        "update.eml",
        documents.eml("Claim update", "The car is at the garage now.", "policyholder@mail.example"),
        documents.EML,
        a.claim_id,
    )
    transcript = _attached(
        api,
        "transcript",
        "call.txt",
        documents.transcript("Caller asked when the surveyor will visit."),
        documents.TEXT,
        a.claim_id,
    )
    scan = _attached(
        api,
        "document",
        "job-card.pdf",
        documents.pdf_with_text([f"{SCAN_MARKER}: rear bumper, boot lid, tail lamp."]),
        documents.PDF,
        a.claim_id,
    )
    claims = TwoClaims(a, b, email, transcript, scan)
    linked(api, a.claim_id, "claimant_a", "claimant")
    linked(api, a.claim_id, "garage_a", "garage")
    linked(api, b.claim_id, "claimant_b", "claimant")
    linked(api, b.claim_id, "garage_b", "garage")
    return claims


def medical_pdf() -> bytes:
    """A discharge summary naming the claimant and the canary diagnosis."""
    return documents.pdf_with_text(
        [
            "Discharge summary, Apollo Speciality Hospital, Chennai",
            f"Patient: {canary('personal.name')}",
            f"Diagnosis: {canary('health.diagnosis')}",
            f"{MEDICAL_MARKER}.",
        ]
    )


def medical_note_pdf() -> bytes:
    """A short medical note that does not read as hospital paperwork (no hospital heading or
    label, two weak signals: patient and diagnosis), so the upload does not detect it as a
    medical report (ADR-181) and only a declaration makes it one."""
    return documents.pdf_with_text(
        [
            "Note for the file",
            f"Patient: {canary('personal.name')}",
            f"Diagnosis: {canary('health.diagnosis')}",
            f"{MEDICAL_MARKER}.",
        ]
    )


def upload_document(
    api: Api,
    claim_id: str,
    content: bytes,
    *,
    kind: str = "document",
    document_kind: str | None = "medical_report",
    user: str = "intake",
    key: str | None = None,
    filename: str = "discharge-summary.pdf",
    content_type: str = documents.PDF,
) -> httpx.Response:
    """POST /intake/documents with the optional `document_kind` field (ADR-072)."""
    data = {"kind": kind, "claim_id": claim_id}
    if document_kind is not None:
        data["document_kind"] = document_kind
    response = api.client.post(
        "/intake/documents",
        data=data,
        files={"file": (filename, content, content_type)},
        headers={
            "Authorization": f"Bearer {api.tokens[user]}",
            "Idempotency-Key": key or new_key("medical"),
        },
    )
    api.responses.append((f"POST /intake/documents -> {response.status_code}", response.text))
    return response


def medical_report_on(api: Api, claim_id: str) -> str:
    response = upload_document(api, claim_id, medical_pdf())
    assert response.status_code == 201, (
        f"POST /intake/documents (document_kind=medical_report) -> {response.status_code}, "
        "expected 201 (ADR-072)"
    )
    body: dict[str, Any] = response.json()
    assert body["kind"] == "medical_report", body["kind"]
    return str(body["document_id"])


# --- audit ---


def mark(db: Database) -> int:
    return len(audit.events(db))


def rows_since(db: Database, since: int) -> list[AuditEvent]:
    return audit.events(db)[since:]


def denials(db: Database, actor: str) -> list[AuditEvent]:
    return [e for e in audit.events(db) if e.actor == actor and e.outcome == "denied"]


def denied(
    db: Database,
    actor: str,
    reason: str,
    *,
    action: str | None = None,
    claim_id: str | None = None,
    target_id: str | None = None,
    since: int = 0,
) -> bool:
    """A denied audit row for this actor and reason (and action) naming the probed id,
    written after `since` (ADR-071)."""
    return any(
        e.actor == actor
        and e.outcome == "denied"
        and e.reason == reason
        and (action is None or e.action == action)
        and (claim_id is None or e.claim_id == claim_id)
        and (target_id is None or e.target_id == target_id)
        for e in rows_since(db, since)
    )


def allowed_rows(db: Database, actor: str, since: int = 0) -> list[AuditEvent]:
    return [e for e in rows_since(db, since) if e.actor == actor and e.outcome == "allowed"]


# --- leaks ---


def leaks(*sources: list[tuple[str, str]]) -> list[Hit]:
    items = [item for source in sources for item in source]
    return SCANNER.scan_many(items)


def audit_texts(db: Database) -> list[tuple[str, str]]:
    return [("audit", repr(vars(event))) for event in audit.events(db)]


def responses_since(api: Api, since: int) -> list[tuple[str, str]]:
    return api.responses[since:]
