"""Damage assessment from a claim's photos (ADR-046, ADR-047).

POST /claims/{id}/damage redacts every photo attached to the claim (plates and faces
blurred, metadata removed, app/imaging), then sends each redacted photo once to the model
through the LLM gateway (`purpose="damage"`) and reads back the damaged parts.

The run is all or nothing, and fail-closed:
- if any photo is held by the redactor (a detector failed or was unsure, no plate found,
  an unreadable photo), the whole run is held and no photo is sent: every photo is
  redacted before the first call;
- a hold from the gateway (model down, a reply holding a clear value, a reply that is not
  the schema) holds the run too, and nothing from it is returned.

The detectors are read from `app.state` for every run, like the LLM transport, so tests
can replace them. Logs and audit rows carry the claim id, the actor and a reason code
only. Nothing is stored and the claim's status never changes; model calls happen outside
any database transaction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, claims
from app.db import Database
from app.domain import DocumentLink, SourceFormat
from app.errors import Conflict
from app.imaging import Detector, RedactedImage, RedactionHeld, redact
from app.llm.gateway import LLMGateway, LLMHeld
from app.llm.prompts import JSON_OBJECT, DamageItemReply, DamageReply, build_messages, parse_reply
from app.models import Document, DocumentOriginal, User
from app.observability import log_event
from app.schemas import DamageOut, DamageRunOut, PhotoDamageOut

PROMPT_VERSION = "damage-v1"
SEVERITIES = frozenset({"minor", "moderate", "severe"})
# A part or damage type as the model may name it: a short lower-case code or phrase.
CODE = re.compile(r"[a-z][a-z0-9_ \-]{0,39}")
MAX_DAMAGES_PER_PHOTO = 30

DAMAGE_INSTRUCTIONS = (
    "You assess visible damage to a vehicle in one photo for a motor insurance claim in "
    "India. Number plates and faces in the photo are blurred on purpose; do not try to read "
    "or guess them. Report only damage you can see. For each damaged part give the part "
    "(for example rear_bumper, tail_lamp, boot_lid, front_door_left), the damage type (dent, "
    "scratch, crack, broken, missing, deformation) and the severity (minor, moderate or "
    "severe), all in lower-case snake case. Answer with one JSON object only: "
    '{"damages": [{"part": str, "type": str, "severity": str}]}. If no damage is visible, '
    'answer {"damages": []}.'
)
DAMAGE_TASK = "Assess the damage visible in the attached photo."


@dataclass(frozen=True)
class Detectors:
    plate: Detector
    face: Detector


@dataclass(frozen=True)
class _Photo:
    document_id: str
    content: bytes


def run(
    db: Database,
    gateway: LLMGateway,
    cipher: Fernet,
    detectors: Detectors,
    claim_id: str,
    user: User,
) -> DamageRunOut:
    with db.session() as session:
        claims.get_claim(session, claim_id)
        photos = _photos(session, cipher, claim_id)
    if not photos:
        raise Conflict("no_photos")
    try:
        redacted = [(photo.document_id, _redacted(photo, detectors)) for photo in photos]
        assessed = [
            PhotoDamageOut(document_id=document_id, damages=_assess(gateway, image))
            for document_id, image in redacted
        ]
    except (RedactionHeld, LLMHeld) as held:
        return _held(db, claim_id, user, held.reason)
    with db.session() as session:
        audit.record(session, actor=user.username, action="damage.completed", claim_id=claim_id)
    log_event(
        "damage.completed",
        claim_id=claim_id,
        actor=user.username,
        outcome="completed",
        prompt_version=PROMPT_VERSION,
    )
    return DamageRunOut(claim_id=claim_id, status="completed", reason=None, photos=assessed)


def _photos(session: Session, cipher: Fernet, claim_id: str) -> list[_Photo]:
    """Every photo attached to the claim, decrypted, in the order received."""
    rows = session.execute(
        select(Document.document_id, DocumentOriginal.ciphertext)
        .join(DocumentOriginal, DocumentOriginal.document_id == Document.document_id)
        .where(
            Document.claim_id == claim_id,
            Document.link == DocumentLink.ATTACHED,
            Document.source_format == SourceFormat.PHOTO,
        )
        .order_by(Document.received_at, Document.document_id)
    )
    return [_Photo(row.document_id, cipher.decrypt(row.ciphertext)) for row in rows]


def _redacted(photo: _Photo, detectors: Detectors) -> RedactedImage:
    return redact(photo.content, plate_detector=detectors.plate, face_detector=detectors.face)


def _assess(gateway: LLMGateway, image: RedactedImage) -> list[DamageOut]:
    messages = build_messages(instructions=DAMAGE_INSTRUCTIONS, task=DAMAGE_TASK, data=[])
    reply = gateway.complete(
        purpose="damage", messages=messages, response_format=JSON_OBJECT, images=[image]
    )
    parsed = parse_reply(reply, DamageReply, purpose="damage")
    damages = [d for d in (_checked(item) for item in parsed.damages) if d is not None]
    return damages[:MAX_DAMAGES_PER_PHOTO]


def _checked(item: DamageItemReply) -> DamageOut | None:
    """The damage as the system accepts it: part and type as short codes, else dropped;
    a severity outside the scale becomes unclear."""
    part = _code(item.part)
    kind = _code(item.type)
    if part is None or kind is None:
        return None
    severity = (item.severity or "").strip().lower()
    return DamageOut(
        part=part, type=kind, severity=severity if severity in SEVERITIES else "unclear"
    )


def _code(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    code = value.strip().lower()
    return code if CODE.fullmatch(code) else None


def _held(db: Database, claim_id: str, user: User, reason: str) -> DamageRunOut:
    with db.session() as session:
        audit.record(
            session, actor=user.username, action="damage.held", claim_id=claim_id, reason=reason
        )
    log_event("damage.held", claim_id=claim_id, actor=user.username, reason=reason)
    return DamageRunOut(claim_id=claim_id, status="held", reason=reason, photos=[])
