"""Check a text that should already be tokenised, before it leaves for a model (ADR-003).

    clear_value_findings(text) -> the kinds of clear values found outside tokens
    listed_name_words(text) -> how many common name words appear outside tokens (ADR-040)
    holds_clear_value(text) -> either of the two, in one pass (what the gateway asks)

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


# Cyrillic and Greek letters that look like Latin ones (look-alike -> Latin), folded so a
# value spelled with them is seen as the Latin value it imitates.
_CONFUSABLES = str.maketrans(
    {
        "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c", "\u0443": "y",
        "\u0445": "x", "\u0456": "i", "\u0458": "j", "\u0455": "s", "\u0501": "d", "\u04bb": "h",
        "\u0410": "A", "\u0412": "B", "\u0415": "E", "\u041a": "K", "\u041c": "M", "\u041d": "H",
        "\u041e": "O", "\u0420": "P", "\u0421": "C", "\u0422": "T", "\u0425": "X", "\u0406": "I",
        "\u0408": "J", "\u0405": "S", "\u03bf": "o", "\u03b1": "a", "\u03bd": "v", "\u03c1": "r",
        "\u03c4": "t", "\u03b9": "i", "\u039f": "O", "\u0391": "A", "\u0392": "B", "\u0395": "E",
        "\u0396": "Z", "\u0397": "H", "\u0399": "I", "\u039a": "K", "\u039c": "M", "\u039d": "N",
        "\u03a1": "P", "\u03a4": "T", "\u03a5": "Y", "\u03a7": "X",
    }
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


_WORD = re.compile(r"[A-Za-z]+")


def _checked_view(text: str) -> str | None:
    """The visible text with tokens blanked, or None when it is over the size limit."""
    if len(text) > MAX_TEXT_CHARS:
        return None
    view = visible_text(text)
    if len(view) > MAX_TEXT_CHARS:
        return None
    return without_tokens(view)


def _findings_in(blanked: str) -> list[str]:
    found = {span.data_class for span in find_spans(blanked)}
    found.update(residue(blanked))
    return sorted(found)


def _name_words_in(blanked: str) -> int:
    return sum(1 for word in _WORD.findall(blanked) if word.lower() in NAME_WORDS)


def clear_value_findings(text: str) -> list[str]:
    """Data classes the recognisers find, and self-check shapes that match, outside the
    tokens of text, sorted. Empty when the text holds tokens and ordinary words only.
    Text the rules were not written for (over the size limit) is reported as `too_long`."""
    blanked = _checked_view(text)
    return ["too_long"] if blanked is None else _findings_in(blanked)


def listed_name_words(text: str) -> int:
    """How many words of text, outside tokens and in any case, are common Indian given
    names or surnames (app/privacy/name_words.py, ADR-040). A count, never the words.
    Text over the size limit counts as one, so it is never passed as clean."""
    blanked = _checked_view(text)
    return 1 if blanked is None else _name_words_in(blanked)


def holds_clear_value(text: str) -> bool:
    """The gateway's check in one pass over one view: a recogniser finding, a self-check
    shape, a listed name word, or text over the size limit."""
    blanked = _checked_view(text)
    return blanked is None or bool(_findings_in(blanked)) or _name_words_in(blanked) > 0
