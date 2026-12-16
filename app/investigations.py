"""Investigation cases. An open case holds every payment on the claim (checked at execution).
An investigator closes a case as cleared, with a reason code (ADR-155); a case that finds
fraud stays open, so its payouts stay held and the next step is a person's (red line 2)."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app import audit
from app.claims import lock_claim
from app.db import Database
from app.domain import ClaimStatus, InvestigationStatus, Role, SignalDismissalReason
from app.errors import Conflict, Forbidden, NotFound
from app.fraud import lifecycle
from app.fraud import service as fraud
from app.fraud.models import InvestigationCitation, InvestigationClosure
from app.models import InvestigationCase, User
from app.observability import log_event
from app.schemas import InvestigationOut


def open_case(
    db: Database, claim_id: str, reason_code: str, user: User, signal_id: str | None = None
) -> InvestigationOut:
    """Open a case; only the investigator may. A cited fraud signal must belong to the same
    claim (else 404 signal_not_found) and not be cited by another case (else 409
    signal_already_cited); nothing is stored then. The citation is kept with the case."""
    if Role(user.role) != Role.INVESTIGATOR:
        audit.record_denial(
            db, actor=user.username, action="investigation.open", reason="role", claim_id=claim_id
        )
        raise Forbidden("role")
    case_id = str(uuid.uuid4())
    with db.session() as session:
        claim = lock_claim(session, claim_id)
        if signal_id is not None:
            fraud.require_citable(session, claim_id, signal_id)
        session.add(
            InvestigationCase(
                case_id=case_id,
                claim_id=claim_id,
                status=InvestigationStatus.OPEN.value,
                reason_code=reason_code,
                opened_by=user.username,
            )
        )
        if signal_id is not None:
            session.flush()
            fraud.record_citation(session, case_id, claim_id, signal_id)
        claim.status = ClaimStatus.INVESTIGATION
        audit.record(
            session,
            actor=user.username,
            action="investigation.opened",
            claim_id=claim_id,
            target_id=case_id,
            reason=reason_code,
        )
        if signal_id is not None:
            audit.record(
                session,
                actor=user.username,
                action="investigation.signal_cited",
                claim_id=claim_id,
                target_id=signal_id,
                reason=reason_code,
            )
    log_event("investigation.opened", claim_id=claim_id, case_id=case_id, reason=reason_code)
    return InvestigationOut(
        case_id=case_id,
        claim_id=claim_id,
        status=InvestigationStatus.OPEN.value,
        signal_id=signal_id,
    )


def close_case(
    db: Database, claim_id: str, case_id: str, reason: SignalDismissalReason, user: User
) -> InvestigationOut:
    """Close an open case of this claim as cleared. Investigator only, and not one who
    proposed or approved a payout on the claim (403, audited). 404 case_not_found, 409
    case_not_open. The signal the case cites is dismissed with the same reason, so the
    copies later checks store stay covered (ADR-155); the claim goes back to in_review
    when no other case on it is open."""
    action = "investigation.close"
    lifecycle.authorise(db, user, action, claim_id, case_id)
    try:
        with db.session() as session:
            claim = lock_claim(session, claim_id)
            if lifecycle.handled_payout(session, claim_id, user.username):
                raise lifecycle.Refused(Forbidden("separation_of_duties"))
            case = session.get(InvestigationCase, case_id)
            if case is None or case.claim_id != claim_id:
                raise lifecycle.Refused(NotFound("case_not_found"))
            if case.status != InvestigationStatus.OPEN.value:
                raise lifecycle.Refused(Conflict("case_not_open"))
            case.status = InvestigationStatus.CLOSED.value
            session.add(
                InvestigationClosure(
                    case_id=case_id, claim_id=claim_id, reason_code=reason, closed_by=user.username
                )
            )
            session.flush()
            audit.record(
                session,
                actor=user.username,
                action="investigation.closed",
                claim_id=claim_id,
                target_id=case_id,
                reason=reason.value,
            )
            signal_id = session.scalars(
                select(InvestigationCitation.signal_id).where(
                    InvestigationCitation.case_id == case_id
                )
            ).first()
            if signal_id is not None:
                lifecycle.record_dismissal(
                    session, claim_id, signal_id, reason, user.username, case_id=case_id
                )
            still_open = session.scalars(
                select(InvestigationCase.case_id).where(
                    InvestigationCase.claim_id == claim_id,
                    InvestigationCase.status == InvestigationStatus.OPEN.value,
                )
            ).first()
            if still_open is None and claim.status == ClaimStatus.INVESTIGATION:
                claim.status = ClaimStatus.IN_REVIEW
    except lifecycle.Refused as refused:
        lifecycle.refuse(db, user, action, claim_id, case_id, refused.error)
    log_event("investigation.closed", claim_id=claim_id, case_id=case_id, reason=reason.value)
    return InvestigationOut(
        case_id=case_id,
        claim_id=claim_id,
        status=InvestigationStatus.CLOSED.value,
        signal_id=signal_id,
    )
