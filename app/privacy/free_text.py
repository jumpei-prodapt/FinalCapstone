"""The one entry point for free text: tokenise every sensitive value before it is stored,
returned or sent anywhere (red line 1, ADR-028, ADR-031).

    tokenise_free_text(session, tokenizer, text, known) -> text with tokens
    tokenise_free_text_result(...) -> TokenisedText (text, and the tokens issued, by class)
    tokenise_file_name(session, tokenizer, name, known) -> TokenisedText for a file name

1. Refuse input the rules were not written for (not text, too long before or after NFKC
   normalisation, invisible characters that can split a value so no pattern sees it).
2. Neutralise token-like strings in the input ("tok_x_..." becomes "tok-x-..."): only
   tokens this call issues are trusted, so typed text cannot pose as a token.
3. Find the values the claim declares (`known`, clear value -> token) and what the
   recognisers find in the rest, all as positions in the original text.
4. Build the result in one pass, recording where each issued token sits.
5. Self-check the result outside those positions with loose shapes written apart from the
   recognisers, and for identifiers said as words (ADR-182); a match means the rules have a
   gap, and nothing is returned.
6. Only then write the new values to the vault, so a failure leaves no vault rows behind.

Any failure raises RecognitionFailed: the caller stores and returns none of the text (fail
closed). The error carries a short code only, never the text or a value.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.errors import DomainError
from app.observability import log_event
from app.privacy.recognisers import Span, find_spans, name_part_left
from app.privacy.spoken import find_spoken, spoken_findings
from app.privacy.text import find_known, find_near_known
from app.privacy.tokens import Tokenizer, class_of_token

MAX_TEXT_CHARS = 500_000
_ALLOWED_CONTROLS = frozenset("\t\n\r\f")
# An issued token: class prefix and a 20-character base32 body (app/privacy/tokens.py).
# No boundary is required in front, so two adjacent tokens are both found.
TOKEN = re.compile(r"tok_[a-z]+_[a-z2-7]{20}")
_TOKEN_LOOKALIKE = re.compile(r"tok_([A-Za-z]{1,20})_", re.IGNORECASE)
_FILE_NAME_SEPARATORS = re.compile(r"[_+]")
_EXTENSION = re.compile(r"\.[A-Za-z0-9]{1,5}$")

# The self-check: shapes that must never survive outside an issued token. Written apart
# from the recognisers (looser, and over the whole text), so a gap between rules is caught
# instead of stored. It can refuse a harmless text with such a shape; that is the
# fail-closed side of the trade.
_RESIDUE = (
    ("long_digits", re.compile(r"\d(?:[ \-.]?\d){11,}|\d{9,}")),
    ("handle", re.compile(r"[^\s@]@[^\s@]")),
    # In one piece any case; in pieces upper case only ("since 2024 I" is ordinary text).
    ("pan_shape", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}\d{4}[A-Za-z](?![A-Za-z0-9])")),
    (
        "pan_shape",
        re.compile(
            r"(?<![A-Za-z0-9])[A-Z](?:[ \-.]?[A-Z]){4}[ \-.]?\d(?:[ \-.]?\d){3}[ \-.]?"
            r"[A-Z](?![A-Za-z0-9])"
        ),
    ),
    (
        "vin_shape",
        re.compile(
            r"(?<![A-Za-z0-9])(?=[A-Za-z]{0,16}\d)(?=\d{0,16}[A-Za-z])[A-Za-z0-9]{17}"
            r"(?![A-Za-z0-9])"
        ),
    ),
)

Reason = Literal[
    "not_text", "too_long", "too_long_after_tokens", "invisible_characters", "residue", "error"
]
# Codes the API returns: the input can be changed by the sender (422), or we failed (500).
_CODES: dict[Reason, tuple[int, str]] = {
    "not_text": (422, "free_text_not_text"),
    "too_long": (422, "free_text_too_long"),
    "too_long_after_tokens": (422, "free_text_too_long"),
    "invisible_characters": (422, "free_text_invisible_characters"),
    "residue": (422, "free_text_not_accepted"),
    "error": (500, "free_text_recognition_error"),
}


class RecognitionFailed(DomainError):
    """The text could not be tokenised with confidence; store and return none of it.
    `reason` and `stage` are constants, safe to log; `status_code` is 422 when the sender
    can change the text, 500 for an internal error."""

    status_code = 422

    def __init__(self, reason: Reason, stage: str = "free_text") -> None:
        status_code, code = _CODES[reason]
        super().__init__(code)
        self.status_code = status_code
        self.reason: Reason = reason
        self.stage = stage


@dataclass(frozen=True)
class TokenisedText:
    text: str
    tokens: Mapping[str, frozenset[str]]  # data class -> the tokens issued in this text

    def of(self, data_class: str) -> frozenset[str]:
        """The tokens of one class in this text ("policy.number", "vehicle.plate")."""
        return self.tokens.get(data_class, frozenset())


def _check_input(text: object) -> str:
    if not isinstance(text, str):
        raise RecognitionFailed("not_text")
    if len(text) > MAX_TEXT_CHARS:
        raise RecognitionFailed("too_long")
    text = unicodedata.normalize("NFKC", text)
    if len(text) > MAX_TEXT_CHARS:
        raise RecognitionFailed("too_long")
    previous = ""
    for char in text:
        category = unicodedata.category(char)
        invisible = (category == "Cc" and char not in _ALLOWED_CONTROLS) or category in {
            "Cf",
            "Co",
            "Cs",
        }
        # A combining mark on a Latin letter or digit (NFKC has already composed the real
        # accented letters) only serves to split a value, as do variation selectors.
        joiner = category == "Mn" and previous.isascii() and previous.isalnum()
        if invisible or joiner:
            raise RecognitionFailed("invisible_characters")
        previous = char
    return text


def _blank(text: str, ranges: list[tuple[int, int]]) -> str:
    chars = list(text)
    for start, end in ranges:
        chars[start:end] = " " * (end - start)
    return "".join(chars)


def residue(text: str, issued: list[tuple[int, int]] | None = None) -> list[str]:
    """Names of the self-check shapes that still match outside the issued token ranges
    (empty when clean). Without ranges, every character is checked."""
    outside = _blank(text, issued or [])
    return [name for name, pattern in _RESIDUE if pattern.search(outside)]


@dataclass(frozen=True)
class _Plan:
    result: TokenisedText
    new_values: dict[str, tuple[str, str]]  # token -> (data class, clear value)


@dataclass(frozen=True)
class _Found:
    start: int
    end: int
    data_class: str
    token: str | None  # the declared value's token, or None for a value found in the text
    value: str | None = None  # a value said as words, as written in digits (ADR-182)


def _find(text: str, known: dict[str, str]) -> list[_Found]:
    """Every range of text to replace (text already checked and neutralised), sorted."""
    declared = find_known(text, known)
    # Near spellings of declared values (ADR-138) are their own values, but are taken
    # before the recognisers as the declared ones are.
    near = find_near_known(text, known, [(k.start, k.end) for k in declared])
    declared_ranges = sorted(
        [(k.start, k.end) for k in declared] + [(n.start, n.end) for n in near]
    )
    # The recognisers see the declared values as blanks, so a value written right after
    # one ("<name>50100...") still starts at a boundary.
    recognised = find_spans(_blank(text, declared_ranges), declared_ranges)
    if declared_ranges:
        # A surname after a declared first name is a name only beside that name, so the
        # name rule also sees the original text. Only names it adds are kept, and only
        # when a possible name word is left ("Claimant" or "Mr" alone is not one): other
        # rules would turn the words around a declared value into over-masking.
        taken = declared_ranges + [(span.start, span.end) for span in recognised]
        extra = [
            span
            for span in find_spans(text, taken)
            if span.data_class == "personal.name" and name_part_left(text[span.start : span.end])
        ]
        recognised = sorted(recognised + extra)
    recognised = sorted(recognised + near)
    found = [_Found(k.start, k.end, class_of_token(k.token), k.token) for k in declared]
    found += [_Found(s.start, s.end, s.data_class, None) for s in recognised]
    # Values said as words ("nine eight four ...", ADR-182): found in a view of the text with
    # the spoken runs in digits, replaced in the words that were said.
    spoken = find_spoken(text, known, [(f.start, f.end) for f in found])
    found += [_Found(s.start, s.end, s.data_class, s.token, s.value) for s in spoken]
    return sorted(found, key=lambda f: (f.start, f.end))


def ranges_for_measurement_only(
    tokenizer: Tokenizer, text: str, known: dict[str, str] | None = None
) -> list[Span]:
    """The ranges tokenisation would replace in text, with their data class, for measuring
    recall without writing the vault. Raises RecognitionFailed like the real call."""
    tokenise_for_measurement_only(tokenizer, text, known)
    checked = _TOKEN_LOOKALIKE.sub(lambda m: f"tok-{m.group(1)}-", _check_input(text))
    return [Span(f.start, f.end, f.data_class) for f in _find(checked, known or {})]


def _plan(tokenizer: Tokenizer, text: str, known: dict[str, str], max_length: int | None) -> _Plan:
    text = _check_input(text)
    # "tok_x_" -> "tok-x-": same length, so positions stay valid.
    text = _TOKEN_LOOKALIKE.sub(lambda m: f"tok-{m.group(1)}-", text)
    replacements: list[tuple[int, int, str, str]] = []
    new_values: dict[str, tuple[str, str]] = {}
    for item in _find(text, known):
        token = item.token
        if token is None:
            value = item.value if item.value is not None else text[item.start : item.end]
            token = tokenizer.token_for(item.data_class, value)
            new_values.setdefault(token, (item.data_class, value))
        replacements.append((item.start, item.end, token, item.data_class))
    replacements.sort()

    pieces: list[str] = []
    issued: list[tuple[int, int]] = []
    tokens: dict[str, set[str]] = {}
    cursor = length = 0
    for start, end, token, data_class in replacements:
        before = text[cursor:start]
        pieces += [before, token]
        length += len(before)
        issued.append((length, length + len(token)))
        length += len(token)
        tokens.setdefault(data_class, set()).add(token)
        cursor = end
    pieces.append(text[cursor:])
    result = "".join(pieces)

    if residue(result, issued) or spoken_findings(_blank(result, issued)):
        raise RecognitionFailed("residue")
    if max_length is not None and len(result) > max_length:
        raise RecognitionFailed("too_long_after_tokens")
    by_class = {cls: frozenset(found) for cls, found in tokens.items()}
    return _Plan(TokenisedText(result, by_class), new_values)


def tokenise_for_measurement_only(
    tokenizer: Tokenizer, text: str, known: dict[str, str] | None = None
) -> TokenisedText:
    """The same steps without writing the vault, for measurement and dry runs only: the
    tokens it returns cannot be revealed. Raises RecognitionFailed like the real call."""
    return _plan(tokenizer, text, known or {}, None).result


def _tokenise(
    session: Session,
    tokenizer: Tokenizer,
    text: str,
    known: dict[str, str],
    max_length: int | None,
) -> TokenisedText:
    plan = _plan(tokenizer, text, known, max_length)
    for token, (data_class, value) in plan.new_values.items():
        if tokenizer.tokenise(session, data_class, value) != token:
            raise RuntimeError("token mismatch")  # carries no value
    return plan.result


def tokenise_free_text_result(
    session: Session,
    tokenizer: Tokenizer,
    text: str,
    known: dict[str, str] | None = None,
    *,
    max_length: int | None = None,
    stage: str = "free_text",
) -> TokenisedText:
    """The tokenised text and, by data class, the tokens it now holds (only tokens this
    call issued, never token-like text from the input: safe for linking by policy number
    or plate). `max_length` refuses a result longer than its column. `stage` names the
    channel in the failure log (for example "claim.description", "intake.email")."""
    try:
        return _tokenise(session, tokenizer, text, known or {}, max_length)
    except RecognitionFailed as failure:
        failure.stage = stage
        log_event("privacy.recognition_failed", reason=failure.reason, stage=stage)
        raise
    except Exception as error:  # fail closed: any error inside means nothing is returned
        log_event(
            "privacy.recognition_failed",
            reason="error",
            stage=stage,
            error_type=type(error).__name__,
        )
        raise RecognitionFailed("error", stage) from None


def tokenise_free_text(
    session: Session,
    tokenizer: Tokenizer,
    text: str,
    known: dict[str, str] | None = None,
    *,
    max_length: int | None = None,
    stage: str = "free_text",
) -> str:
    """Return text with every recognised or declared sensitive value replaced by its token
    (ADR-002). Raises RecognitionFailed when that cannot be done (ADR-031)."""
    return tokenise_free_text_result(
        session, tokenizer, text, known, max_length=max_length, stage=stage
    ).text


def tokenise_file_name(
    session: Session,
    tokenizer: Tokenizer,
    name: str,
    known: dict[str, str] | None = None,
    *,
    max_length: int | None = None,
    stage: str = "file_name",
) -> TokenisedText:
    """A file name as free text, with its extension kept as it is. Underscores and plus
    signs become spaces, and so do dots in a name without an @ ("First_Last",
    "First.Last" read as two words); hyphens stay, so hyphenated codes keep their shape
    (hyphen-joined names are found by the name rule)."""
    if not isinstance(name, str):
        return tokenise_free_text_result(session, tokenizer, name, known, stage=stage)
    extension = _EXTENSION.search(name)
    stem = name[: extension.start()] if extension else name
    suffix = extension.group() if extension else ""
    words = _FILE_NAME_SEPARATORS.sub(" ", stem)
    if "@" not in words:
        words = words.replace(".", " ")
    limit = None if max_length is None else max_length - len(suffix)
    result = tokenise_free_text_result(
        session, tokenizer, words, known, max_length=limit, stage=stage
    )
    return TokenisedText(result.text + suffix, result.tokens)
