"""Read-only routes the workbench needs and the API did not have (ADR-098).

- GET /claims/{claim_id}/audit: the claim's audit rows (ids, actions, outcomes and reason
  codes only; rows never hold personal values), for the roles that oversee a claim.
  Investigation-note rows only for the investigator (ADR-078).
- GET /claims/{claim_id}/trace (ADR-115): the claim's trace spans with the same audit rows,
  for the same roles. Traces of investigation-note requests only for the investigator.
- GET /audit/security-events (ADR-115): the newest refusals, reveals and approval steps
  across claims, for the same roles, with the same rows left out.
- GET /claims/{claim_id}/investigations: the claim's investigation cases (status and
  reason code), so staff can see why a payout is held.

The role is checked first, before the claim is looked up, so a refused caller learns
nothing about which claims exist; a refusal is a 403 `role` with an audit row. An allowed
read is audited too (`audit.viewed`, `investigation.listed`), and those rows are never
inputs of any stage (app/recommendation.py INPUT_ACTIONS). Annotations are evaluated at
definition time, so the user dependency passed in by app.main resolves without importing it.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Query, Request
from pydantic import BaseModel
from sqlalchemy import or_, select

from app import audit, trace_store
from app.claims import get_claim
from app.db import Database
from app.domain import Role
from app.errors import Forbidden
from app.models import AuditEvent, InvestigationCase, User
from app.observability import log_event
from app.schemas import CLAIM_ID_PATTERN

# Who may read a claim's audit trail: the roles that oversee or investigate a claim.
AUDIT_VIEW_ROLES = frozenset({Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER, Role.INVESTIGATOR})
# Refused rows whose target is what a person typed rather than an id the system made: a
# refused party link stores the username as typed (app/parties.py; NEG-IDOR asserts it),
# which may name no user and may be a phone or account number. The route never returns
# such a target (red line 1). Every other target is a system id (UUID, version, code).
TYPED_TARGET_DENIALS = frozenset({"claim.party_link"})


def _target(event: AuditEvent) -> str | None:
    if event.outcome == audit.DENIED and event.action in TYPED_TARGET_DENIALS:
        return None
    return event.target_id


# Who may see that a claim has investigation cases: staff who handle, approve or
# investigate payouts. Never a party (no tipping off), never intake.
INVESTIGATION_VIEW_ROLES = frozenset(
    {
        Role.ADJUSTER,
        Role.SENIOR_ADJUSTER,
        Role.CLAIMS_MANAGER,
        Role.COMMITTEE,
        Role.INVESTIGATOR,
    }
)


class AuditEventOut(BaseModel):
    seq: int
    ts: str
    actor: str
    action: str
    outcome: str
    target_id: str | None
    reason: str | None


class TraceSpanOut(BaseModel):
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    started_at: str
    duration_ms: int
    status: str
    attributes: dict[str, str | int | float | bool]


class ClaimTraceOut(BaseModel):
    claim_id: str
    spans: list[TraceSpanOut]
    events: list[AuditEventOut]


class SecurityEventOut(AuditEventOut):
    claim_id: str | None


# What counts as a security event besides any refusal: reveals of clear values, payout and
# payee decisions, and investigations being opened.
SECURITY_ACTIONS = frozenset(
    {
        "payee.unmasked",
        "photo.original_viewed",
        "payee.changed",
        "payee.verified",
        "payee.change_approved",
        "payee.change_declined",
        "payment.approved",
        "payment.approval_voided",
        "payment.held",
        "payment.executed",
        "investigation.opened",
    }
)


class InvestigationCaseOut(BaseModel):
    case_id: str
    claim_id: str
    status: str
    reason_code: str
    opened_by: str
    opened_at: datetime


def _db(request: Request) -> Database:
    database: Database = request.app.state.db
    return database


def _authorise(
    db: Database, user: User, allowed: frozenset[Role], action: str, claim_id: str | None = None
) -> None:
    if Role(user.role) not in allowed:
        audit.record_denial(
            db, actor=user.username, action=action, reason="role", claim_id=claim_id
        )
        log_event("access.denied", claim_id=claim_id or "", actor=user.username, reason="role")
        raise Forbidden("role")


def claim_audit(db: Database, claim_id: str, user: User) -> list[AuditEventOut]:
    _authorise(db, user, AUDIT_VIEW_ROLES, "audit.view", claim_id)
    # Notes stay inside the investigation unit (ADR-078): senior adjusters and claims
    # managers oversee the claim but are outside it.
    sees_notes = Role(user.role) is Role.INVESTIGATOR
    with db.session() as session:
        get_claim(session, claim_id)
        rows = [
            _event_out(e)
            for e in session.scalars(
                select(AuditEvent).where(AuditEvent.claim_id == claim_id).order_by(AuditEvent.id)
            )
            if sees_notes or not audit.is_note_activity(e.action)
        ]
        audit.record(session, actor=user.username, action="audit.viewed", claim_id=claim_id)
    return rows


def _event_out(event: AuditEvent) -> AuditEventOut:
    return AuditEventOut(
        seq=event.id,
        ts=event.ts,
        actor=event.actor,
        action=event.action,
        outcome=event.outcome,
        target_id=_target(event),
        reason=event.reason,
    )


def claim_trace(db: Database, claim_id: str, user: User) -> ClaimTraceOut:
    events = claim_audit(db, claim_id, user)  # authorises, checks the claim and audits
    spans = trace_store.claim_spans(db, claim_id)
    if Role(user.role) is not Role.INVESTIGATOR:
        notes = {s.trace_id for s in spans if str(s.attributes.get("route")).endswith("/notes")}
        spans = [s for s in spans if s.trace_id not in notes]
    return ClaimTraceOut(
        claim_id=claim_id,
        spans=[TraceSpanOut.model_validate(s, from_attributes=True) for s in spans],
        events=events,
    )


def security_events(db: Database, limit: int, user: User) -> list[SecurityEventOut]:
    _authorise(db, user, AUDIT_VIEW_ROLES, "audit.view")
    query = select(AuditEvent).where(
        or_(AuditEvent.outcome == audit.DENIED, AuditEvent.action.in_(SECURITY_ACTIONS))
    )
    if Role(user.role) is not Role.INVESTIGATOR:
        query = query.where(AuditEvent.action.not_like(f"{audit.INVESTIGATION_NOTE_PREFIX}%"))
    with db.session() as session:
        rows = [
            SecurityEventOut(**_event_out(e).model_dump(), claim_id=e.claim_id)
            for e in session.scalars(query.order_by(AuditEvent.id.desc()).limit(limit))
        ]
        audit.record(session, actor=user.username, action="audit.viewed")
    return rows


def claim_investigations(db: Database, claim_id: str, user: User) -> list[InvestigationCaseOut]:
    _authorise(db, user, INVESTIGATION_VIEW_ROLES, "investigation.list", claim_id)
    with db.session() as session:
        get_claim(session, claim_id)
        cases = [
            InvestigationCaseOut(
                case_id=c.case_id,
                claim_id=c.claim_id,
                status=c.status,
                reason_code=c.reason_code,
                opened_by=c.opened_by,
                opened_at=c.opened_at,
            )
            for c in session.scalars(
                select(InvestigationCase)
                .where(InvestigationCase.claim_id == claim_id)
                .order_by(InvestigationCase.opened_at, InvestigationCase.case_id)
            )
        ]
        audit.record(session, actor=user.username, action="investigation.listed", claim_id=claim_id)
    return cases


def install(app: FastAPI, current_user: Callable[..., User]) -> None:
    DbDep = Annotated[Database, Depends(_db)]
    UserDep = Annotated[User, Depends(current_user)]
    ClaimId = Annotated[str, Path(pattern=CLAIM_ID_PATTERN)]

    @app.get("/claims/{claim_id}/audit", response_model=list[AuditEventOut])
    def get_claim_audit(claim_id: ClaimId, db: DbDep, user: UserDep) -> list[AuditEventOut]:
        return claim_audit(db, claim_id, user)

    @app.get("/claims/{claim_id}/trace", response_model=ClaimTraceOut)
    def get_claim_trace(claim_id: ClaimId, db: DbDep, user: UserDep) -> ClaimTraceOut:
        return claim_trace(db, claim_id, user)

    @app.get("/audit/security-events", response_model=list[SecurityEventOut])
    def get_security_events(
        db: DbDep, user: UserDep, limit: Annotated[int, Query(ge=1, le=500)] = 100
    ) -> list[SecurityEventOut]:
        return security_events(db, limit, user)

    @app.get("/claims/{claim_id}/investigations", response_model=list[InvestigationCaseOut])
    def list_claim_investigations(
        claim_id: ClaimId, db: DbDep, user: UserDep
    ) -> list[InvestigationCaseOut]:
        return claim_investigations(db, claim_id, user)
