"""Investigation cases. An open case holds every payment on the claim (checked at execution)."""

from __future__ import annotations

import uuid

from app import audit
from app.claims import lock_claim
from app.db import Database
from app.domain import ClaimStatus, InvestigationStatus, Role
from app.errors import Forbidden
from app.fraud import service as fraud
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
