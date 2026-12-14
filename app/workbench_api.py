"""Read-only routes the workbench needs and the API did not have (ADR-098).

- GET /claims/{claim_id}/audit: the claim's audit rows (ids, actions, outcomes and reason
  codes only; rows never hold personal values), for the roles that oversee a claim.
  Investigation-note rows only for the investigator (ADR-078).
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

from fastapi import Depends, FastAPI, Path, Request
from pydantic import BaseModel
from sqlalchemy import select

from app import audit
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
    db: Database, user: User, allowed: frozenset[Role], action: str, claim_id: str
) -> None:
    if Role(user.role) not in allowed:
        audit.record_denial(
            db, actor=user.username, action=action, reason="role", claim_id=claim_id
        )
        log_event("access.denied", claim_id=claim_id, actor=user.username, reason="role")
        raise Forbidden("role")


def claim_audit(db: Database, claim_id: str, user: User) -> list[AuditEventOut]:
    _authorise(db, user, AUDIT_VIEW_ROLES, "audit.view", claim_id)
    # Notes stay inside the investigation unit (ADR-078): senior adjusters and claims
    # managers oversee the claim but are outside it.
    sees_notes = Role(user.role) is Role.INVESTIGATOR
    with db.session() as session:
        get_claim(session, claim_id)
        rows = [
            AuditEventOut(
                seq=e.id,
                ts=e.ts,
                actor=e.actor,
                action=e.action,
                outcome=e.outcome,
                target_id=_target(e),
                reason=e.reason,
            )
            for e in session.scalars(
                select(AuditEvent).where(AuditEvent.claim_id == claim_id).order_by(AuditEvent.id)
            )
            if sees_notes or not audit.is_note_activity(e.action)
        ]
        audit.record(session, actor=user.username, action="audit.viewed", claim_id=claim_id)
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

    @app.get("/claims/{claim_id}/investigations", response_model=list[InvestigationCaseOut])
    def list_claim_investigations(
        claim_id: ClaimId, db: DbDep, user: UserDep
    ) -> list[InvestigationCaseOut]:
        return claim_investigations(db, claim_id, user)
