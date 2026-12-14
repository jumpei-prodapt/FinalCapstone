"""A minimal tracer whose spans can only carry allow-listed scalars (ADR-079, LEAK-TRACES).

    tracer = Tracer(exporter)                    # or Tracer(lambda: app.state.span_exporter)
    with tracer.span("copilot.tool", tool="document_search") as span:
        ...
        span.set(outcome="ok")

Every attribute passes the same kind of allow-list as `log_event`: only names in
ALLOWED_ATTRIBUTES, only scalars, strings cut to 80 characters. Anything else is dropped
and only counted (a name could itself be a value). An exception leaving a span marks it
`error` with the exception's class name only, never its message or traceback, and goes on.

Spans nest through a context variable: a span opened inside another shares its trace id
and points to it as parent; a span opened with none around is a new trace. The context is
copied into the thread pool and into the tasks Starlette starts, so the LLM, copilot and
summary spans of a request sit under its `http.request` span.

The finished span goes to the exporter when it ends. The exporter is either an object or
a function returning one, read at that moment, so a test can put a recorder on
`app.state.span_exporter` at any time. The default exporter keeps the last spans in
memory for the workbench; nothing leaves the process. An OTLP exporter would be one more
object with `export(span)` that maps these fields.
"""

from __future__ import annotations

import contextlib
import secrets
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from app.observability import ALLOWED_FIELDS

# The names a span may carry: log_event's fields plus the copilot's tool name. None of them
# holds content (text, query, question, answer, prompt, reply, body, url, path, args...).
ALLOWED_ATTRIBUTES = frozenset(ALLOWED_FIELDS | {"tool"})
MAX_VALUE_LENGTH = 80
_SCALARS = (str, int, float, bool, Decimal)

# Span names are constants (ADR-079).
HTTP_REQUEST = "http.request"
LLM_COMPLETE = "llm.complete"
LLM_EMBED = "llm.embed"
COPILOT_RUN = "copilot.run"
COPILOT_TOOL = "copilot.tool"
SUMMARY_RUN = "summary.run"
SPAN_NAMES = frozenset(
    {HTTP_REQUEST, LLM_COMPLETE, LLM_EMBED, COPILOT_RUN, COPILOT_TOOL, SUMMARY_RUN}
)

OK = "ok"
ERROR = "error"


class SpanExporter(Protocol):
    def export(self, span: Span) -> None: ...


ExporterSource = SpanExporter | Callable[[], SpanExporter | None] | None


@dataclass
class Span:
    """One finished or running span. Its attributes only ever hold allow-listed scalars."""

    name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    start_ns: int
    end_ns: int | None = None
    status: str = OK
    attributes: dict[str, str | int | float | bool] = field(default_factory=dict)
    dropped_attributes: int = 0

    def set(self, **attributes: object) -> None:
        """Add attributes through the allow-list; the rest are dropped and counted."""
        for name, value in attributes.items():
            if name in ALLOWED_ATTRIBUTES and isinstance(value, _SCALARS):
                self.attributes[name] = (
                    str(value)[:MAX_VALUE_LENGTH] if isinstance(value, str | Decimal) else value
                )
            else:
                self.dropped_attributes += 1

    def fail(self, error_type: str) -> None:
        """Mark the span as failed with a class name or a reason code, never a message."""
        self.status = ERROR
        self.set(error_type=error_type)

    @property
    def duration_ms(self) -> int | None:
        if self.end_ns is None:
            return None
        return round((self.end_ns - self.start_ns) / 1_000_000)


_current: ContextVar[Span | None] = ContextVar("app_tracing_current_span", default=None)


def current_span() -> Span | None:
    return _current.get()


class Tracer:
    def __init__(self, exporter: ExporterSource = None) -> None:
        self._exporter = exporter

    def __repr__(self) -> str:
        return "Tracer()"

    @contextlib.contextmanager
    def span(self, name: str, **attributes: object) -> Iterator[Span]:
        if name not in SPAN_NAMES:
            raise ValueError("span names are constants")
        parent = _current.get()
        span = Span(
            name=name,
            trace_id=parent.trace_id if parent is not None else secrets.token_hex(16),
            span_id=secrets.token_hex(8),
            parent_span_id=parent.span_id if parent is not None else None,
            start_ns=time.monotonic_ns(),
        )
        span.set(**attributes)
        reset = _current.set(span)
        try:
            yield span
        except BaseException as error:
            span.fail(type(error).__name__)
            raise
        finally:
            _current.reset(reset)
            span.end_ns = time.monotonic_ns()
            self._export(span)

    def _export(self, span: Span) -> None:
        # A broken exporter never breaks the request, and its error is not kept.
        with contextlib.suppress(Exception):
            source = self._exporter
            exporter = source if source is None or hasattr(source, "export") else source()
            if exporter is not None:
                exporter.export(span)


class InMemorySpanExporter:
    """The default exporter: the last spans, kept in memory for the workbench."""

    def __init__(self, limit: int = 2_000) -> None:
        self.spans: deque[Span] = deque(maxlen=limit)

    def export(self, span: Span) -> None:
        self.spans.append(span)


def state_tracer(state: object) -> Tracer:
    """A tracer that hands each finished span to `state.span_exporter`, read when the span
    ends (a missing exporter drops the span)."""
    return Tracer(lambda: getattr(state, "span_exporter", None))
