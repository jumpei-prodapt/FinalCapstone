"""OCR misreads and near spellings of a value (ADR-138, W195).

A poor scan reads a character as its look-alike: 0 and O, 1 and I or l, 5 and S, 8 and B,
2 and Z, 6 and G. A misread value is still personal data, so the rules that find values
must see through these swaps. This module has the pieces they share:

- `fold(char)`: one canonical character per look-alike group, case folded, so a value and
  its misreads fold to the same string ("MH 12 AB 1234", "mh12a81234" -> "mh12a81234");
- `folded_stream(text)`: the letters and digits of a text, folded, with where each sits in
  the text, so a value split by spaces or hyphens is still one run;
- `within_one_edit(a, b)`: whether two strings differ by at most one insertion, deletion
  or substitution (a dropped or doubled letter, which a look-alike table cannot explain);
- `near_matches(stream, key)`: where a folded value sits in a folded stream, exactly or
  one edit away, in time linear in the text (a half of the key must appear exactly).

The table is the common look-alike pairs of printed Latin text, written for this rule; the
near-real generator draws its misreads from a similar table (scripts/datagen/nearreal/
values.OCR_CONFUSIONS), so recall measured with it is an upper bound (W205).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

# Look-alike groups, each folded to its first member (lower case).
_GROUPS = ("0oOQD", "1iIlL|", "5sS", "8bB", "2zZ", "6gG")
_FOLD: dict[str, str] = {}
for _group in _GROUPS:
    for _char in _group:
        _FOLD[_char] = _group[0]

# Characters a misread puts in a digit's place, and in a letter's place.
DIGIT_LOOKALIKES = "OoQDIil|SsBZzG"
LETTER_LOOKALIKES = "015826"
TO_DIGIT = {c: _FOLD[c] for c in DIGIT_LOOKALIKES}
TO_LETTER = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"}


def fold(char: str) -> str:
    return _FOLD.get(char, char.lower())


def fold_text(text: str) -> str:
    """Letters and digits only, folded: the key a value is compared by."""
    return "".join(fold(c) for c in text if c.isalnum())


@dataclass(frozen=True)
class Stream:
    chars: str  # folded letters and digits
    at: list[int]  # at[i]: index in the text of chars[i]


def folded_stream(text: str) -> Stream:
    chars: list[str] = []
    at: list[int] = []
    for i, c in enumerate(text):
        if c.isalnum() and c.isascii():
            chars.append(fold(c))
            at.append(i)
    return Stream("".join(chars), at)


def within_one_edit(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1 :]


def _occurrences(haystack: str, needle: str) -> Iterator[int]:
    start = haystack.find(needle)
    while start >= 0:
        yield start
        start = haystack.find(needle, start + 1)


def near_matches(stream: Stream, key: str, edits: int) -> list[tuple[int, int, bool]]:
    """(start, end, exact) in stream.chars where key sits, exactly (after folding) or, with
    edits=1, one edit away, never overlapping: exact places first, then the others left to
    right. A one-edit match keeps one half of the key unchanged, so only the places where a
    half appears are tried: linear in the text for a fixed key."""
    exact = list(_occurrences(stream.chars, key))
    found = [(s, s + len(key), True) for s in exact]
    covered = bytearray(len(stream.chars) + 1)
    for s in exact:
        covered[s : s + len(key)] = b"\x01" * len(key)
    if edits >= 1 and len(key) >= 2:
        half = len(key) // 2
        left, right = key[:half], key[half:]
        starts: set[int] = set(_occurrences(stream.chars, left))
        for pos in _occurrences(stream.chars, right):
            starts.update((pos - half - 1, pos - half, pos - half + 1))
        last_end = -1
        for start in sorted(starts):
            if start < last_end:
                continue
            for length in (len(key), len(key) - 1, len(key) + 1):
                end = start + length
                if start < 0 or end > len(stream.chars):
                    continue
                if any(covered[start:end]):
                    continue
                if within_one_edit(stream.chars[start:end], key):
                    found.append((start, end, False))
                    last_end = end
                    break
    return sorted(found)
