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

from app.privacy.misreads import (
    DIGIT_LOOKALIKES,
    Stream,
    fold_text,
    folded_stream,
    near_matches,
)
from app.privacy.recognisers import Span, SpanSet
from app.privacy.tokens import class_of_token
from app.privacy.wordlists import COMMON_CAPITALISED, NAME_TITLES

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


_MIN_MISREAD = 4  # letters and digits a value needs before its misreads are matched
_MIN_ONE_EDIT = 8  # and before a value one edit away is matched (ADR-138)
_MIN_NAME_PART = 4
_MIN_NAME_PART_EDIT = 6


def _at_word_edges(
    text: str, stream: Stream, start: int, end: int, digits_before: bool = False
) -> bool:
    """Whether stream[start:end] starts and ends at a word edge in text, so a match never
    takes the first letter of the next word ("<plate> left": l reads as 1). With
    digits_before, a digit or its look-alike may stand before it (a phone's "0" or "91",
    misread or not)."""
    first, last = stream.at[start], stream.at[end - 1]
    before = text[first - 1] if first > 0 else " "
    after = text[last + 1] if last + 1 < len(text) else " "
    before_ok = not before.isalnum() or (
        digits_before and (before.isdigit() or before in DIGIT_LOOKALIKES)
    )
    return before_ok and not after.isalnum()


def _misread(text: str, stream: Stream, value: str, token: str) -> list[KnownSpan]:
    """The value as a poor scan writes it (look-alikes swapped, spaces moved): the same
    value, so the declared token (ADR-138). Whole words only; a phone also without its
    country code (a "0" or "91" may stand before it)."""
    keys = [fold_text(value)]
    phone = class_of_token(token) == "personal.phone"
    if phone:
        digits = re.sub(r"\D", "", value)
        if len(digits) >= 10:
            keys.append(fold_text(digits[-10:]))
    found: list[KnownSpan] = []
    for key in keys:
        if len(key) < _MIN_MISREAD:
            continue
        found += [
            KnownSpan(stream.at[s], stream.at[e - 1] + 1, token)
            for s, e, _exact in near_matches(stream, key, 0)
            if _at_word_edges(text, stream, s, e, digits_before=phone)
        ]
    return found


def find_known(text: str, known: dict[str, str]) -> list[KnownSpan]:
    """Positions of the declared values (clear value -> token) in text, as written or as
    OCR misreads them, longest value first, never overlapping, sorted by position."""
    candidates: list[KnownSpan] = []
    stream = folded_stream(text)
    for value, token in known.items():
        for pattern in _patterns(value, token):
            candidates += [KnownSpan(m.start(), m.end(), token) for m in pattern.finditer(text)]
        candidates += _misread(text, stream, value, token)
    candidates.sort(key=lambda k: (-(k.end - k.start), k.start))
    taken = SpanSet()
    found: list[KnownSpan] = []
    for candidate in candidates:
        span = Span(candidate.start, candidate.end, "")
        if taken.free_parts(span) == [span]:
            taken.add(span)
            found.append(candidate)
    return sorted(found, key=lambda k: k.start)


def _name_parts(value: str) -> list[str]:
    words = re.findall(r"[^\W\d_]+", unicodedata.normalize("NFKC", value))
    return [
        w
        for w in words
        if len(w) >= _MIN_NAME_PART
        and w.lower() not in COMMON_CAPITALISED
        and w.lower() not in NAME_TITLES
    ]


def find_near_known(text: str, known: dict[str, str], taken: list[tuple[int, int]]) -> list[Span]:
    """Near spellings of the declared values that find_known leaves (ADR-138): one part of
    a declared name in any case or misread ("sharma", "5harma"), and a value one edit away
    (a dropped or doubled character). These are other values until a person says they
    are the same, so each gets its own token of the declared value's class, never the
    declared token. Whole words only, outside the ranges already taken."""
    stream = folded_stream(text)
    claimed = SpanSet(taken)
    found: list[Span] = []

    def add(s: int, e: int, data_class: str) -> None:
        span = Span(stream.at[s], stream.at[e - 1] + 1, data_class)
        if not claimed.overlaps(span.start, span.end) and _at_word_edges(text, stream, s, e):
            claimed.add(span)
            found.append(span)

    for value, token in sorted(known.items(), key=lambda item: -len(item[0])):
        data_class = class_of_token(token)
        key = fold_text(value)
        if len(key) >= _MIN_ONE_EDIT:
            for s, e, _exact in near_matches(stream, key, 1):
                add(s, e, data_class)
        if data_class != "personal.name":
            continue
        for part in _name_parts(value):
            part_key = fold_text(part)
            edits = 1 if len(part_key) >= _MIN_NAME_PART_EDIT else 0
            for s, e, _exact in near_matches(stream, part_key, edits):
                add(s, e, data_class)
    return sorted(found)
