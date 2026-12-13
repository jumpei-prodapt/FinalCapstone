"""Clear bank details, original photos and blurred photos (ADR-073, red line 1).

Entitled to the clear values: the claims manager on any claim, the investigator only on a
claim with an open case on that claim, decided after the claim lock on every request.
Parties are refused by role before anything is read; other staff get `entitlement`.
Both reveals are explicit POSTs with a purpose code, audited, served no-store. Everyone
may see what they may list as the blurred photo (plates and faces, no metadata), which the
redactor produces per request and holds when it is unsure; the original is never served
there.
"""

from __future__ import annotations

from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, payments
from app.claims import lock_claim
from app.damage import Detectors
from app.db import Database
from app.domain import PARTY_ROLES, RevealPurpose, Role, SourceFormat
from app.errors import Conflict, DomainError, Forbidden, NotFound
from app.imaging import RedactionHeld, redact
from app.models import Document, DocumentOriginal, Payee, User
from app.observability import log_event
from app.privacy.tokens import Tokenizer
from app.schemas import UnmaskOut

# Who may ever be entitled; the investigator only while a case on the claim is open.
_REVEAL_ROLES = frozenset({Role.CLAIMS_MANAGER, Role.INVESTIGATOR})
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class _Refused(Exception):
    def __init__(self, error: DomainError) -> None:
        super().__init__(error.code)
        self.error = error


def _entitled(session: Session, user: User, claim_id: str | None) -> bool:
    role = Role(user.role)
    if role is Role.CLAIMS_MANAGER:
        return True
    return (
        role is Role.INVESTIGATOR
        and claim_id is not None
        and payments.open_investigation(session, claim_id)
    )


def _deny(
    db: Database,
    user: User,
    action: str,
    reason: str,
    claim_id: str | None,
    target: str | None,
) -> None:
    audit.record_denial(
        db, actor=user.username, action=action, reason=reason, claim_id=claim_id, target_id=target
    )
    log_event("access.denied", claim_id=claim_id or "", actor=user.username, reason=reason)


def _first_gate(
    db: Database, user: User, action: str, claim_id: str | None, target: str | None
) -> None:
    """Before anything is read: parties by role, roles that are never entitled."""
    role = Role(user.role)
    if role in PARTY_ROLES:
        _deny(db, user, action, "role", claim_id, target)
        raise Forbidden("role")
    if role not in _REVEAL_ROLES:
        _deny(db, user, action, "entitlement", claim_id, target)
        raise Forbidden("entitlement")


# --- bank details ---


def unmask(
    db: Database,
    tokenizer: Tokenizer,
    claim_id: str,
    version: int,
    purpose: RevealPurpose,
    user: User,
) -> UnmaskOut:
    target = f"version:{version}"
    _first_gate(db, user, "payee.unmask", claim_id, target)
    try:
        with db.session() as session:
            lock_claim(session, claim_id)
            if not _entitled(session, user, claim_id):
                raise _Refused(Forbidden("entitlement"))
            payee = session.scalars(
                select(Payee).where(Payee.claim_id == claim_id, Payee.version == version)
            ).first()
            if payee is None:
                raise _Refused(NotFound("payee_version_not_found"))
            out = UnmaskOut(
                claim_id=claim_id,
                payee_version=payee.version,
                account_number=tokenizer.reveal(session, payee.account_token),
                ifsc=tokenizer.reveal(session, payee.ifsc_token),
                account_holder=tokenizer.reveal(session, payee.holder_token),
            )
            audit.record(
                session,
                actor=user.username,
                action="payee.unmasked",
                claim_id=claim_id,
                target_id=f"version:{payee.version}",
                reason=f"purpose:{purpose.value}",
            )
    except _Refused as refused:
        _deny(db, user, "payee.unmask", refused.error.code, claim_id, target)
        raise refused.error from None
    log_event(
        "payee.unmasked", claim_id=claim_id, actor=user.username, reason=f"purpose:{purpose.value}"
    )
    return out


# --- photos ---


@dataclass(frozen=True)
class Picture:
    content: bytes
    media_type: str


def _media_type(content: bytes) -> str:
    """Intake accepts photos as JPEG or PNG; the original goes back as what it is."""
    return "image/png" if content.startswith(_PNG_SIGNATURE) else "image/jpeg"


def _decrypted(session: Session, cipher: Fernet, document_id: str) -> bytes | None:
    ciphertext = session.scalars(
        select(DocumentOriginal.ciphertext).where(DocumentOriginal.document_id == document_id)
    ).first()
    if ciphertext is None:
        return None
    try:
        return cipher.decrypt(ciphertext)
    except InvalidToken:
        return None


def original(
    db: Database, cipher: Fernet, document_id: str, purpose: RevealPurpose, user: User
) -> Picture:
    _first_gate(db, user, "photo.original", None, document_id)
    with db.session() as session:
        document = session.get(Document, document_id)
        if document is None:
            raise NotFound("document_not_found")
        claim_id = document.claim_id
    try:
        with db.session() as session:
            if claim_id is not None:
                lock_claim(session, claim_id)
            if not _entitled(session, user, claim_id):
                raise _Refused(Forbidden("entitlement"))
            document = session.get(Document, document_id)
            if document is None:  # documents are never deleted; kept for the type checker
                raise NotFound("document_not_found")
            if document.source_format is not SourceFormat.PHOTO:
                raise _Refused(Conflict("not_a_photo"))
            content = _decrypted(session, cipher, document_id)
            if content is None:
                raise _Refused(Conflict("image_unreadable"))
            audit.record(
                session,
                actor=user.username,
                action="photo.original_viewed",
                claim_id=claim_id,
                target_id=document_id,
                reason=f"purpose:{purpose.value}",
            )
    except _Refused as refused:
        _deny(db, user, "photo.original", refused.error.code, claim_id, document_id)
        raise refused.error from None
    log_event(
        "photo.original_viewed",
        claim_id=claim_id or "",
        actor=user.username,
        reason=f"purpose:{purpose.value}",
    )
    return Picture(content, _media_type(content))


def blurred(db: Database, cipher: Fernet, detectors: Detectors, document_id: str) -> Picture:
    """The photo as the redactor releases it: plates and faces blurred, JPEG, no metadata.
    Held (409 image_held) when a detector is missing, fails or is unsure, or the photo
    cannot be read; never the original."""
    with db.session() as session:
        document = session.get(Document, document_id)
        if document is None:
            raise NotFound("document_not_found")
        if document.source_format is not SourceFormat.PHOTO:
            raise Conflict("not_a_photo")
        content = _decrypted(session, cipher, document_id)
    if content is None or detectors.plate is None or detectors.face is None:
        raise Conflict("image_held")
    try:
        image = redact(content, plate_detector=detectors.plate, face_detector=detectors.face)
    except RedactionHeld:
        raise Conflict("image_held") from None
    return Picture(image.jpeg, "image/jpeg")
