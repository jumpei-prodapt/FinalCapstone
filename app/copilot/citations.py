"""Opening a copilot citation (ADR-130): a page of this claim's document, or a clause of
the wording in force for this claim. Read-only; authorisation is decided here on every
call, never in the screen.

A citation is the model's output, so opening one checks everything again:

- staff roles only, as `GET /documents/{document_id}` (403 `role`, audited);
- the document belongs to this claim and is attached to it (else 404
  `document_not_found`, the same answer as a document that does not exist, so another
  claim's ids are not confirmed);
- a medical report's text only for the injury handler (403 `medical_restricted`,
  audited, ADR-072);
- the page exists (404 `page_not_found`), and its OCR status decides what is shown: a
  page that was not read is `not_readable` with no text, never filled in;
- a clause comes from the wording this claim is checked against (ADR-104); with no
  wording the reason code is returned (404 `wording_not_found` with `reason`).

Responses carry ids, codes and tokenised text only.
"""

from __future__ import annotations

from app import audit
from app.claim_wording import wording_for
from app.claims import get_claim
from app.copilot.schemas import CitedClauseOut, CitedPageOut
from app.db import Database
from app.domain import MEDICAL_READ_ROLES, STAFF_ROLES, DocumentKind, DocumentLink, OcrStatus, Role
from app.errors import Forbidden, NotFound
from app.models import Document, DocumentPage, User
from app.observability import log_event
from app.wordings import clauses_by_code

# A page counts as read when intake read it (ADR-076, as document summaries do).
READ_STATUSES = (OcrStatus.DONE, OcrStatus.NOT_REQUIRED)
CITATION_ROLES = STAFF_ROLES


def _require_staff(db: Database, user: User, action: str, claim_id: str, target: str) -> None:
    if Role(user.role) in CITATION_ROLES:
        return
    audit.record_denial(
        db, actor=user.username, action=action, reason="role", claim_id=claim_id, target_id=target
    )
    log_event("access.denied", claim_id=claim_id, actor=user.username, reason="role", stage=action)
    raise Forbidden("role")


def page(db: Database, claim_id: str, document_id: str, page_no: int, user: User) -> CitedPageOut:
    _require_staff(db, user, "document.view", claim_id, document_id)
    with db.session() as session:
        get_claim(session, claim_id)  # 404 claim_not_found
        document = session.get(Document, document_id)
        if (
            document is None
            or document.claim_id != claim_id
            or document.link is not DocumentLink.ATTACHED
        ):
            raise NotFound("document_not_found")
        medical = document.kind is DocumentKind.MEDICAL_REPORT
        restricted = medical and Role(user.role) not in MEDICAL_READ_ROLES
        if not restricted:
            row = session.get(DocumentPage, (document_id, page_no))
            if row is None:
                raise NotFound("page_not_found")
            readable = row.ocr_status in READ_STATUSES
            return CitedPageOut(
                claim_id=claim_id,
                document_id=document_id,
                kind=document.kind.value,
                page=page_no,
                page_count=document.page_count,
                ocr_status=row.ocr_status.value,
                state="readable" if readable else "not_readable",
                text=row.text_tokenised if readable else None,
            )
    audit.record_denial(
        db,
        actor=user.username,
        action="document.view",
        reason="medical_restricted",
        claim_id=claim_id,
        target_id=document_id,
    )
    log_event("access.denied", claim_id=claim_id, actor=user.username, reason="medical_restricted")
    raise Forbidden("medical_restricted")


def clause(db: Database, claim_id: str, clause_code: str, user: User) -> CitedClauseOut:
    _require_staff(db, user, "policy_wording.view", claim_id, clause_code)
    with db.session() as session:
        claim = get_claim(session, claim_id)
        wording, missing = wording_for(session, claim)
        if wording is None:
            raise NotFound("wording_not_found", {"reason": missing or "unknown"})
        found = clauses_by_code(session, wording.id).get(clause_code)
        if found is None:
            raise NotFound("clause_not_found")
        return CitedClauseOut(
            claim_id=claim_id,
            wording=f"{wording.product_code} {wording.version}",
            clause_code=found.clause_code,
            kind=found.kind.value,
            title=found.title,
            text=found.text,
            page_start=found.page_start,
            page_end=found.page_end,
        )
