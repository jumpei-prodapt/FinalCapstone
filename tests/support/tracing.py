"""A recording span exporter for the tracing seam (ADR-079).

The app hands every finished span to `app.state.span_exporter.export(span)`; a test puts
a `SpanRecorder` there. Like the log capture in tests/conftest.py, the recorder keeps the
whole span object and renders every attribute it has for the leak scanner, which is
stricter than any exporter format. It imports nothing from app/.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any


def _fields(span: Any) -> dict[str, Any]:
    if dataclasses.is_dataclass(span) and not isinstance(span, type):
        return {f.name: getattr(span, f.name) for f in dataclasses.fields(span)}
    if hasattr(span, "__dict__"):
        return dict(vars(span))
    if hasattr(span, "__slots__"):
        return {name: getattr(span, name, None) for name in span.__slots__}
    return {}


@dataclass
class SpanRecorder:
    spans: list[Any] = field(default_factory=list)
    # The span rendered as text when it was exported, so a span changed afterwards (its
    # attributes cleared, say) cannot hide what the exporter was given.
    exported_texts: list[str] = field(default_factory=list)

    def export(self, span: Any) -> None:
        self.spans.append(span)
        self.exported_texts.append(_render(span))

    # --- what the tests read ---

    def named(self, name: str) -> list[Any]:
        return [span for span in self.spans if getattr(span, "name", None) == name]

    def names(self) -> list[str]:
        return [str(getattr(span, "name", "")) for span in self.spans]

    @staticmethod
    def attributes(span: Any) -> dict[str, Any]:
        found = getattr(span, "attributes", None)
        return dict(found) if isinstance(found, dict) else {}

    def texts(self) -> list[tuple[str, str]]:
        """(where, text) pairs for the leak scanner: every field of every span, its repr
        and every attribute and event, whatever the span's class, as exported and as now."""
        out = []
        for index, span in enumerate(self.spans):
            where = f"span:{index}:{getattr(span, 'name', '?')}"
            out.append((f"{where}:exported", self.exported_texts[index]))
            out.append((f"{where}:now", _render(span)))
        return out


def _render(span: Any) -> str:
    parts = [repr(span)]
    for name, value in _fields(span).items():
        parts.append(f"{name}={value!r}")
    for name in ("name", "attributes", "dropped_attributes", "status", "events"):
        parts.append(f"{name}={getattr(span, name, None)!r}")
    return " ".join(parts)
