"""Check a text that should already be tokenised, before it leaves for a model (ADR-003).

    clear_value_findings(text) -> the kinds of clear values found outside tokens
    listed_name_words(text) -> how many common name words appear outside tokens (ADR-040)
    holds_clear_value(text) -> either of the two, in one pass (what the gateway asks)

Tokenisation (app/privacy/free_text) replaces values; this only looks. It runs the same
recognisers and the same loose self-check shapes over the text, with every issued token
(`tok_<class>_<body>`, a known class prefix) and the system's own record ids (canonical
UUID v4, ADR-042) blanked out, so a token or a document id is allowed and anything that
still looks like a value is reported. The result names data classes and shape names,
never the text, so it is safe to log or raise. Identifiers said as words ("nine eight
four ...") are looked for in a normalised view of the same text (ADR-182).

The text is checked as a reader would see it: Unicode NFKC, with invisible format and
control characters removed, so a value split by a zero-width space is joined again
before the patterns run (tokenisation refuses such text instead; ADR-031).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.privacy.free_text import MAX_TEXT_CHARS, TOKEN, residue
from app.privacy.name_words import NAME_WORDS
from app.privacy.recognisers import find_spans
from app.privacy.spoken import spoken_findings
from app.privacy.tokens import CLASS_PREFIX

_KNOWN_PREFIXES = frozenset(CLASS_PREFIX.values())
_KEPT_CONTROLS = frozenset("\t\n\r\f")


# Cyrillic and Greek letters that look like Latin ones (look-alike -> Latin), folded so a
# value spelled with them is seen as the Latin value it imitates.
_CONFUSABLES = str.maketrans(
    {
        "\u0430": "a",
        "\u0435": "e",
        "\u043e": "o",
        "\u0440": "p",
        "\u0441": "c",
        "\u0443": "y",
        "\u0445": "x",
        "\u0456": "i",
        "\u0458": "j",
        "\u0455": "s",
        "\u0501": "d",
        "\u04bb": "h",
        "\u0410": "A",
        "\u0412": "B",
        "\u0415": "E",
        "\u041a": "K",
        "\u041c": "M",
        "\u041d": "H",
        "\u041e": "O",
        "\u0420": "P",
        "\u0421": "C",
        "\u0422": "T",
        "\u0425": "X",
        "\u0406": "I",
        "\u0408": "J",
        "\u0405": "S",
        "\u03bf": "o",
        "\u03b1": "a",
        "\u03bd": "v",
        "\u03c1": "p",
        "\u03c4": "t",
        "\u03b9": "i",
        "\u039f": "O",
        "\u0391": "A",
        "\u0392": "B",
        "\u0395": "E",
        "\u0396": "Z",
        "\u0397": "H",
        "\u0399": "I",
        "\u039a": "K",
        "\u039c": "M",
        "\u039d": "N",
        "\u03a1": "P",
        "\u03a4": "T",
        "\u03a5": "Y",
        "\u03a7": "X",
    }
)


def _without_marks(text: str) -> str:
    """NFKD without invisible format, control and private-use characters and without any
    combining mark (an accent, a vowel sign or an enclosing circle can split a value)."""
    kept: list[str] = []
    for char in unicodedata.normalize("NFKD", text):
        category = unicodedata.category(char)
        if category == "Cc" and char not in _KEPT_CONTROLS:
            continue
        if category in {"Cf", "Co", "Cs", "Mn", "Mc", "Me"}:
            continue
        kept.append(char)
    return "".join(kept)


def visible_text(text: str) -> str:
    """The text as a reader sees it, for checking only: without invisible characters and
    combining marks, with Cyrillic and Greek look-alikes folded to Latin, then NFKC. A
    letter whose two cases imitate different Latin letters (Greek nu: v and N) cannot fold
    the same in both; words that mix scripts are reported apart (`mixed_script`)."""
    return unicodedata.normalize("NFKC", _without_marks(text).translate(_CONFUSABLES))


_LATIN = re.compile(r"[A-Za-z]")
_GREEK_OR_CYRILLIC = re.compile(r"[\u0370-\u03ff\u0400-\u04ff\u0500-\u052f]")
_WORD_CHARS = re.compile(r"\w+")


def mixed_script(text: str) -> bool:
    """True when a word mixes Latin letters with Greek or Cyrillic ones, the shape of a
    value spelled with look-alikes. Ordinary Greek or Russian words are not mixed."""
    view = unicodedata.normalize("NFKC", _without_marks(text))
    return any(
        _LATIN.search(word) and _GREEK_OR_CYRILLIC.search(word)
        for word in _WORD_CHARS.findall(view)
    )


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


# The system's own record ids (documents, payments, assessments): lower-case canonical
# UUID version 4. A document id is what the model cites as evidence, and the reference
# shape above reads every UUID as a policy number, so they are blanked like tokens
# (ADR-042, owner-approved). Intake still tokenises UUID-like text inside documents, so a
# clear one reaches a prompt only from our own code or the model's reply (W40).
SYSTEM_ID = re.compile(
    r"(?<![\w\-])[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}(?![\w\-])"
)


def without_system_ids(view: str, original: str) -> str:
    """The checked view with every system id replaced by spaces (positions kept). An id
    counts only when the original text holds it exactly so, beside no letter or digit of
    any script: an id that appears only once the text is normalised (full-width digits,
    say) stays in view and is checked like any other text."""
    written = {match.group() for match in SYSTEM_ID.finditer(original)}
    return SYSTEM_ID.sub(
        lambda match: " " * len(match.group()) if match.group() in written else match.group(),
        view,
    )


_WORD = re.compile(r"[A-Za-z]+")


@dataclass(frozen=True)
class _View:
    blanked: str  # the visible text with tokens and system ids blanked
    tokens: list[tuple[int, int]]  # where the tokens were, in blanked


def _checked_view(text: str) -> _View | None:
    """The visible text with tokens and system ids blanked, or None when it is over the
    size limit."""
    if len(text) > MAX_TEXT_CHARS:
        return None
    view = visible_text(text)
    if len(view) > MAX_TEXT_CHARS:
        return None
    return _View(without_system_ids(without_tokens(view), text), token_ranges(view))


def _findings_in(view: _View, text: str) -> list[str]:
    # Tokens are protected, not only blank: a business name right after a token is left
    # to the name rule, as at intake after a declared value (ADR-094).
    blanked = view.blanked
    found = {span.data_class for span in find_spans(blanked, view.tokens)}
    found.update(residue(blanked))
    found.update(spoken_findings(blanked))  # identifiers said as words (ADR-182)
    if mixed_script(text):
        found.add("mixed_script")
    return sorted(found)


def _name_words_in(view: _View) -> int:
    return sum(1 for word in _WORD.findall(view.blanked) if word.lower() in NAME_WORDS)


def clear_value_findings(text: str) -> list[str]:
    """Data classes the recognisers find, and self-check shapes that match, outside the
    tokens of text, sorted. Empty when the text holds tokens and ordinary words only.
    Text the rules were not written for (over the size limit) is reported as `too_long`."""
    view = _checked_view(text)
    return ["too_long"] if view is None else _findings_in(view, text)


def listed_name_words(text: str) -> int:
    """How many words of text, outside tokens and in any case, are common Indian given
    names or surnames (app/privacy/name_words.py, ADR-040). A count, never the words.
    Text over the size limit counts as one, so it is never passed as clean."""
    view = _checked_view(text)
    return 1 if view is None else _name_words_in(view)


def holds_clear_value(text: str) -> bool:
    """The gateway's check in one pass over one view: a recogniser finding, a self-check
    shape, a listed name word, or text over the size limit."""
    view = _checked_view(text)
    return view is None or bool(_findings_in(view, text)) or _name_words_in(view) > 0
