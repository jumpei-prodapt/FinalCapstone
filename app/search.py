"""Search in one claim's documents (ADR-004, ADR-034).

The query is tokenised with the claim's declared values first, then embedded through the
gateway, which refuses a text holding a clear value. Only chunks of documents attached to
this claim are compared, so a search never returns another claim's text. The role is
checked by the route and the claim's existence here, on every request. On SQLite and on
PostgreSQL the comparison is brute force over the claim's chunks (a claim holds tens of
chunks, not millions); the pgvector column is there for an index when that changes (W41).
"""

from __future__ import annotations

from sqlalchemy import select

from app import audit, claims
from app.db import Database
from app.domain import DocumentLink
from app.llm.embeddings import MODEL_VERSION as EMBEDDING_MODEL_VERSION
from app.llm.gateway import LLMGateway, LLMHeld
from app.models import Document, DocumentChunk, User
from app.observability import log_event
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer
from app.schemas import SearchHitOut, SearchOut
from app.vectors import cosine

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
        log_event("search.held", claim_id=claim_id, actor=user.username, reason=held.reason)
        return SearchOut(status="held", reason=held.reason, results=[])
    with db.session() as session:
        rows = session.execute(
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
                DocumentChunk.model_version == EMBEDDING_MODEL_VERSION,
            )
        ).all()
        ranked = sorted(rows, key=lambda row: cosine(vector, row.embedding), reverse=True)
        audit.record(session, actor=user.username, action="claim.searched", claim_id=claim_id)
    log_event("search.completed", claim_id=claim_id, actor=user.username, outcome="completed")
    return SearchOut(
        status="completed",
        reason=None,
        results=[
            SearchHitOut(document_id=row.document_id, page=row.page_no, text=row.text_tokenised)
            for row in ranked[:TOP_K]
        ],
    )
