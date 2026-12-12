"""Investigation cases. An open case holds every payment on the claim (checked at execution)."""

from __future__ import annotations

import uuid

from app import audit
from app.claims import get_claim
from app.db import Database
from app.domain import ClaimStatus, InvestigationStatus, Role
from app.errors import Forbidden
from app.models import InvestigationCase, User
from app.observability import log_event
from app.schemas import InvestigationOut


def open_case(db: Database, claim_id: str, reason_code: str, user: User) -> InvestigationOut:
    if Role(user.role) != Role.INVESTIGATOR:
        audit.record_denial(
            db, actor=user.username, action="investigation.open", reason="role", claim_id=claim_id
        )
        raise Forbidden("role")
    case_id = str(uuid.uuid4())
    with db.session() as session:
        claim = get_claim(session, claim_id, lock=True)
        session.add(
            InvestigationCase(
                case_id=case_id,
                claim_id=claim_id,
                status=InvestigationStatus.OPEN.value,
                reason_code=reason_code,
                opened_by=user.username,
            )
        )
        claim.status = ClaimStatus.INVESTIGATION
        audit.record(
            session,
            actor=user.username,
            action="investigation.opened",
            claim_id=claim_id,
            target_id=case_id,
            reason=reason_code,
        )
    log_event("investigation.opened", claim_id=claim_id, case_id=case_id, reason=reason_code)
    return InvestigationOut(
        case_id=case_id, claim_id=claim_id, status=InvestigationStatus.OPEN.value
    )
