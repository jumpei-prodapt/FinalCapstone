"""Finished spans in the database (ADR-115), so that they survive a restart and a claim's
requests can be read together.

Spans are held until their request's root span ends and then written in one transaction:
a span ending inside a request never opens a second write transaction next to the
request's own. A span carries only allow-listed scalars (app/tracing.py); they are
filtered once more here, so nothing set around `Span.set` is stored.
"""

from __future__ import annotations

import threading

from sqlalchemy import select

from app.db import Database
from app.models import TraceClaim, TraceSpan
from app.observability import log_event
from app.tracing import ALLOWED_ATTRIBUTES, Span, is_claim_id


class DatabaseSpanExporter:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._open: dict[str, list[Span]] = {}
        self._lock = threading.Lock()

    def export(self, span: Span) -> None:
        with self._lock:
            spans = self._open.setdefault(span.trace_id, [])
            spans.append(span)
            if span.parent_span_id is not None:
                return
            del self._open[span.trace_id]
        try:
            self._write(span, spans)
        except Exception as exc:  # noqa: BLE001 - tracing never breaks the request
            # The class name only: a database error's text can quote the row.
            log_event("trace.write_failed", error_type=type(exc).__name__)

    def _write(self, root: Span, spans: list[Span]) -> None:
        claims = set(root.claim_ids)
        claims |= {
            str(s.attributes["claim_id"])
            for s in spans
            if is_claim_id(s.attributes.get("claim_id"))
        }
        with self._db.session() as session:
            session.add_all(
                TraceSpan(
                    trace_id=s.trace_id,
                    span_id=s.span_id,
                    parent_span_id=s.parent_span_id,
                    name=s.name,
                    started_at=s.started_at,
                    duration_ms=s.duration_ms or 0,
                    status=s.status,
                    attributes={k: v for k, v in s.attributes.items() if k in ALLOWED_ATTRIBUTES},
                )
                for s in spans
            )
            session.add_all(TraceClaim(claim_id=c, trace_id=root.trace_id) for c in claims)


def claim_spans(db: Database, claim_id: str) -> list[TraceSpan]:
    """Every span of every trace that touched the claim, in start order."""
    traces = select(TraceClaim.trace_id).where(TraceClaim.claim_id == claim_id)
    with db.session() as session:
        query = (
            select(TraceSpan)
            .where(TraceSpan.trace_id.in_(traces))
            .order_by(TraceSpan.started_at, TraceSpan.id)
        )
        return list(session.scalars(query))
