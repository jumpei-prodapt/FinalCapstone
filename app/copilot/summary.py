"""A document's summary, each point citing pages that were read (ADR-076, Q4).

- Who: the analysis roles and the injury handler; anyone else is refused by role before
  the document is read. A medical report is the injury handler's alone: the analysis
  roles get `medical_restricted`, as on GET /documents/{id} (ADR-072).
- What is sent: only the pages intake read (ocr_status done, or not_required for an email
  or a transcript) that kept tokenised text, each as its own third_party_data block, in
  one model call. Other pages are listed in `unread_pages` by the system, never sent.
- What is kept: a point that cites no page, cites a page that was not read or is not in
  the document, or says the claim is rejected (ADR-077) is dropped and counted.
- Investigation notes are never an input (ADR-078): only document pages are read.
"""

from __future__ import annotations

from typing import Any

from pydantic import StrictInt, StrictStr
from sqlalchemy import select

from app import audit
from app.copilot.schemas import DocumentSummaryRunOut, SummaryPointOut
from app.copilot.wording import withheld_rule
from app.db import Database
from app.domain import ANALYSIS_ROLES, DocumentKind, OcrStatus, Role
from app.errors import Forbidden, NotFound
from app.llm.gateway import LLMGateway, LLMHeld, noting_recorded
from app.llm.prompts import JSON_OBJECT, StageReply, ThirdPartyText, build_messages, parse_reply
from app.models import Document, DocumentPage, User
from app.observability import log_event
from app.tracing import SUMMARY_RUN, Tracer

PROMPT_VERSION = "summary-v1"
SUMMARY_ROLES = ANALYSIS_ROLES | {Role.INJURY_HANDLER}
MEDICAL_ROLES = frozenset({Role.INJURY_HANDLER})
READ_STATUSES = (OcrStatus.DONE, OcrStatus.NOT_REQUIRED)
# One model call per document (ADR-076). A document whose read text is longer is held
# rather than cut: a summary of part of a file would look like a summary of all of it (W78).
MAX_DOCUMENT_CHARS = 200_000
MAX_POINT_CHARS = 1_000
MAX_POINTS = 50

SUMMARY_INSTRUCTIONS = (
    "You summarise one document of a motor insurance claim for the claims staff. Each "
    "page you may read is a separate block whose source names the document and the page "
    "number. Write short factual points. Every point must list the page numbers it is "
    "taken from, and only pages you were given; do not guess what other pages say. Do "
    "not judge the claim or say what its outcome is. Reply with JSON only: "
    '{"points": [{"text": str, "pages": [int, ...]}]}.'
)
SUMMARY_TASK = "Summarise the pages of this document below."


class _PointReply(StageReply):
    text: StrictStr | None = None
    pages: list[StrictInt] | None = None


class _SummaryReply(StageReply):
    points: list[_PointReply]


def _deny(db: Database, user: User, reason: str, document_id: str | None) -> Forbidden:
    audit.record_denial(
        db, actor=user.username, action="document.summary", reason=reason, target_id=document_id
    )
    log_event("access.denied", actor=user.username, reason=reason, stage="document.summary")
    return Forbidden(reason)


def summarise(
    db: Database, gateway: LLMGateway, tracer: Tracer, document_id: str, user: User
) -> DocumentSummaryRunOut:
    # The role first: a role that may summarise nothing learns nothing about the document.
    if Role(user.role) not in SUMMARY_ROLES:
        raise _deny(db, user, "role", document_id)
    loaded = _load(db, document_id, user)
    if loaded is None:
        raise _deny(db, user, "medical_restricted", document_id)
    claim_id, page_count, pages = loaded
    read = {
        row.page_no: row.text_tokenised
        for row in pages
        if row.ocr_status in READ_STATUSES and row.text_tokenised and row.text_tokenised.strip()
    }
    read_pages = sorted(read)
    unread_pages = [n for n in range(1, page_count + 1) if n not in read]
    out = DocumentSummaryRunOut(
        status="held",
        reason=None,
        document_id=document_id,
        page_count=page_count,
        read_pages=read_pages,
        unread_pages=unread_pages,
        points=[],
        dropped_points=0,
    )
    with tracer.span(SUMMARY_RUN, claim_id=claim_id or "", prompt_version=PROMPT_VERSION) as span:
        reason = _run(gateway, document_id, read, out)
        # Settled inside the span, so the span says what the response says.
        out.status = "held" if reason is not None else "completed"
        out.reason = reason
        span.set(outcome=out.status, reason=reason or "")
    if reason is not None:
        _record(db, user, claim_id, document_id, "document.summary_held", reason)
        log_event(
            "document.summary_held", claim_id=claim_id or "", actor=user.username, reason=reason
        )
        return out
    _record(db, user, claim_id, document_id, "document.summarised", None)
    log_event("document.summarised", claim_id=claim_id or "", actor=user.username)
    return out


def _load(db: Database, document_id: str, user: User) -> tuple[str | None, int, list[Any]] | None:
    """(claim id, page count, pages) of the document, or None when it is a medical report
    and the user is not the injury handler (its pages are then not read)."""
    with db.session() as session:
        document = session.get(Document, document_id)
        if document is None:
            raise NotFound("document_not_found")
        if document.kind == DocumentKind.MEDICAL_REPORT and Role(user.role) not in MEDICAL_ROLES:
            return None
        pages = session.execute(
            select(DocumentPage.page_no, DocumentPage.ocr_status, DocumentPage.text_tokenised)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_no)
        ).all()
        return document.claim_id, document.page_count, list(pages)


def _run(
    gateway: LLMGateway, document_id: str, read: dict[int, str], out: DocumentSummaryRunOut
) -> str | None:
    """Ask the model and keep the checked points on `out`; the hold's reason, or None."""
    if not read:
        return None  # nothing was read: nothing to summarise, nothing invented
    if sum(len(text) for text in read.values()) > MAX_DOCUMENT_CHARS:
        return "document_too_large"
    try:
        messages = build_messages(
            instructions=SUMMARY_INSTRUCTIONS,
            task=SUMMARY_TASK,
            data=[
                ThirdPartyText(f"document {document_id} page {page}", text)
                for page, text in sorted(read.items())
            ],
        )
        with noting_recorded() as recorded:
            reply = gateway.complete(
                purpose="summary", messages=messages, response_format=JSON_OBJECT
            )
        parsed = parse_reply(reply, _SummaryReply, purpose="summary")
        out.recorded_reply = bool(recorded)
    except LLMHeld as held:
        return held.reason
    for point in parsed.points[:MAX_POINTS]:
        text = point.text.strip() if isinstance(point.text, str) else ""
        pages = point.pages or []
        if (
            not text
            or len(text) > MAX_POINT_CHARS
            or not pages
            or any(page not in read for page in pages)
            or withheld_rule(text) is not None
        ):
            out.dropped_points += 1
            continue
        out.points.append(SummaryPointOut(text=text, pages=sorted(set(pages))))
    out.dropped_points += max(0, len(parsed.points) - MAX_POINTS)
    return None


def _record(
    db: Database,
    user: User,
    claim_id: str | None,
    document_id: str,
    action: str,
    reason: str | None,
) -> None:
    with db.session() as session:
        audit.record(
            session,
            actor=user.username,
            action=action,
            claim_id=claim_id,
            target_id=document_id,
            reason=reason,
        )
