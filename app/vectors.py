"""Vectors of tokenised text: the column type, chunking and similarity (ADR-004).

The column is pgvector `vector(384)` on PostgreSQL and packed little-endian float32 bytes
on SQLite, where search is brute force over one claim's chunks. Chunks split a page's
tokenised text at whitespace only, so a token (`tok_<class>_<code>`) is never cut in two.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Sequence
from typing import Any

from sqlalchemy import LargeBinary
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator, TypeEngine, UserDefinedType

from app.llm import embeddings

EMBEDDING_DIMENSIONS: int = embeddings.DIMENSIONS  # ADR-004: 384
CHUNK_CHARS = 800
CHUNK_OVERLAP_WORDS = 12


class PgVector(UserDefinedType[list[float]]):
    """pgvector's `vector(n)`; values cross the driver as its text form `[x,y,...]`."""

    cache_ok = True
    # psycopg sends a str parameter as "unknown", which PostgreSQL would cast anyway;
    # the explicit ::vector(n) cast makes the type plain in the SQL.
    render_bind_cast = True

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **_kw: Any) -> str:
        return f"vector({self.dimensions})"


class Embedding(TypeDecorator[list[float]]):
    """A fixed-length vector of floats, stored natively on PostgreSQL and as bytes on SQLite."""

    impl = LargeBinary
    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PgVector(self.dimensions))
        return dialect.type_descriptor(LargeBinary())

    def process_bind_param(self, value: Sequence[float] | None, dialect: Dialect) -> Any:
        if value is None:
            return None
        floats = [float(x) for x in value]
        if len(floats) != self.dimensions or not all(math.isfinite(x) for x in floats):
            raise ValueError("embedding has the wrong length or a non-finite value")
        if dialect.name == "postgresql":
            return "[" + ",".join(repr(x) for x in floats) + "]"
        return struct.pack(f"<{self.dimensions}f", *floats)

    def process_result_value(self, value: Any, dialect: Dialect) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, str):
            return [float(x) for x in value.strip("[]").split(",") if x]
        if isinstance(value, bytes | bytearray | memoryview):
            return list(struct.unpack(f"<{self.dimensions}f", bytes(value)))
        return [float(x) for x in value]  # a driver that already decodes vectors


def chunks(text: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    """The text in pieces of at most about max_chars, cut at whitespace, with a few words
    of overlap so a sentence across a cut is still found. A single word longer than
    max_chars stays whole."""
    words = text.split()
    pieces: list[str] = []
    start = 0
    while start < len(words):
        end, size = start, 0
        while end < len(words) and (end == start or size + 1 + len(words[end]) <= max_chars):
            size += len(words[end]) + (1 if end > start else 0)
            end += 1
        pieces.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        start = max(end - CHUNK_OVERLAP_WORDS, start + 1)
    return pieces


def truncate_at_whitespace(text: str, limit: int) -> str:
    """At most `limit` characters of text, cut at the last whitespace before the limit, so
    a token is never cut in two (a single word longer than the limit is left out)."""
    if len(text) <= limit:
        return text
    cut = text[: limit + 1]
    end = max(cut.rfind(" "), cut.rfind("\n"), cut.rfind("\t"))
    return text[:end].rstrip() if end > 0 else ""


def cosine(first: Sequence[float], second: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(first, second, strict=True))
    norm = math.sqrt(sum(a * a for a in first)) * math.sqrt(sum(b * b for b in second))
    return dot / norm if norm else 0.0
