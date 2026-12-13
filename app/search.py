"""Search in one claim's documents (ADR-004, ADR-034).

The query is tokenised with the claim's declared values first, then embedded through the
gateway, which refuses a text holding a clear value. Only chunks of documents attached to
this claim are compared, so a search never returns another claim's text. The role is
checked by the route and the claim's existence here, on every request. PostgreSQL ranks
by pgvector's cosine distance; SQLite (the fast loop) by brute force in Python. There is
no vector index: one claim holds tens of chunks, filtered by claim first (W41).
"""

from __future__ import annotations

from sqlalchemy import literal, select

from app import audit, claims
from app.db import Database
from app.domain import DocumentKind, DocumentLink
from app.llm.embeddings import MODEL_VERSION as EMBEDDING_MODEL_VERSION
from app.llm.gateway import LLMGateway, LLMHeld
from app.models import Document, DocumentChunk, User
from app.observability import log_event
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer
from app.schemas import SearchHitOut, SearchOut
from app.vectors import EMBEDDING_DIMENSIONS, Embedding, cosine

TOP_K = 5


def search(
    db: Database, tokenizer: Tokenizer, gateway: LLMGateway, claim_id: str, query: str, user: User
) -> SearchOut:
    with db.session() as session:
        claims.get_claim(session, claim_id)
        known = claims.known_values(session, tokenizer, claim_id)
        # Raises RecognitionFailed (a 422 or 500 code, never the text) when it cannot.
        tokenised = tokenise_free_text(session, tokenizer, query, known, stage="search.query")
    try:
        [vector] = gateway.embed([tokenised])
    except LLMHeld as held:
        reason = held.reason
        with db.session() as session:
            audit.record(
                session, actor=user.username, action="search.held", claim_id=claim_id, reason=reason
            )
        log_event("search.held", claim_id=claim_id, actor=user.username, reason=reason)
        return SearchOut(status="held", reason=reason, results=[])
    with db.session() as session:
        statement = (
            select(
                DocumentChunk.document_id,
                DocumentChunk.page_no,
                DocumentChunk.text_tokenised,
                DocumentChunk.embedding,
            )
            .join(
                Document,
                (Document.document_id == DocumentChunk.document_id)
                & (Document.claim_id == DocumentChunk.claim_id),
            )
            .where(
                DocumentChunk.claim_id == claim_id,
                Document.link == DocumentLink.ATTACHED,
                # A medical report is never indexed (ADR-072); should one have been, it is
                # still never ranked, for any role (ADR-085).
                Document.kind != DocumentKind.MEDICAL_REPORT,
                DocumentChunk.model_version == EMBEDDING_MODEL_VERSION,
            )
        )
        if db.is_postgres:
            # pgvector's cosine distance, in the database (ADR-004).
            distance = DocumentChunk.embedding.op("<=>")(
                literal(vector, type_=Embedding(EMBEDDING_DIMENSIONS))
            )
            ranked = list(
                session.execute(statement.order_by(distance, DocumentChunk.id).limit(TOP_K)).all()
            )
        else:
            # SQLite: brute force over the claim's chunks (ADR-004).
            rows = session.execute(statement.order_by(DocumentChunk.id)).all()
            ranked = sorted(rows, key=lambda row: cosine(vector, row.embedding), reverse=True)
        audit.record(session, actor=user.username, action="search.completed", claim_id=claim_id)
    log_event("search.completed", claim_id=claim_id, actor=user.username, outcome="completed")
    return SearchOut(
        status="completed",
        reason=None,
        results=[
            SearchHitOut(document_id=row.document_id, page=row.page_no, text=row.text_tokenised)
            for row in ranked[:TOP_K]
        ],
    )
