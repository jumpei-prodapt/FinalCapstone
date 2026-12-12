"""W24: the gateway's second name check, which does not rely on capitals (ADR-040).
Run: uv run python -m tests.integration.gateway_measure --name-check

The recognisers find names by capitals and cue words (ADR-031), so a name in lower case or
ALL CAPS without a cue passes them, and checking the prompt again with the same rules
cannot catch it. This check looks from another side: a word list of common Indian given
names and surnames (app/privacy/name_words.py), matched as whole words in any case,
outside tokens; the gateway holds the call on a hit.

The list is NOT independent of the recall set below: both draw on the most common names,
and the overlap is printed with the result, so the recall is an upper bound. A name
outside the list is not caught at all. Lower-case place names built from a surname
("patel nagar") are held.
"""

from __future__ import annotations

import re
import sys

from app.privacy.name_words import GIVEN_NAMES, NAME_WORDS, SURNAMES
from app.privacy.scan import visible_text, without_tokens
from tests.integration.recogniser_measure import FIRST, HARD_TEMPLATES, LAST

_WORD = re.compile(r"[A-Za-z]+")


def name_words_in(text: str) -> list[str]:
    """The listed name words in text outside tokens, lower case, in order."""
    blanked = without_tokens(visible_text(text))
    return [w.lower() for w in _WORD.findall(blanked) if w.lower() in NAME_WORDS]


def _recall() -> tuple[int, int, int]:
    names = [f"{first} {last}" for first in FIRST for last in LAST][::23][:40]
    held = total = 0
    for name in names:
        for template in HARD_TEMPLATES["personal.name"]:
            text = template.format(lower=name.lower(), upper=name.upper(), v=name)
            total += 1
            held += bool(name_words_in(text))
    return held, total, len(names)


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def report(groups: dict[str, list[tuple[str, str]]]) -> None:
    listed = {w.lower() for w in FIRST + LAST} & NAME_WORDS
    held, total, _ = _recall()
    _out("== candidate name check (word list, any case) ==")
    _out(
        f"list: {len(GIVEN_NAMES)} given names, {len(SURNAMES)} surnames; overlap with the "
        f"recall set's {len(FIRST)} first and {len(LAST)} last names: {len(listed)} words"
    )
    _out(f"recall on the hard name rows (lower case, ALL CAPS, no cue): held {held} of {total}")
    for label, texts in groups.items():
        hits = [(where, name_words_in(text)) for where, text in texts]
        hits = [(where, words) for where, words in hits if words]
        _out(f"{label}: would also hold {len(hits)} of {len(texts)}")
        for where, words in hits:
            _out(f"    {where}: {sorted(set(words))}")
