"""Pseudonymise free text by replacing values we already know.

Slice 0 handles the values a submission itself declares (claimant name, phone, plate,
account and so on) wherever they reappear in its free text, in any spacing or case.
Detecting unknown entities in free text (names, plates in emails and OCR) comes with the
text pseudonymiser in slice 1; until then this is a known gap (docs/weaknesses.md).
"""

from __future__ import annotations

import re

_MIN_LENGTH = 4
_SEPARATORS = r"[\s\-./,_]*"


def _flexible_pattern(value: str) -> re.Pattern[str] | None:
    chars = re.sub(r"[^0-9A-Za-z]", "", value)
    if len(chars) < _MIN_LENGTH:
        return None
    return re.compile(_SEPARATORS.join(re.escape(c) for c in chars), re.IGNORECASE)


def replace_known_values(text: str, replacements: dict[str, str]) -> str:
    """Replace each known clear value with its token: first exact occurrences (any case),
    then the same characters with other spacing or punctuation, then the last ten digits
    of long numbers (a phone written without its country code)."""
    ordered = sorted(replacements.items(), key=lambda item: -len(item[0]))
    for value, token in ordered:
        if len(value.strip()) >= _MIN_LENGTH:
            text = re.sub(re.escape(value.strip()), token, text, flags=re.IGNORECASE)
    variants: list[tuple[str, str]] = []
    for value, token in ordered:
        variants.append((value, token))
        digits = re.sub(r"\D", "", value)
        if len(digits) >= 10:
            variants.append((digits[-10:], token))
    for value, token in sorted(variants, key=lambda item: -len(item[0])):
        pattern = _flexible_pattern(value)
        if pattern is not None:
            text = pattern.sub(token, text)
    return text
