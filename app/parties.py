"""Claimants and garages: the link staff make, and the narrow read-only views it opens
(ADR-071, ADR-072).

No link, no access. A party asking for a claim, document or payment it is not linked to,
or for one that does not exist, gets the same 403 `not_a_party`, so the answer is no
oracle; every refusal is audited with the probed id. On a claim it is linked to, a
document outside its list (a scan, a medical report, and for a garage anything but a
photo) is 403 `restricted_document` with the channel to ask, the same body for every
such kind. The views carry no token, reserve, approver, warning or free text.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, payments
from app.claims import get_claim, lock_claim
from app.db import Database
from app.domain import (
    FORMAT_INTAKE_KIND,
    PARTY_LINK_ROLES,
    PARTY_ROLES,
    DocumentKind,
    DocumentLink,
    PartyRelation,
    Role,
    SourceFormat,
)
from app.errors import Conflict, DomainError, Forbidden, NotFound
from app.models import Claim, ClaimParty, Document, PaymentRequest, User
from app.observability import log_event
from app.schemas import (
    ClaimSummaryOut,
    PartyClaimOut,
    PartyDocumentOut,
    PartyLinkIn,
    PartyLinkOut,
    PartyPaymentOut,
)

NOT_A_PARTY = "not_a_party"
RESTRICTED = "restricted_document"
# Where a party is sent for a document it may not see (ADR-072).
RESTRICTED_CHANNEL = "injury_desk"

# What each party may list, by how the document reached us (ADR-071). A medical report is
# never listed, whatever its format.
_LISTABLE: dict[Role, frozenset[SourceFormat]] = {
    Role.CLAIMANT: frozenset(
        {SourceFormat.JSON, SourceFormat.EMAIL, SourceFormat.TRANSCRIPT, SourceFormat.PHOTO}
    ),
    Role.GARAGE: frozenset({SourceFormat.PHOTO}),
}
_RELATION_ROLE = {PartyRelation.CLAIMANT: Role.CLAIMANT, PartyRelation.GARAGE: Role.GARAGE}
_ROLE_RELATION = {role: relation for relation, role in _RELATION_ROLE.items()}


class _Refused(Exception):
    def __init__(self, error: DomainError) -> None:
        super().__init__(error.code)
        self.error = error


def is_party(user: User) -> bool:
    return Role(user.role) in PARTY_ROLES


def _deny(
    db: Database,
    user: User,
    action: str,
    reason: str,
    *,
    claim_id: str | None = None,
    target_id: str | None = None,
) -> None:
    audit.record_denial(
        db,
        actor=user.username,
        action=action,
        reason=reason,
        claim_id=claim_id,
        target_id=target_id,
    )
    log_event("access.denied", claim_id=claim_id or "", actor=user.username, reason=reason)


def not_a_party(
    db: Database, user: User, action: str, *, claim_id: str | None = None, target: str | None = None
) -> Forbidden:
    _deny(db, user, action, NOT_A_PARTY, claim_id=claim_id, target_id=target)
    return Forbidden(NOT_A_PARTY)


def restricted(db: Database, user: User, action: str, document: PartyDocument) -> Forbidden:
    _deny(db, user, action, RESTRICTED, claim_id=document.claim_id, target_id=document.document_id)
    return Forbidden(RESTRICTED, {"channel": RESTRICTED_CHANNEL})


def _link_condition(user: User) -> ColumnElement[bool] | None:
    """The user's links with the relation that matches their role today."""
    relation = _ROLE_RELATION.get(Role(user.role))
    if relation is None:
        return None
    return (ClaimParty.username == user.username) & (ClaimParty.relation == relation.value)


def _linked(session: Session, claim_id: str, user: User) -> bool:
    condition = _link_condition(user)
    if condition is None:
        return False
    found = session.scalars(
        select(ClaimParty.id).where(ClaimParty.claim_id == claim_id, condition)
    ).first()
    return found is not None


def require_linked_claim(db: Database, user: User, claim_id: str, action: str) -> None:
    with db.session() as session:
        linked = _linked(session, claim_id, user)
    if not linked:
        raise not_a_party(db, user, action, claim_id=claim_id)


# --- the link ---


def link(db: Database, claim_id: str, body: PartyLinkIn, user: User) -> tuple[PartyLinkOut, bool]:
    """Tie a claimant or garage user to a claim, in one transaction under the claim lock.
    Returns (link, created). Refusals change nothing and are audited."""
    if Role(user.role) not in PARTY_LINK_ROLES:
        _deny(db, user, "claim.party_link", "role", claim_id=claim_id)
        raise Forbidden("role")
    out = PartyLinkOut(claim_id=claim_id, username=body.username, relation=body.relation.value)
    try:
        with db.session() as session:
            lock_claim(session, claim_id)
            party = session.scalars(select(User).where(User.username == body.username)).first()
            refusal = _link_refusal(party, body.relation)
            if refusal is not None:
                raise _Refused(
                    NotFound(refusal) if refusal == "user_not_found" else Conflict(refusal)
                )
            existing = _existing_link(session, claim_id, body.username)
            if existing is not None:
                if existing != body.relation.value:
                    raise _Refused(Conflict("party_role_mismatch"))
                return out, False
            session.add(
                ClaimParty(
                    claim_id=claim_id,
                    username=body.username,
                    relation=body.relation.value,
                    linked_by=user.username,
                )
            )
            session.flush()
            audit.record(
                session,
                actor=user.username,
                action="claim.party_linked",
                claim_id=claim_id,
                target_id=body.username,
                reason=body.relation.value,
            )
    except _Refused as refused:
        code = refused.error.code
        # A name that matches no user is only what was typed (it could be a phone or account
        # number): not stored (red line 1). An existing user's name is a system identifier.
        target = None if code == "user_not_found" else body.username
        _deny(db, user, "claim.party_link", code, claim_id=claim_id, target_id=target)
        raise refused.error from None
    except IntegrityError:
        # Only the same link, made by a racing request, counts as done; anything else is
        # a real error and goes to the generic handler.
        with db.session() as session:
            if _existing_link(session, claim_id, body.username) != body.relation.value:
                raise
        return out, False
    log_event("claim.party_linked", claim_id=claim_id, actor=user.username)
    return out, True


def _existing_link(session: Session, claim_id: str, username: str) -> str | None:
    return session.scalars(
        select(ClaimParty.relation).where(
            ClaimParty.claim_id == claim_id, ClaimParty.username == username
        )
    ).first()


def _link_refusal(party: User | None, relation: PartyRelation) -> str | None:
    if party is None:
        return "user_not_found"
    if party.role != _RELATION_ROLE[relation].value:
        return "party_role_mismatch"
    if not party.active:
        return "user_inactive"
    return None


# --- claims ---


def claims_of(db: Database, user: User) -> list[ClaimSummaryOut]:
    condition = _link_condition(user)
    if condition is None:
        return []
    with db.session() as session:
        rows = session.execute(
            select(Claim.claim_id, Claim.status)
            .where(exists().where(ClaimParty.claim_id == Claim.claim_id, condition))
            .order_by(Claim.claim_id)
        ).all()
        return [ClaimSummaryOut(claim_id=row.claim_id, status=row.status.value) for row in rows]


def claim_view(db: Database, user: User, claim_id: str) -> PartyClaimOut:
    require_linked_claim(db, user, claim_id, "claim.view")
    with db.session() as session:
        claim = get_claim(session, claim_id)
        return PartyClaimOut(
            claim_id=claim.claim_id,
            status=claim.status.value,
            incident_date=claim.incident_date,
            reported_date=claim.reported_date,
            incident_type=claim.incident_type,
        )


# --- documents ---


@dataclass(frozen=True)
class PartyDocument:
    document_id: str
    claim_id: str | None
    kind: DocumentKind
    source_format: SourceFormat
    view: PartyDocumentOut


def listable(user: User, kind: DocumentKind, source_format: SourceFormat) -> bool:
    if kind is DocumentKind.MEDICAL_REPORT:
        return False
    return source_format in _LISTABLE.get(Role(user.role), frozenset())


def _document_out(document: Document) -> PartyDocumentOut:
    return PartyDocumentOut(
        document_id=document.document_id,
        kind=FORMAT_INTAKE_KIND[document.source_format].value,
        received_at=document.received_at,
        page_count=document.page_count,
    )


def documents_of(db: Database, user: User, claim_id: str) -> list[PartyDocumentOut]:
    require_linked_claim(db, user, claim_id, "document.view")
    with db.session() as session:
        rows = session.scalars(
            select(Document)
            .where(Document.claim_id == claim_id, Document.link == DocumentLink.ATTACHED)
            .order_by(Document.received_at, Document.document_id)
        ).all()
        return [_document_out(d) for d in rows if listable(user, d.kind, d.source_format)]


def document(
    db: Database, user: User, document_id: str, action: str, *, photo_only: bool = False
) -> PartyDocument:
    """The document if the party may see it; else not_a_party (not linked, or no such
    document) or restricted_document (linked, but not on its list), audited."""
    with db.session() as session:
        row = session.get(Document, document_id)
        found = (
            None
            if row is None or row.claim_id is None or not _linked(session, row.claim_id, user)
            else PartyDocument(
                row.document_id, row.claim_id, row.kind, row.source_format, _document_out(row)
            )
        )
    if found is None:
        raise not_a_party(db, user, action, target=document_id)
    allowed = listable(user, found.kind, found.source_format) and (
        not photo_only or found.source_format is SourceFormat.PHOTO
    )
    if not allowed:
        raise restricted(db, user, action, found)
    return found


def document_view(db: Database, user: User, document_id: str) -> PartyDocumentOut:
    return document(db, user, document_id, "document.view").view


# --- payments (claimants only: a garage is not the payee, ADR-071) ---


def _payment_out(payment: PaymentRequest, executed: bool) -> PartyPaymentOut:
    return PartyPaymentOut(
        payment_id=payment.payment_id,
        claim_id=payment.claim_id,
        amount=str(payment.amount),
        currency=payment.currency,
        status=payment.status.value,
        executed=executed,
    )


def payments_of(db: Database, user: User, claim_id: str) -> list[PartyPaymentOut]:
    require_linked_claim(db, user, claim_id, "payment.view")
    with db.session() as session:
        # Status and execution in one statement, as the staff view (review F15).
        rows = payments.with_execution(session, PaymentRequest.claim_id == claim_id)
        return [_payment_out(payment, executed) for payment, executed in rows]


def payment_view(db: Database, user: User, payment_id: str) -> PartyPaymentOut:
    with db.session() as session:
        rows = payments.with_execution(session, PaymentRequest.payment_id == payment_id)
        if rows and _linked(session, rows[0][0].claim_id, user):
            return _payment_out(*rows[0])
    raise not_a_party(db, user, "payment.view", target=payment_id)
