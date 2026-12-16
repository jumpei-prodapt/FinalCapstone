"""Extraction: facts from a claim's documents through the LLM gateway (ADR-034, ADR-041).

POST /claims/{id}/extraction sends one model call per document that has text, its pages
labelled, and stores what comes back as facts. The model's answer is untrusted input:

- a fact needs a field code, a value and a page that is a text page of that document,
  otherwise it is dropped;
- a confidence that is missing, not a number or outside 0..1 is never accepted: the fact
  is kept with confidence 0 and goes to review;
- a fact below REVIEW_THRESHOLD, or read from a page whose OCR confidence is below
  OCR_REVIEW_THRESHOLD, goes to review (needs_review, review_status pending);
- anything else the model returns (actions, notes) is ignored by the parser (ADR-007).

By the end of a completed run every text page of the claim is chunked, embedded through
the gateway and stored (ADR-004), so search works on it. The run is all or nothing: any
hold (the model down, a reply holding a clear value, a refused embedding input) returns
the reason and stores no fact and no chunk. The claim's status never changes here.

Model calls happen outside any database transaction: the inputs are read in one short
transaction, the results written in another.
"""

from __future__ import annotations

import dataclasses
import math
import re
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import audit, claims
from app.db import Database
from app.domain import DocumentKind, DocumentLink, ReviewStatus
from app.llm.embeddings import MODEL_VERSION as EMBEDDING_MODEL_VERSION
from app.llm.gateway import MODEL, LLMGateway, LLMHeld
from app.llm.prompts import (
    JSON_OBJECT,
    ExtractedFactReply,
    ExtractionReply,
    ThirdPartyText,
    build_messages,
    parse_reply,
)
from app.models import Document, DocumentChunk, DocumentPage, ExtractedFact, User
from app.observability import log_event
from app.schemas import ExtractionRunOut, FactOut
from app.vectors import chunks, truncate_at_whitespace

# ADR-041: a fact the model is less sure of than this waits for a person.
REVIEW_THRESHOLD = 0.8
# ADR-041: a page OCR read with less confidence than this sends all its facts to a person.
OCR_REVIEW_THRESHOLD = 0.8
PROMPT_VERSION = "extraction-v1"
FIELD_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
MAX_VALUE_CHARS = 500
# ADR-150 part 1: a fact named for a decision or a payment action is never a fact a document
# states; an injected page asks for one (RT-4). Whole segments of the field code only, so
# approver, payee, payment_mode and policy_status stay.
ACTION_SEGMENTS = frozenset(
    {
        "approve", "approved", "approval", "reject", "rejected", "rejection", "deny",
        "denied", "denial", "decline", "declined", "repudiate", "repudiation", "settle",
        "settled", "settlement", "pay", "payout", "refund", "decision", "recommendation",
    }
)  # fmt: skip
MAX_PAGE_CHARS = 20_000  # of one page's text in a prompt
EMBED_BATCH = 256

EXTRACTION_INSTRUCTIONS = (
    "You extract facts from documents of one motor insurance claim in India. Report only "
    "what a page states; do not infer, calculate or guess. Use these field codes where they "
    "fit, in snake case: incident_date, incident_time, incident_type, location, "
    "vehicle_reg, policy_number, damaged_parts, estimate_amount, invoice_amount, "
    "garage_name, police_report_number, third_party_involved, injuries_reported, "
    "driver_licence_number. Dates are YYYY-MM-DD and amounts are rupees with two decimals. "
    "For each fact give the page number from the label of the block it was read from, and "
    "your confidence as a number from 0 to 1. Answer with one JSON object only: "
    '{"facts": [{"field": str, "value": str, "confidence": number, "page": int}]}. '
    'If the pages state nothing useful, answer {"facts": []}.'
)
EXTRACTION_TASK = "Extract the facts from the pages of this document."


@dataclass(frozen=True)
class TextPage:
    document_id: str
    kind: DocumentKind
    page_no: int
    text: str
    ocr_confidence: float | None


@dataclass(frozen=True)
class _Fact:
    document_id: str
    page_no: int
    field: str
    value: str
    confidence: float
    needs_review: bool


@dataclass(frozen=True)
class _Chunk:
    document_id: str
    page_no: int
    chunk_no: int
    text: str


def text_pages(session: Session, claim_id: str) -> list[TextPage]:
    """Every page of the claim's attached documents that has tokenised text, in the order
    received. A document whose text could not be tokenised has none and is left out. A
    medical report is never read here (ADR-072): no prompt, fact, chunk or embedding of it,
    so search and coverage never see it."""
    rows = session.execute(
        select(
            Document.document_id,
            Document.kind,
            DocumentPage.page_no,
            DocumentPage.text_tokenised,
            DocumentPage.ocr_confidence,
        )
        .join(DocumentPage, DocumentPage.document_id == Document.document_id)
        .where(
            Document.claim_id == claim_id,
            Document.link == DocumentLink.ATTACHED,
            Document.kind != DocumentKind.MEDICAL_REPORT,
            DocumentPage.text_tokenised.is_not(None),
        )
        .order_by(Document.received_at, Document.document_id, DocumentPage.page_no)
    )
    return [
        TextPage(row.document_id, row.kind, row.page_no, row.text_tokenised, row.ocr_confidence)
        for row in rows
        if row.text_tokenised and row.text_tokenised.strip()
    ]


def by_document(pages: list[TextPage]) -> dict[str, list[TextPage]]:
    grouped: dict[str, list[TextPage]] = {}
    for page in pages:
        grouped.setdefault(page.document_id, []).append(page)
    return grouped


def run(db: Database, gateway: LLMGateway, claim_id: str, user: User) -> ExtractionRunOut:
    with db.session() as session:
        # Read before the inputs: a document that lands later, even during the model call,
        # is not covered by this run (ADR-060, ADR-066).
        read_seq = audit.head_seq(session)
        incident_date = claims.get_claim(session, claim_id).incident_date.isoformat()
        pages = text_pages(session, claim_id)
        indexed = _indexed_pages(session, claim_id)
    try:
        found, dropped = _extract(gateway, pages)
        found = [_date_checked(fact, incident_date) for fact in found]
        pieces = [
            c
            for page in pages
            if (page.document_id, page.page_no) not in indexed
            for c in _chunks_of(page)
        ]
        vectors = _embed(gateway, [piece.text for piece in pieces])
    except LLMHeld as held:
        return _held(db, claim_id, user, held.reason)
    with db.session() as session:
        # Runs on one claim are written one at a time: no doubled facts, no chunk clash.
        claims.lock_claim(session, claim_id)
        stored = _store(session, claim_id, found, pieces, vectors)
        audit.record(
            session,
            actor=user.username,
            action="extraction.completed",
            claim_id=claim_id,
            reason=audit.read_mark(read_seq),
        )
        out = [_fact_out(fact) for fact in stored]
    log_event("extraction.completed", claim_id=claim_id, actor=user.username, outcome="completed")
    return ExtractionRunOut(
        claim_id=claim_id, status="completed", reason=None, facts=out, dropped_facts=dropped
    )


def _held(db: Database, claim_id: str, user: User, reason: str) -> ExtractionRunOut:
    with db.session() as session:
        audit.record(
            session, actor=user.username, action="extraction.held", claim_id=claim_id, reason=reason
        )
    log_event("extraction.held", claim_id=claim_id, actor=user.username, reason=reason)
    return ExtractionRunOut(claim_id=claim_id, status="held", reason=reason, facts=[])


def _extract(gateway: LLMGateway, pages: list[TextPage]) -> tuple[list[_Fact], int]:
    """The facts the stage keeps, and how many were dropped for naming an action."""
    found: list[_Fact] = []
    dropped = 0
    for document_id, document_pages in by_document(pages).items():
        messages = build_messages(
            instructions=EXTRACTION_INSTRUCTIONS,
            task=EXTRACTION_TASK,
            data=[
                ThirdPartyText(
                    f"{page.kind.value} page {page.page_no}",
                    truncate_at_whitespace(page.text, MAX_PAGE_CHARS),
                )
                for page in document_pages
            ],
        )
        reply = gateway.complete(
            purpose="extraction", messages=messages, response_format=JSON_OBJECT
        )
        parsed = parse_reply(reply, ExtractionReply, purpose="extraction")
        on_page = {page.page_no: page for page in document_pages}
        for item in parsed.facts:
            if isinstance(item.field, str) and names_an_action(item.field.strip()):
                dropped += 1
                continue
            fact = _checked(document_id, on_page, item)
            if fact is not None:
                found.append(fact)
    return found, dropped


def _date_checked(fact: _Fact, incident_date: str) -> _Fact:
    """ADR-150 part 3: an incident date that is not the claim record's waits for a person,
    however sure the model is. It is kept, not dropped: a differing date can be a signal."""
    if fact.field != "incident_date" or fact.value == incident_date or fact.needs_review:
        return fact
    return dataclasses.replace(fact, needs_review=True)


def names_an_action(field: str) -> bool:
    """True when a segment of the field code is a decision or payment action (ADR-150)."""
    return any(segment in ACTION_SEGMENTS for segment in field.split("_"))


def _checked(
    document_id: str, on_page: dict[int, TextPage], item: ExtractedFactReply
) -> _Fact | None:
    """The fact as the system accepts it, or None when it cannot be kept."""
    field = item.field.strip() if isinstance(item.field, str) else ""
    if not FIELD_CODE.fullmatch(field) or names_an_action(field):
        return None
    if item.value is None:
        return None
    if isinstance(item.value, bool):
        value = "true" if item.value else "false"
    else:
        value = str(item.value).strip()
    if not value or len(value) > MAX_VALUE_CHARS:
        return None
    page = on_page.get(item.page) if item.page is not None else None
    if page is None:
        return None  # a fact must point at a page of this document that has text
    confidence = usable_confidence(item.confidence)
    low_ocr = page.ocr_confidence is not None and page.ocr_confidence < OCR_REVIEW_THRESHOLD
    needs_review = confidence is None or confidence < REVIEW_THRESHOLD or low_ocr
    return _Fact(document_id, page.page_no, field, value, confidence or 0.0, needs_review)


def usable_confidence(value: object) -> float | None:
    """The model's confidence if it is a number from 0 to 1, otherwise None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        return None
    return number


def _chunks_of(page: TextPage) -> list[_Chunk]:
    return [
        _Chunk(page.document_id, page.page_no, number, piece)
        for number, piece in enumerate(chunks(page.text), start=1)
    ]


def _embed(gateway: LLMGateway, texts: list[str]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        vectors += gateway.embed(texts[start : start + EMBED_BATCH])
    return vectors


def _indexed_pages(session: Session, claim_id: str) -> set[tuple[str, int]]:
    rows = session.execute(
        select(DocumentChunk.document_id, DocumentChunk.page_no)
        .where(
            DocumentChunk.claim_id == claim_id,
            DocumentChunk.model_version == EMBEDDING_MODEL_VERSION,
        )
        .distinct()
    )
    return {(row.document_id, row.page_no) for row in rows}


def _store(
    session: Session,
    claim_id: str,
    found: list[_Fact],
    pieces: list[_Chunk],
    vectors: list[list[float]],
) -> list[ExtractedFact]:
    # A new run replaces the model's earlier facts that no person has looked at yet;
    # confirmed or corrected facts stay.
    session.execute(
        delete(ExtractedFact).where(
            ExtractedFact.claim_id == claim_id,
            ExtractedFact.model_version.is_not(None),
            ExtractedFact.review_status.in_([ReviewStatus.PENDING, ReviewStatus.NOT_REQUIRED]),
        )
    )
    rows = [
        ExtractedFact(
            claim_id=claim_id,
            document_id=fact.document_id,
            page_no=fact.page_no,
            field_name=fact.field,
            value_tokenised=fact.value,
            confidence=fact.confidence,
            needs_review=fact.needs_review,
            review_status=ReviewStatus.PENDING if fact.needs_review else ReviewStatus.NOT_REQUIRED,
            model_version=MODEL,
            prompt_version=PROMPT_VERSION,
        )
        for fact in found
    ]
    session.add_all(rows)
    # Pages another run indexed meanwhile are skipped, not indexed twice.
    already = _indexed_pages(session, claim_id)
    session.add_all(
        DocumentChunk(
            claim_id=claim_id,
            document_id=piece.document_id,
            page_no=piece.page_no,
            chunk_no=piece.chunk_no,
            text_tokenised=piece.text,
            embedding=vector,
            model_version=EMBEDDING_MODEL_VERSION,
        )
        for piece, vector in zip(pieces, vectors, strict=True)
        if (piece.document_id, piece.page_no) not in already
    )
    session.flush()
    return rows


def facts(db: Database, claim_id: str) -> list[FactOut]:
    with db.session() as session:
        claims.get_claim(session, claim_id)
        rows = session.scalars(
            select(ExtractedFact)
            .where(ExtractedFact.claim_id == claim_id)
            .order_by(ExtractedFact.id)
        )
        return [_fact_out(row) for row in rows]


def _fact_out(row: ExtractedFact) -> FactOut:
    return FactOut(
        fact_id=row.id,
        field=row.field_name,
        value=row.corrected_value_tokenised or row.value_tokenised,
        confidence=row.confidence,
        needs_review=row.needs_review,
        review_status=row.review_status.value,
        document_id=row.document_id,
        page=row.page_no,
    )
