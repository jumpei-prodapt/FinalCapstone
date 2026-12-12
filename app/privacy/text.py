"""Find the values a submission declares wherever they reappear in its free text.

The claim's own values (claimant name, phone, plate, account and so on) are found in any
spacing or case, so they get the same token as the form's fields. This only finds
positions in the text; app/privacy/free_text.tokenise_free_text replaces them, together
with what the recognisers find, in one pass over the original text (ADR-031), so a token
is never searched or rewritten again.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.privacy.recognisers import Span, SpanSet
from app.privacy.tokens import class_of_token

_MIN_ANYWHERE = 4  # shorter values only match as whole words
_MIN_LENGTH = 2
_SEPARATORS = r"[\s\-./,_]{0,3}"


@dataclass(frozen=True)
class KnownSpan:
    start: int
    end: int
    token: str


def _flexible_pattern(chars: str) -> re.Pattern[str]:
    return re.compile(_SEPARATORS.join(re.escape(c) for c in chars), re.IGNORECASE)


def _patterns(value: str, token: str) -> list[re.Pattern[str]]:
    value = unicodedata.normalize("NFKC", value).strip()
    # Letters, digits and combining marks in any script (Devanagari vowel signs are marks).
    chars = "".join(c for c in value if unicodedata.category(c)[0] in "LNM")
    letters = sum(1 for c in chars if unicodedata.category(c)[0] in "LN")
    if letters < _MIN_LENGTH:
        return []
    if letters < _MIN_ANYWHERE:
        return [re.compile(rf"(?<![^\W_]){re.escape(value)}(?![^\W_])", re.IGNORECASE)]
    patterns = [re.compile(re.escape(value), re.IGNORECASE), _flexible_pattern(chars)]
    digits = re.sub(r"\D", "", value)
    if class_of_token(token) == "personal.phone" and len(digits) >= 10:
        # A phone written without its country code.
        patterns.append(_flexible_pattern(digits[-10:]))
    return patterns


def find_known(text: str, known: dict[str, str]) -> list[KnownSpan]:
    """Positions of the declared values (clear value -> token) in text, longest value
    first, never overlapping, sorted by position."""
    candidates: list[KnownSpan] = []
    for value, token in known.items():
        for pattern in _patterns(value, token):
            candidates += [KnownSpan(m.start(), m.end(), token) for m in pattern.finditer(text)]
    candidates.sort(key=lambda k: (-(k.end - k.start), k.start))
    taken = SpanSet()
    found: list[KnownSpan] = []
    for candidate in candidates:
        span = Span(candidate.start, candidate.end, "")
        if taken.free_parts(span) == [span]:
            taken.add(span)
            found.append(candidate)
    return sorted(found, key=lambda k: k.start)
