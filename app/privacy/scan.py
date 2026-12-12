"""Check a text that should already be tokenised, before it leaves for a model (ADR-003).

    clear_value_findings(text) -> the kinds of clear values found outside tokens
    listed_name_words(text) -> how many common name words appear outside tokens (ADR-040)

Tokenisation (app/privacy/free_text) replaces values; this only looks. It runs the same
recognisers and the same loose self-check shapes over the text, with every issued token
(`tok_<class>_<body>`, a known class prefix) blanked out, so a token is allowed and anything
that still looks like a value is reported. The result names data classes and shape names,
never the text, so it is safe to log or raise.

The text is checked as a reader would see it: Unicode NFKC, with invisible format and
control characters removed, so a value split by a zero-width space is joined again
before the patterns run (tokenisation refuses such text instead; ADR-031).
"""

from __future__ import annotations

import re
import unicodedata

from app.privacy.free_text import MAX_TEXT_CHARS, TOKEN, residue
from app.privacy.name_words import NAME_WORDS
from app.privacy.recognisers import find_spans
from app.privacy.tokens import CLASS_PREFIX

_KNOWN_PREFIXES = frozenset(CLASS_PREFIX.values())
_KEPT_CONTROLS = frozenset("\t\n\r\f")


# Cyrillic and Greek letters that look like Latin ones, folded so a value spelled with them
# is seen as the Latin value it imitates.
_CONFUSABLES = str.maketrans(
    "аеорсухіјѕԁһ"
    "АВЕКМНОРСТХІЈЅ"
    "οανρτιΟΑΒΕΖΗΙΚ"
    "ΜΝΡΤΥΧ",
    "aeopcyxijsdh"
    "ABEKMHOPCTXIJS"
    "oavrti"
    "OABEZHIK"
    "MNPTYX",
)


def visible_text(text: str) -> str:
    """The text as a reader sees it, for checking only: decomposed so that every
    combining mark can be dropped (an accent or a stray mark can split a value),
    without invisible format, control and private-use characters, with Cyrillic and
    Greek look-alikes folded to Latin, then NFKC."""
    text = unicodedata.normalize("NFKD", text)
    kept: list[str] = []
    for char in text:
        category = unicodedata.category(char)
        if category == "Cc" and char not in _KEPT_CONTROLS:
            continue
        if category in {"Cf", "Co", "Cs", "Mn"}:
            continue
        kept.append(char)
    return unicodedata.normalize("NFKC", "".join(kept).translate(_CONFUSABLES))


def token_ranges(text: str) -> list[tuple[int, int]]:
    """Where the issued tokens sit: the token shape with a known class prefix."""
    return [
        (match.start(), match.end())
        for match in TOKEN.finditer(text)
        if match.group().split("_")[1] in _KNOWN_PREFIXES
    ]


def without_tokens(text: str) -> str:
    """The text with every issued token replaced by spaces (positions kept)."""
    chars = list(text)
    for start, end in token_ranges(text):
        chars[start:end] = " " * (end - start)
    return "".join(chars)


def clear_value_findings(text: str) -> list[str]:
    """Data classes the recognisers find, and self-check shapes that match, outside the
    tokens of text, sorted. Empty when the text holds tokens and ordinary words only.
    Text the rules were not written for (over the size limit) is reported as `too_long`."""
    if len(text) > MAX_TEXT_CHARS:
        return ["too_long"]
    view = visible_text(text)
    if len(view) > MAX_TEXT_CHARS:
        return ["too_long"]
    blanked = without_tokens(view)
    found = {span.data_class for span in find_spans(blanked)}
    found.update(residue(blanked))
    return sorted(found)


_WORD = re.compile(r"[A-Za-z]+")


def listed_name_words(text: str) -> int:
    """How many words of text, outside tokens and in any case, are common Indian given
    names or surnames (app/privacy/name_words.py, ADR-040). A count, never the words."""
    blanked = without_tokens(visible_text(text))
    return sum(1 for word in _WORD.findall(blanked) if word.lower() in NAME_WORDS)
