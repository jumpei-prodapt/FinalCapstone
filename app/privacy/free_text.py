"""The one entry point for free text: tokenise every sensitive value before it is stored,
returned or sent anywhere (red line 1, ADR-028, ADR-031).

    tokenise_free_text(session, tokenizer, text, known) -> text with tokens

1. Refuse input the rules were not written for (too long, invisible format or control
   characters that can split a value so no pattern sees it), after NFKC normalisation.
2. Replace the values the claim declares (`known`, clear value -> token), so they get the
   same token as the form's fields.
3. Run the recognisers (recognisers.py) on the rest and tokenise every span they find.
4. Self-check the result with loose shapes written independently of the recognisers; if
   one still matches outside a token, the rules have a gap and nothing is returned.

Any failure raises RecognitionFailed: the caller stores and returns none of the text (fail
closed). The error carries a short code only, never the text or a value.
"""

from __future__ import annotations

import re
import unicodedata

from sqlalchemy.orm import Session

from app.errors import DomainError
from app.observability import log_event
from app.privacy.recognisers import find_spans
from app.privacy.text import replace_known_values
from app.privacy.tokens import Tokenizer

MAX_TEXT_CHARS = 500_000
_ALLOWED_CONTROLS = frozenset("\t\n\r\f")
TOKEN = re.compile(r"\btok_[a-z]+_[a-z0-9]+")
# The self-check: shapes that must never survive outside a token. Kept apart from the
# recognisers on purpose, so a gap between rules is caught instead of stored.
_RESIDUE = (
    ("long_digits", re.compile(r"\d{9,}")),
    ("handle", re.compile(r"[^\s@]@[^\s@]")),
    ("pan_shape", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}\d{4}[A-Za-z](?![A-Za-z0-9])")),
    (
        "vin_shape",
        re.compile(
            r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{17}(?![A-Za-z0-9])"
        ),
    ),
)


class RecognitionFailed(DomainError):
    """The text could not be tokenised with confidence; store and return none of it."""

    status_code = 422

    def __init__(self, reason: str) -> None:
        super().__init__("free_text_not_accepted")
        self.reason = reason  # a constant from this module, safe to log


def _check_input(text: object) -> str:
    if not isinstance(text, str):
        raise RecognitionFailed("not_text")
    if len(text) > MAX_TEXT_CHARS:
        raise RecognitionFailed("too_long")
    text = unicodedata.normalize("NFKC", text)
    for char in text:
        category = unicodedata.category(char)
        if (category == "Cc" and char not in _ALLOWED_CONTROLS) or category in {"Cf", "Co", "Cs"}:
            raise RecognitionFailed("invisible_characters")
    return text


def residue(text: str) -> list[str]:
    """Names of the self-check shapes that still match outside tokens (empty when clean)."""
    outside = TOKEN.sub(" ", text)
    return [name for name, pattern in _RESIDUE if pattern.search(outside)]


def _tokenise(session: Session, tokenizer: Tokenizer, text: str, known: dict[str, str]) -> str:
    text = _check_input(text)
    if known:
        text = replace_known_values(text, known)
    protected = [(m.start(), m.end()) for m in TOKEN.finditer(text)]
    pieces: list[str] = []
    cursor = 0
    tokens: dict[tuple[str, str], str] = {}
    for span in find_spans(text, protected):
        value = text[span.start : span.end]
        key = (span.data_class, value)
        if key not in tokens:
            tokens[key] = tokenizer.tokenise(session, span.data_class, value)
        pieces += [text[cursor : span.start], tokens[key]]
        cursor = span.end
    text = "".join(pieces) + text[cursor:]
    if residue(text):
        raise RecognitionFailed("residue")
    return text


def tokenise_free_text(
    session: Session, tokenizer: Tokenizer, text: str, known: dict[str, str] | None = None
) -> str:
    """Return text with every recognised or declared sensitive value replaced by its token
    (ADR-002). Raises RecognitionFailed when that cannot be done (ADR-031)."""
    try:
        return _tokenise(session, tokenizer, text, known or {})
    except RecognitionFailed as failure:
        log_event("privacy.recognition_failed", reason=failure.reason)
        raise
    except Exception as error:  # fail closed: any error inside means nothing is returned
        log_event("privacy.recognition_failed", reason="error", error_type=type(error).__name__)
        raise RecognitionFailed("error") from None
