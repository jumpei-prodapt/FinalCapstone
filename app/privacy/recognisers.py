"""Recognisers for sensitive values in free text (ADR-031).

Each rule is a function from text to candidate spans of one data class. Rules run in the
order of RULES; a later rule never takes characters an earlier rule took, but keeps the
parts of its span that are still free (masking a piece of a value is safer than leaving
it). Every rule leans towards masking: when a shape is ambiguous it is masked (ADR-028).

Kinds of rules, so a miss can be traced to one of them:
- cue: a context word followed by a value ("account 1234...", "engine number ...");
- shape: a fixed format with its validity checks (Verhoeff for Aadhaar, state codes for
  plates and licences, the IFSC's fifth character), also when spaces split the value;
- word list: names, addresses and diagnoses, which have no format (wordlists.py);
- catch-all: long digit runs and any x@y handle, masked even with no context.

Every pattern is bounded or anchored so that its cost grows linearly with the text (the
input limit is 500,000 characters; tests/unit checks long adversarial runs).
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache

from app.privacy.misreads import (
    DIGIT_LOOKALIKES,
    LETTER_LOOKALIKES,
    TO_DIGIT,
    TO_LETTER,
    fold_text,
)
from app.privacy.name_words import NAME_WORDS
from app.privacy.wordlists import (
    BODY_PARTS,
    BUSINESS_SUFFIXES,
    COMMON_CAPITALISED,
    FUNCTION_WORDS,
    HINGLISH_WORDS,
    MEDICAL_TERMS,
    MONEY_WORDS,
    NAME_TITLES,
    ORDINARY_WORDS,
    PERSON_VERBS,
    PLACE_NAMES,
    STATE_CODES,
    STREET_WORDS,
)


@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int
    data_class: str


Rule = Callable[[str], Iterable[Span]]

_EDGE_JUNK = " \t\r\n.,;:()[]{}<>\"'"
# Words and signs between a cue and its value: "Engine No.K12", "number: X", "policy is X".
# A word must end at a word boundary; a sign may touch the value.
_FILLER = r"(?:[ \t]{0,3}(?:(?:no|number|num|is|was)\b\.?|[#:\-])){0,4}\s{0,3}"
_NOT_ALNUM_BEFORE = r"(?<![A-Za-z0-9])"
_NOT_ALNUM_AFTER = r"(?![A-Za-z0-9])"


def _spans(
    pattern: re.Pattern[str],
    text: str,
    data_class: str,
    group: str | int = 0,
    check: Callable[[re.Match[str]], bool] | None = None,
) -> Iterator[Span]:
    for match in pattern.finditer(text):
        if check is None or check(match):
            yield Span(match.start(group), match.end(group), data_class)


def _has_digit(match: re.Match[str], group: str = "v") -> bool:
    return any(c.isdigit() for c in match.group(group))


# --- e-mail addresses and handles ---

# Each pattern starts only where a run of its characters starts and is bounded in length,
# so a long run without an @ costs linear time. A longer local part is not masked here;
# the self-check then fails the text closed.
_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63}){1,8}"
)
_HANDLE_CHARS = r"[^\s@<>()\[\]{},;:\"']"
_HANDLE = re.compile(rf"(?<!{_HANDLE_CHARS}){_HANDLE_CHARS}{{1,64}}@{_HANDLE_CHARS}{{1,64}}")


def emails(text: str) -> Iterator[Span]:
    return _spans(_EMAIL, text, "personal.email")


def upi_handles(text: str) -> Iterator[Span]:
    """Any x@y left after e-mail addresses (UPI ids have no dot after the @). Also the
    catch-all for handles: an unknown x@y is masked rather than kept."""
    return _spans(_HANDLE, text, "financial.upi")


# --- cue rules: a context word decides the class, before any shape rule ---

_ACCOUNT_CUE = re.compile(
    r"(?:account|\ba/c\b|\bacct\b|\bac\b)" + _FILLER + r"(?P<v>\d[\d \-]{6,22}\d)", re.IGNORECASE
)
_POLICY_CUE = re.compile(
    r"policy" + _FILLER + r"(?P<v>[A-Za-z0-9][A-Za-z0-9/\-]{4,40}[A-Za-z0-9])", re.IGNORECASE
)
# Engine numbers are also written in groups ("K12M 1234 5678"): after the first piece, up
# to three more groups joined by one space or hyphen, each holding a digit or four or more
# capitals, so "as per RC" stays. A first piece shorter than six characters counts only
# with a group after it, so "Engine 1197 cc" keeps its displacement.
_ENGINE_GROUP = r"(?:[ \-](?:(?=[A-Za-z]{0,7}\d)[A-Za-z0-9]{2,8}|(?-i:[A-Z]{4,8}))(?![A-Za-z0-9]))"
_ENGINE_CUE = re.compile(
    r"engine"
    + _FILLER
    + r"(?P<v>[A-Za-z0-9][A-Za-z0-9/\-]{4,30}[A-Za-z0-9]"
    + _ENGINE_GROUP
    + r"{0,3}|[A-Za-z0-9]{3,6}"
    + _ENGINE_GROUP
    + r"{1,3})",
    re.IGNORECASE,
)
_LICENCE_CUE = re.compile(
    r"(?:licen[cs]e|\bDL\b)" + _FILLER + r"(?P<v>[A-Za-z]{2}[ \-]?\d{2}[0-9 \-]{6,16}\d)",
    re.IGNORECASE,
)
_VIN_CUE = re.compile(
    r"(?:chassis|\bvin\b|\bframe\b)"
    + _FILLER
    + r"(?P<v>[A-Za-z0-9][A-Za-z0-9\- ]{9,22}[A-Za-z0-9])",
    re.IGNORECASE,
)
_PHONE_CUE = re.compile(
    r"(?:phone|mobile|\bmob\b|\btel\b|telephone|contact|whatsapp|\bph\b|call(?:\s+me)?(?:\s+on|\s+at)?)"
    + _FILLER
    + r"(?P<v>\+?\d[\d \-()]{7,16}\d)",
    re.IGNORECASE,
)
_PAN_CUE = re.compile(
    r"(?:\bpan\b|permanent\s+account\s+number)(?:\s+card)?"
    + _FILLER
    + r"(?P<v>[A-Za-z]{5}[ \t\r\n\-./]{0,3}\d{4}[ \t\r\n\-./]{0,3}[A-Za-z])(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_AADHAAR_CUE = re.compile(
    r"(?:aadha?ar|\buid\b)" + _FILLER + r"(?P<v>\d[\d \-]{10,14}\d)", re.IGNORECASE
)


def cued_values(text: str) -> Iterator[Span]:
    """Values after a word that names their class. These win over shape rules, so an
    account number that looks like a phone number is still an account."""
    yield from _spans(_PAN_CUE, text, "personal.pan", group="v")
    yield from _spans(_ACCOUNT_CUE, text, "financial.account", group="v")
    yield from _spans(_AADHAAR_CUE, text, "personal.aadhaar", group="v")
    yield from _spans(_LICENCE_CUE, text, "personal.licence", group="v")
    yield from _spans(_VIN_CUE, text, "vehicle.vin", group="v", check=_has_digit)
    yield from _spans(_ENGINE_CUE, text, "vehicle.engine", group="v", check=_has_digit)
    yield from _spans(_POLICY_CUE, text, "policy.number", group="v", check=_has_digit)
    yield from _spans(_PHONE_CUE, text, "personal.phone", group="v")


# --- shape rules ---


def _dihedral(j: int, k: int) -> int:
    """Multiplication in the dihedral group D5, Verhoeff's d table."""
    if j < 5:
        return (j + k) % 5 if k < 5 else (j + k - 5) % 5 + 5
    return (j - 5 - k) % 5 + 5 if k < 5 else (j - k) % 5


_VERHOEFF_D = tuple(tuple(_dihedral(j, k) for k in range(10)) for j in range(10))
_VERHOEFF_P1 = (1, 5, 7, 6, 2, 8, 3, 0, 9, 4)  # Verhoeff's permutation; row i is its i-th power
_VERHOEFF_P: list[tuple[int, ...]] = [tuple(range(10))]
for _ in range(7):
    _VERHOEFF_P.append(tuple(_VERHOEFF_P1[n] for n in _VERHOEFF_P[-1]))


def verhoeff_valid(digits: str) -> bool:
    check = 0
    for i, char in enumerate(reversed(digits)):
        check = _VERHOEFF_D[check][_VERHOEFF_P[i % 8][int(char)]]
    return check == 0


_LICENCE = re.compile(
    _NOT_ALNUM_BEFORE + r"(?P<s>[A-Za-z]{2})[ \-]?\d{2}[ \-]?(?:19|20)\d{2}[ \-]?\d{7}(?!\d)"
)
_VIN = re.compile(_NOT_ALNUM_BEFORE + r"[A-Za-z0-9]{17}" + _NOT_ALNUM_AFTER)
_PAN = re.compile(_NOT_ALNUM_BEFORE + r"[A-Za-z]{5}[0-9]{4}[A-Za-z]" + _NOT_ALNUM_AFTER)
_IFSC = re.compile(_NOT_ALNUM_BEFORE + r"[A-Za-z]{4}0[A-Za-z0-9]{6}" + _NOT_ALNUM_AFTER)
_AADHAAR = re.compile(_NOT_ALNUM_BEFORE + r"[2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4}" + _NOT_ALNUM_AFTER)
# The district may carry a letter in Delhi ("DL 3C AB 1234", ADR-138).
_PLATE = re.compile(
    _NOT_ALNUM_BEFORE
    + r"(?P<s>[A-Za-z]{2})[ \-.]?\d{1,2}[A-Za-z]?[ \-.]?(?:[A-Za-z]{1,3}[ \-.]?)?\d{4}"
    + _NOT_ALNUM_AFTER
)
# The number written without its leading zeros ("MH 12 AB 123", "MH12 AB 123"), or with
# a digit lost to a poor scan: capitals and separators only, so ordinary lower-case words
# around a small number are not read as a plate.
_UNPADDED_PLATE = re.compile(
    _NOT_ALNUM_BEFORE
    + r"(?P<s>[A-Z]{2})[ \-.]?\d{1,2}[A-Z]?[ \-.][A-Z]{1,3}[ \-.]\d{1,3}"
    + _NOT_ALNUM_AFTER
)
_BH_PLATE = re.compile(
    _NOT_ALNUM_BEFORE + r"\d{2}[ \-.]?BH[ \-.]?\d{4}[ \-.]?[A-Za-z]{1,2}" + _NOT_ALNUM_AFTER,
    re.IGNORECASE,
)
_MOBILE = re.compile(r"(?<![A-Za-z0-9+])(?:(?:\+|00)?91[ \-]?|0)?[6-9]\d{2}(?:[ \-]?\d){7}(?!\d)")
_POLICY_SHAPE = re.compile(
    _NOT_ALNUM_BEFORE + r"POL[\-/][A-Za-z0-9][A-Za-z0-9/\-]{3,40}[A-Za-z0-9]"
)
# Insurers' formats vary (OG-24-1234-12345678, 3001/12345678/00): a code in three or more
# parts with nine or more digits. Dates (at most eight digits) and claim ids stay readable.
_REFERENCE_SHAPE = re.compile(
    r"(?<![\w/\-])[A-Za-z0-9]{1,20}(?:[\-/][A-Za-z0-9]{1,20}){2,8}(?![\w/\-])"
)


def _state(match: re.Match[str]) -> bool:
    return match.group("s").upper() in STATE_CODES


def _letters_and_digits(match: re.Match[str]) -> bool:
    value = match.group()
    return any(c.isdigit() for c in value) and any(c.isalpha() for c in value)


def shaped_values(text: str) -> Iterator[Span]:
    """Fixed formats written as one piece: licence (state, RTO, year, seven digits), VIN
    (17 letters and digits; the I, O, Q ban is not relied on), PAN (five letters, four
    digits, one letter, whatever the holder type), IFSC, Aadhaar (Verhoeff), plates,
    Indian mobiles, policy-like references."""
    yield from _spans(_LICENCE, text, "personal.licence", check=_state)
    yield from _spans(_VIN, text, "vehicle.vin", check=_letters_and_digits)
    yield from _spans(_PAN, text, "personal.pan")
    yield from _spans(_IFSC, text, "financial.ifsc")
    yield from _spans(
        _AADHAAR,
        text,
        "personal.aadhaar",
        check=lambda m: verhoeff_valid(re.sub(r"\D", "", m.group())),
    )
    yield from _spans(_PLATE, text, "vehicle.plate", check=_state)
    yield from _spans(_UNPADDED_PLATE, text, "vehicle.plate", check=_state)
    yield from _spans(_BH_PLATE, text, "vehicle.plate")
    yield from _spans(_MOBILE, text, "personal.phone")
    yield from _spans(_POLICY_SHAPE, text, "policy.number")
    yield from _spans(
        _REFERENCE_SHAPE,
        text,
        "policy.number",
        check=lambda m: sum(c.isdigit() for c in m.group()) >= 9,
    )


# Values split by spaces, dots, hyphens or line breaks ("ABCDE 1234 F", OCR breaks): the
# pieces are joined and the joined form must be one of these shapes exactly. Letters must
# be upper case, so ordinary words in a sentence do not join into a code.
_JOINED_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("personal.pan", re.compile(r"[A-Z]{5}\d{4}[A-Z]")),
    ("financial.ifsc", re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")),
    ("personal.licence", re.compile(r"(?P<s>[A-Z]{2})\d{2}(?:19|20)\d{2}\d{7}")),
    ("vehicle.plate", re.compile(r"(?P<s>[A-Z]{2})\d{1,2}[A-Z]{0,4}\d{4}")),
    ("vehicle.vin", re.compile(r"(?=.*\d)(?=.*[A-Z])[A-Z0-9]{17}")),
    ("personal.aadhaar", re.compile(r"[2-9]\d{11}")),
    ("personal.phone", re.compile(r"(?:91|0)?[6-9]\d{9}")),
    ("financial.account", re.compile(r"\d{12,18}")),
)
_PIECE = re.compile(r"[A-Za-z0-9]+")
# The shortest joined or misread shape: a plate, two letters, one digit and four digits.
_SHORTEST_SHAPE = 7
_JOIN_GAP = re.compile(r"[ \t\r\n.\-/]{1,3}")
_MAX_PIECES = 6
# The lengths each shape can fullmatch (its regex's least and greatest width; a unit test
# keeps them in step). Joins are tried per length, so a run of short pieces ("AB 12 AB 12
# ...", review 2026-12-16) costs a dictionary lookup per join, not a regex per shape.
_JOINED_LENGTHS: dict[str, tuple[int, int]] = {
    "personal.pan": (10, 10),
    "financial.ifsc": (11, 11),
    "personal.licence": (15, 15),
    "vehicle.plate": (7, 12),
    "vehicle.vin": (17, 17),
    "personal.aadhaar": (12, 12),
    "personal.phone": (10, 12),
    "financial.account": (12, 18),
}


def _by_length(
    shapes: tuple[tuple[str, re.Pattern[str]], ...], lengths: dict[str, tuple[int, int]]
) -> dict[int, tuple[tuple[str, re.Pattern[str]], ...]]:
    """For each length, the shapes that can match a value that long, in their order."""
    longest = max(high for _, high in lengths.values())
    return {
        n: tuple(
            (data_class, shape)
            for data_class, shape in shapes
            if lengths[data_class][0] <= n <= lengths[data_class][1]
        )
        for n in range(longest + 1)
    }


_JOINED_BY_LENGTH = _by_length(_JOINED_SHAPES, _JOINED_LENGTHS)


def _gaps_fit(text: str, pieces: list[re.Match[str]], gap: re.Pattern[str]) -> list[bool]:
    """Whether the gap after each piece joins it to the next one: read once per text, not
    once per join that crosses it."""
    return [
        gap.fullmatch(text, pieces[k].end(), pieces[k + 1].start()) is not None
        for k in range(len(pieces) - 1)
    ]


# A text that repeats a few pieces asks about the same joins again and again; the answer
# depends only on the joined string, so it is kept (bounded; a cache miss costs nothing).
@lru_cache(maxsize=4096)
def _joined_class(joined: str) -> str | None:
    for data_class, shape in _JOINED_BY_LENGTH.get(len(joined), ()):
        match = shape.fullmatch(joined)
        if match is None:
            continue
        if "s" in shape.groupindex and match.group("s") not in STATE_CODES:
            continue
        if data_class == "personal.aadhaar" and not verhoeff_valid(joined):
            continue
        return data_class
    return None


def split_values(text: str) -> Iterator[Span]:
    pieces = [m for m in _PIECE.finditer(text) if not any(c.islower() for c in m.group())]
    words = [m.group() for m in pieces]
    joins = _gaps_fit(text, pieces, _JOIN_GAP)
    for i, first in enumerate(pieces):
        best: Span | None = None
        joined = words[i]
        for j in range(i + 1, min(len(pieces), i + _MAX_PIECES)):
            if not joins[j - 1]:
                break
            joined += words[j]
            if len(joined) > 20:
                break
            if len(joined) < _SHORTEST_SHAPE:
                continue  # no shape is this short
            data_class = _joined_class(joined)
            # A VIN is the loosest shape: it replaces a shorter, specific match only when
            # the pieces it adds hold a digit, so "<PAN pieces> CLAIMED" stays a PAN and
            # the word stays readable, while "<PAN pieces> 6100001" is masked whole.
            if data_class is None:
                continue
            if (
                data_class != "vehicle.vin"
                or best is None
                or any(c.isdigit() for c in text[best.end : pieces[j].end()])
            ):
                best = Span(first.start(), pieces[j].end(), data_class)
        if best is not None:
            yield best


# Values a poor scan misread (ADR-138): a look-alike in a digit's place ("MH 12 AB 12S4")
# or a digit in a letter's place ("A8CDE1234F"). Pieces in any case are joined as above
# and read with look-alikes allowed; the value counts when one or two characters had to be
# swapped back and the swapped form passes the strict checks (state code, Verhoeff, a
# mobile's first digit). Values with no swap are left to the strict rules.
_DT = f"[0-9{DIGIT_LOOKALIKES}]"
_LT = f"[A-Za-z{LETTER_LOOKALIKES}]"
_MISREAD_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("personal.licence", re.compile(rf"(?P<L>{_LT}{{2}})(?P<D>{_DT}{{13}})")),
    ("personal.pan", re.compile(rf"(?P<L>{_LT}{{5}})(?P<D>{_DT}{{4}})(?P<L2>{_LT})")),
    ("financial.ifsc", re.compile(rf"(?P<L>{_LT}{{4}})(?P<D>{_DT})[A-Za-z0-9]{{6}}")),
    (
        "vehicle.plate",
        re.compile(rf"(?P<L>{_LT}{{2}})(?P<D>{_DT}{{1,2}})(?P<L2>{_LT}{{0,3}})(?P<D2>{_DT}{{4}})"),
    ),
    ("personal.aadhaar", re.compile(rf"(?P<D>{_DT}{{12}})")),
    ("personal.phone", re.compile(rf"(?:91|0)?(?P<D>{_DT}{{10}})")),
    ("financial.account", re.compile(rf"(?P<D>{_DT}{{12,18}})")),
)
_MISREAD_LENGTHS: dict[str, tuple[int, int]] = {
    "personal.licence": (15, 15),
    "personal.pan": (10, 10),
    "financial.ifsc": (11, 11),
    "vehicle.plate": (7, 11),
    "personal.aadhaar": (12, 12),
    "personal.phone": (10, 12),
    "financial.account": (12, 18),
}
_MISREAD_BY_LENGTH = _by_length(_MISREAD_SHAPES, _MISREAD_LENGTHS)
_MAX_SWAPS = 2
# Pieces of one misread value: joined by a space, hyphen or slash, or by a dot with no
# space after it (a full stop ends a sentence, not a value).
_MISREAD_GAP = re.compile(r"[ \t\-/]{1,2}|\.(?=[A-Za-z0-9])")


def _swapped(match: re.Match[str]) -> tuple[list[int], str]:
    """(where look-alikes were swapped back, the value with digits and letters put back,
    upper case)."""
    swapped: list[int] = []
    chars = list(match.group())
    for name in match.re.groupindex:
        start, end = match.span(name)
        for i in range(max(start, 0), max(end, 0)):
            c = chars[i]
            if name.startswith("D") and not c.isdigit():
                chars[i] = TO_DIGIT[c]
                swapped.append(i)
            elif name.startswith("L") and c.isdigit():
                chars[i] = TO_LETTER[c]
                swapped.append(i)
    return swapped, "".join(chars).upper()


@lru_cache(maxsize=4096)
def _misread_class(joined: str, lone: frozenset[int], lower_pieces: bool) -> str | None:
    """The class of a joined value read with one or two look-alikes swapped back. A swap
    inside a piece of one character ("I", "O" as a word) does not count: that is a word.
    Pieces with lower-case letters are read as a plate only, which a state code anchors."""
    for data_class, shape in _MISREAD_BY_LENGTH.get(len(joined), ()):
        if lower_pieces and data_class != "vehicle.plate":
            continue
        match = shape.fullmatch(joined)
        if match is None:
            continue
        swapped, value = _swapped(match)
        if not 1 <= len(swapped) <= _MAX_SWAPS or lone.intersection(swapped):
            continue
        digits = value[match.start("D") : match.end("D")]
        if data_class in ("personal.licence", "vehicle.plate") and value[:2] not in STATE_CODES:
            continue
        if lower_pieces and not any(c.isalpha() for c in match.group("L2")):
            continue  # "as 2026-12-15": a date after a word, no series letter
        if data_class == "personal.licence" and digits[2:4] not in ("19", "20"):
            continue
        if data_class == "financial.ifsc" and (
            digits != "0" or sum(c.isdigit() for c in joined[5:]) < 3
        ):
            continue
        if data_class == "personal.aadhaar" and not (
            digits[0] in "23456789" and verhoeff_valid(digits)
        ):
            continue
        if data_class == "personal.phone" and digits[0] not in "6789":
            continue
        return data_class
    return None


_ANY_PIECE = re.compile(r"[A-Za-z0-9]+")


def misread_values(text: str) -> Iterator[Span]:
    """One piece in any case ("mh12a81234"), or up to six pieces ("MH 12 A8 1234"), as
    split_values, read as a value with one or two look-alike characters swapped back.
    Pieces in lower case count as a plate only: other lower-case words beside numbers are
    ordinary text ("Jan 2026 to 31" is not an IFSC)."""
    pieces = list(_ANY_PIECE.finditer(text))
    words = [m.group() for m in pieces]
    lower = [any(c.islower() for c in word) for word in words]
    joins = _gaps_fit(text, pieces, _MISREAD_GAP)
    # A start whose pieces, up to where joining stops, hold fewer characters than the
    # shortest shape ("a-a-a-...") is passed over without trying a join.
    run_end = list(range(len(pieces)))  # the last piece joining reaches from each one
    for k in range(len(pieces) - 2, -1, -1):
        if joins[k]:
            run_end[k] = run_end[k + 1]
    total = [0]  # characters in the pieces before each one
    for word in words:
        total.append(total[-1] + len(word))
    i = 0
    while i < len(pieces):
        last = min(run_end[i], i + _MAX_PIECES - 1)
        if total[last + 1] - total[i] < _SHORTEST_SHAPE:
            i += 1
            continue
        first = pieces[i]
        best: tuple[int, Span] | None = None
        joined = ""
        has_lower = False
        lone: set[int] = set()
        for j in range(i, min(len(pieces), i + _MAX_PIECES)):
            piece = words[j]
            if j > i and not joins[j - 1]:
                break
            if len(piece) == 1:
                lone.add(len(joined))
            joined += piece
            has_lower = has_lower or lower[j]
            if len(joined) > 20:
                break
            if len(joined) < _SHORTEST_SHAPE:
                continue  # no shape is this short
            data_class = _misread_class(joined, frozenset(lone), j > i and has_lower)
            if data_class is not None:
                best = (j, Span(first.start(), pieces[j].end(), data_class))
        if best is None:
            i += 1
            continue
        yield best[1]
        i = best[0] + 1


# Values right after the word that names their class, damaged by a poor scan: one
# character lost ("PAN: UXWPG466H"), a look-alike in a place the strict rules and
# misread_values do not fold, or a separator moved ("IFSC code UTIB 005049"). The cue says
# what the value is, so a value of about the right length and mix of letters and digits
# is masked as that class (ADR-156). Exact values are found by the rules before this one.
_NEAR_CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "personal.pan",
        re.compile(r"(?:\bpan\b|permanent\s+account\s+number)(?:\s+card)?" + _FILLER, re.I),
    ),
    ("financial.ifsc", re.compile(r"\bifsc\b(?:\s+code)?" + _FILLER, re.I)),
    (
        "vehicle.plate",
        re.compile(
            r"(?:\bregn?\b\.?|\bregistration\b|\bvehicle\b|\bcar\b|\bbike\b|\bscooter\b"
            r"|\btruck\b)(?P<label>" + _FILLER + r")",
            re.I,
        ),
    ),
    (
        "personal.phone",
        re.compile(
            r"(?:\bphone\b|\bmobile\b|\bmob\b|\bcell\b|\btel\b|\bwhatsapp\b|\bph\b"
            r"|\bcontact\b|reach\s+me\s+(?:on|at)|alternate\s+(?:no|number))" + _FILLER,
            re.I,
        ),
    ),
    ("financial.account", re.compile(r"(?:account|\ba/c\b|\bacct\b|\bac\b)" + _FILLER, re.I)),
)
_NEAR_PIECE = re.compile(r"[A-Za-z0-9]+")
_NEAR_GAP = re.compile(r"[ \t\-./]{1,2}")
_NEAR_LENGTH = {
    "personal.pan": (8, 11),
    "financial.ifsc": (9, 12),
    "vehicle.plate": (6, 11),
    "personal.phone": (9, 13),
    "financial.account": (8, 20),
}


def _near_class_fits(data_class: str, joined: str, labelled: bool) -> bool:
    low, high = _NEAR_LENGTH[data_class]
    if not low <= len(joined) <= high:
        return False
    letters = sum(c.isalpha() for c in joined)
    digits = len(joined) - letters
    as_digits = sum(c.isdigit() or c in TO_DIGIT for c in joined)
    if data_class == "personal.pan":
        return letters >= 3 and digits >= 2
    if data_class == "financial.ifsc":
        head = "".join(TO_LETTER.get(c, c) for c in joined[:3])
        return head.isalpha() and "0" in joined[3:5].replace("O", "0") and digits >= 1
    if data_class == "vehicle.plate":
        if letters < 2 or digits < 2:
            return False
        state = "".join(TO_LETTER.get(c, c) for c in joined[:2]).upper()
        return labelled or state in STATE_CODES or (joined[:2].isdigit() and "BH" in joined)
    return as_digits == len(joined) and digits >= len(joined) - 2  # phone, account


def cued_near_values(text: str) -> Iterator[Span]:
    for data_class, cue in _NEAR_CUES:
        for match in cue.finditer(text):
            labelled = bool(match.groupdict().get("label", "").strip())
            pieces: list[re.Match[str]] = []
            pos, case = match.end(), ""
            if text.startswith("+", pos):
                pos += 1  # a country code's plus
            while len(pieces) < 5:
                piece = _NEAR_PIECE.match(text, pos)
                if piece is None:
                    break
                word = piece.group()
                if word.isalpha() and len(word) >= 4 and (pieces or data_class == "vehicle.plate"):
                    break  # a word, not a piece of a code
                letters = "".join(c for c in word if c.isalpha() and c not in TO_DIGIT)
                piece_case = "lower" if letters.islower() else "upper" if letters else ""
                if case and piece_case and piece_case != case:
                    break  # "KA 05 was": a word of the sentence after a code
                case = case or piece_case
                pieces.append(piece)
                gap = _NEAR_GAP.match(text, piece.end())
                if gap is None:
                    break
                pos = gap.end()
            for last in range(len(pieces), 0, -1):
                joined = "".join(p.group() for p in pieces[:last])
                if _near_class_fits(data_class, joined, labelled):
                    yield Span(pieces[0].start(), pieces[last - 1].end(), data_class)
                    break


# --- word-list rules: addresses, diagnoses, names ---

_CLAUSE_END = re.compile(r"[.;!?](?=\s|$)|\n|,\s+but\b|\s+but\s")
# Not after "CL-": a claim number of six digits is not a PIN code (W193).
_PIN = re.compile(r"(?<![\w])(?<!(?i:CL)-)[1-9]\d{2} ?\d{3}(?![\w])")
_ADDRESS_CUE = re.compile(
    r"(?:\bI\s+live\s+at|\bliving\s+at|\bresid(?:e|ing)\s+at|\bresident\s+of|\baddress(?:\s+is)?"
    r"|\baddr\.?|\blocated\s+at|\bstaying\s+at)[ \t]?:?[ \t]?",
    re.IGNORECASE,
)
_STREET_ALT = "|".join(STREET_WORDS)
_CAP_WORDS = r"[A-Z][A-Za-z'\-]{0,30}\.?(?:[ \t][A-Z][A-Za-z'\-]{0,30}\.?){0,3}"
_PIN_TAIL = r"(?:[ \t]?[\-,]?[ \t]?[1-9]\d{2} ?\d{3}(?!\d))?"
_HOUSE = re.compile(
    r"(?<![\w])(?:(?i:flat|plot|house|door|shop|villa)|H\.?[ ]?No\.?|D\.?[ ]?No\.?|No\.?)"
    r"[ \t]?(?:No\.?[ \t]?)?:?[ \t]?\d{1,5}[A-Za-z]?(?:[/\-]\d{1,5}[A-Za-z]?){0,3}"
    rf"(?:[ \t]{_CAP_WORDS})?(?:,[ \t]?(?:{_CAP_WORDS}|\d{{1,5}}[A-Za-z]?)){{0,6}}" + _PIN_TAIL
)
_STREET = re.compile(
    r"(?<![\w])\d{1,5}[A-Za-z]?(?:/\d{1,5})?,?[ \t](?:[A-Z][A-Za-z.'\-]{0,30}[ \t]){0,3}"
    rf"(?:{_STREET_ALT})\b(?:,[ \t]?[A-Z][A-Za-z]{{1,30}}){{0,6}}" + _PIN_TAIL
)
_STREET_WORD = re.compile(rf"\b(?:{_STREET_ALT})\b", re.IGNORECASE)


def _clause_end(text: str, start: int, limit: int) -> int:
    match = _CLAUSE_END.search(text, start, min(len(text), start + limit))
    return match.start() if match else min(len(text), start + limit)


# "and my licence is": "and" or "but" with "my" or "our" starts a new clause about
# something the writer owns, not a part of the address (ADR-094). Only a cued address
# without a PIN code ends here, and only when no address word follows in the clause
# ("and my flat is on the 4th floor" keeps the whole stretch). "and the library" or
# "and I cross" do not end it: landmarks and Roman-numbered roads hold such words.
_NEW_CLAUSE = re.compile(r"[ \t,]+(?i:and|but)[ \t]+(?i:my|our)\b")
_ADDRESS_WORD = re.compile(
    rf"\b(?:{_STREET_ALT}|unit|wing|door|stage|storey|apt|near|opp|opposite|behind|beside"
    r"|pin|pincode|postcode)\b",
    re.IGNORECASE,
)


def _cued_address_end(text: str, start: int) -> int:
    end = _clause_end(text, start, 160)
    clause = _NEW_CLAUSE.search(text, start, end)
    if clause is None or _ADDRESS_WORD.search(text, clause.end(), end):
        return end
    return clause.start()


def addresses(text: str) -> Iterator[Span]:
    """After an address cue: up to a PIN code on the same line, else to the end of the
    clause or to "and my" / "but our" when no address word follows (ADR-094). Without a
    cue: a flat, house or door number and the comma-separated parts after it; a house
    number with a street word; or a line part that ends in a PIN code after a street word
    or a city name (not after an amount word: "estimate 185000")."""
    newlines = [i for i, c in enumerate(text) if c == "\n"]

    def line_bounds(pos: int) -> tuple[int, int]:
        k = bisect.bisect_left(newlines, pos)
        start = newlines[k - 1] + 1 if k > 0 else 0
        end = newlines[k] if k < len(newlines) else len(text)
        return start, end

    cued: list[Span] = []
    for cue in _ADDRESS_CUE.finditer(text):
        _line_start, line_end = line_bounds(cue.end())
        pin = _PIN.search(text, cue.end(), min(line_end, cue.end() + 160))
        end = pin.end() if pin else _cued_address_end(text, cue.end())
        cued.append(Span(cue.end(), end, "personal.address"))
    yield from cued
    yield from _spans(_HOUSE, text, "personal.address")
    yield from _spans(_STREET, text, "personal.address")
    cued_starts = [span.start for span in cued]
    for pin in _PIN.finditer(text):
        k = bisect.bisect_right(cued_starts, pin.start()) - 1
        if k >= 0 and cued[k].start <= pin.start() < cued[k].end:
            continue
        line_start, _line_end = line_bounds(pin.start())
        start = max(line_start, pin.start() - 120)
        boundary = max(text.rfind(". ", start, pin.start()), text.rfind(": ", start, pin.start()))
        start = boundary + 2 if boundary >= 0 else start
        words = re.findall(r"[A-Za-z]+", text[start : pin.start()])
        if not words or words[-1].lower() in MONEY_WORDS:
            continue
        city = words[-1][0].isupper()
        if city or _STREET_WORD.search(text, start, pin.start()):
            yield Span(start, pin.end(), "personal.address")


_DIAGNOSIS_CUE = re.compile(
    r"(?:treated\s+for|diagnosed\s+(?:with|as)|diagnosis(?:\s+of|\s+is|\s*:)|suffering\s+from|"
    r"suffered\s+from|complain(?:ed|s|ing)?\s+of|admitted\s+(?:for|with))\s?",
    re.IGNORECASE,
)
_BODY_ALT = "|".join(sorted(BODY_PARTS, key=len, reverse=True))
_BODY_INJURY = re.compile(
    rf"\b(?:(?:lower|upper)\s)?(?:{_BODY_ALT}|soft\stissue|internal|multiple|grievous)"
    r"\s(?:pain|ache|injury|injuries|wound|wounds)"
    r"(?:\s(?:to|of|on)\s(?:the\s|his\s|her\s|my\s)?(?:left\s|right\s)?[A-Za-z\-]{1,30})?\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
_RIGHT_OF_TERM = re.compile(
    r"(?:\s(?:of|to|in|on)\s(?:the\s|his\s|her\s|my\s)?(?:left\s|right\s)?[A-Za-z\-]{1,30}"
    rf"|\s(?:(?:left|right)\s)?(?:{_BODY_ALT})\b)?",
    re.IGNORECASE,
)


def diagnoses(text: str) -> Iterator[Span]:
    """After a cue ("treated for", "diagnosed with"): to the end of the clause (a full
    stop, a line break, or ", but"). Elsewhere: a medical term with up to three modifiers
    before it (never a negation or function word) and a body part or "of the left wrist"
    after it; pain or injury of a body part ("lower back pain", "knee injury")."""
    for cue in _DIAGNOSIS_CUE.finditer(text):
        yield Span(cue.end(), _clause_end(text, cue.end(), 120), "health.diagnosis")
    yield from _spans(_BODY_INJURY, text, "health.diagnosis")
    words = list(_WORD.finditer(text))
    for i, word in enumerate(words):
        if word.group().lower() not in MEDICAL_TERMS:
            continue
        start = word.start()
        for prev in reversed(words[max(0, i - 3) : i]):
            gap = text[prev.end() : start]
            if gap.strip() or prev.group().lower() in FUNCTION_WORDS:
                break
            start = prev.start()
        right = _RIGHT_OF_TERM.match(text, word.end())
        yield Span(start, right.end() if right else word.end(), "health.diagnosis")


# A capitalised word; two capitals before the first lower-case letter too ("DSouza").
_CAP_WORD = r"[A-Z][A-Z]?[a-z][A-Za-z'\-]{0,30}"
_NAME_RUN = re.compile(rf"(?<![A-Za-z'\-]){_CAP_WORD}(?:[ \t]{{1,3}}{_CAP_WORD}){{1,3}}")
_INITIALS = re.compile(rf"(?<![A-Za-z])(?:[A-Z]\.[ \t]?){{1,3}}{_CAP_WORD}(?:[ \t]{_CAP_WORD})?")
# One initial in lower case, as OCR gives it ("k. Pavithra"); not a run of them ("e.g.",
# "a.m."), which the dot before excludes (ADR-156).
_LOWER_INITIAL = re.compile(rf"(?<![A-Za-z.])[a-z]\.[ \t]?{_CAP_WORD}(?:[ \t]{_CAP_WORD})?")
_NAME_CUE = re.compile(
    r"(?:\b(?i:" + "|".join(NAME_TITLES) + r")\.?|\b(?i:i\s+am|i'm|my\s+name\s+is|name\s*(?:is|:)"
    r"|this\s+is|speaking\s+with|regards|sincerely|yours\s+(?:faithfully|sincerely|truly)"
    r"|thanks|thank\s+you|signed|witness|driver|owner|claimant|insured|caller\s+name"
    # Relations on Indian forms and licences (ADR-138): "S/o", "S/D/W of", "son of".
    r"|[sdw]/o|s/d/w\s+of|(?:son|daughter|wife|husband)\s+of|father'?s\s+name))"
    r"[,:]?\s{1,3}(?P<v>[A-Z][A-Za-z'\-]{0,30}(?:[ \t]{1,3}[A-Z][A-Za-z'\-]{0,30}){0,3})"
)
# Transcripts and OCR lose capitals: after "my name is" or "name:" take up to three
# lower-case words, stopping at a function word.
_NAME_CUE_LOWER = re.compile(
    r"(?i:\bmy\s+name\s+is|\bname\s*:)\s{1,3}"
    r"(?P<v>[a-z][a-z'\-]{0,30}(?:[ \t][a-z][a-z'\-]{0,30}){0,2})"
)
# "Display Name <someone@host>" or '"Display Name" <someone@host>' anywhere (e-mail
# headers, a sender field on its own). Without quotes, at most four words back, stopping at
# a function word, so "forward it to <someone@host>" keeps its sentence.
_ANGLE_ADDRESS = re.compile(r"<[^<>\s@]{1,64}@")
_QUOTED_DISPLAY_NAME = re.compile(r'"([^"\n]{1,80})"[ \t]{0,3}$')
_DISPLAY_WORD = re.compile(r"[A-Za-z][A-Za-z.'\-]{0,30}$")
_HYPHEN_NAME = re.compile(
    r"(?<![A-Za-z'\-])[A-Z][a-z]{1,30}(?:-[A-Z][a-z]{1,30}){1,3}(?![A-Za-z'\-])"
)


_NAME_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*\.?")


def _without_common_edges(
    text: str, start: int, end: int, also: frozenset[str] = frozenset()
) -> tuple[int, int]:
    """The span without leading or trailing greetings, titles and roles: "Dear Mr <name>"
    and "Claimant <name>" keep their first words readable. Words in `also` count as common
    too (listed places, for a run of capitalised words with no cue only)."""
    words = list(_NAME_WORD.finditer(text, start, end))

    def common(word: re.Match[str]) -> bool:
        w = word.group().rstrip(".").lower().removesuffix("'s")
        return w in COMMON_CAPITALISED or w in NAME_TITLES or w in also

    while words and common(words[0]):
        words.pop(0)
    while words and common(words[-1]):
        words.pop()
    return (words[0].start(), words[-1].end()) if words else (start, start)


def name_part_left(value: str) -> bool:
    """Whether a piece of a name span cut around a declared value still holds a word that
    may be a name: "Claimant", "Mr" or "Dear" left over is not one."""
    words = [w.lower().removesuffix("'s") for w in re.findall(r"[A-Za-z'\-]+", value)]
    return any(w not in COMMON_CAPITALISED and w not in NAME_TITLES for w in words)


def _display_names(text: str) -> Iterator[Span]:
    for angle in _ANGLE_ADDRESS.finditer(text):
        before = text[max(0, angle.start() - 90) : angle.start()]
        quoted = _QUOTED_DISPLAY_NAME.search(before)
        if quoted:
            offset = angle.start() - len(before)
            yield Span(offset + quoted.start(1), offset + quoted.end(1), "personal.name")
            continue
        end = start = angle.start()
        for _ in range(4):
            while start > 0 and text[start - 1] in " \t":
                start -= 1
            word = _DISPLAY_WORD.search(text, max(0, start - 31), start)
            if word is None or word.group().lower() in FUNCTION_WORDS:
                break
            start = word.start()
        if start < end and any(c.isalpha() for c in text[start:end]):
            yield Span(start, end, "personal.name")


_SUFFIX_ALT = "|".join(
    r"[ \t]".join(re.escape(part) for part in suffix.split())
    for suffix in sorted(BUSINESS_SUFFIXES, key=len, reverse=True)
)
_ORG_WORD = r"[A-Z][A-Za-z'\-]{0,30}"
# A suffix followed by a colon is the next field's label ("Garage: ..."), not a business.
_ORGANISATION = re.compile(
    rf"(?<![A-Za-z'\-])(?P<head>{_ORG_WORD}(?:[ \t]{_ORG_WORD}){{0,2}})[ \t](?:{_SUFFIX_ALT})"
    r"(?![A-Za-z'\-])(?![ \t]*:)"
)
# The word right before a candidate, on its line: an initial ("R.") counts as a word.
_WORD_BEFORE = re.compile(r"([A-Za-z'\-]+\.?)[ \t]+$")
_LETTERS = re.compile(r"[A-Za-z]+")


def organisations(text: str) -> Iterator[tuple[int, int]]:
    """Motor-trade business names the name rule leaves readable (ADR-094): one to three
    capitalised words and a business suffix ("Sample Auto Works", "Synthetic Motors").
    Fail closed, so the words stay with the name rule, when the run of capitalised words
    is longer (a capitalised word or an initial right before it), a head word is a title
    or a listed given name or surname (split into letters as the gateway's check does:
    "Rajesh's", "Rajesh-Teja"), the suffix is a field label ("Garage:"), or a name cue
    with its value ("Driver Ravi Teja Garage") or a sender's display name overlaps it.
    find_spans also drops one that touches a value already taken (a declared name)."""
    matches = list(_ORGANISATION.finditer(text))
    if not matches:
        return
    people = SpanSet(m.span() for m in _NAME_CUE.finditer(text))
    for sender in _display_names(text):
        people.claim(sender.start, sender.end)
    for match in matches:
        start, end = match.span()
        before = _WORD_BEFORE.search(text, max(0, start - 40), start)
        if before is not None and before.group(1)[0].isupper():
            continue
        head = [w.lower() for w in _LETTERS.findall(match.group("head"))]
        if any(w in NAME_TITLES or w in NAME_WORDS for w in head):
            continue
        if people.overlaps(start, end):
            continue
        yield start, end


_FOLDED_NAME_WORDS = frozenset(fold_text(w) for w in NAME_WORDS)
_ALNUM_RUN = re.compile(r"[A-Za-z0-9]+")
_TO_LOWER_LETTER = {"0": "o", "1": "l", "5": "s", "8": "b", "6": "g", "2": "z"}


def letters_view(text: str) -> str:
    """The text with a misread letter put back inside a word (ADR-138): in a run of three
    or more letters with at most two digits, a look-alike digit becomes its letter ("Raje5h"
    reads "Rajesh", "5unil" reads "Sunil"). Same length, so positions hold. Runs with more
    digits (plates, codes, "1st", "10am") are left as they are."""
    chars = list(text)
    for run in _ALNUM_RUN.finditer(text):
        word = run.group()
        digits = sum(c.isdigit() for c in word)
        if not 1 <= digits <= _MAX_SWAPS or len(word) - digits < 3:
            continue
        if not all(c.isalpha() or c in _TO_LOWER_LETTER for c in word):
            continue
        for i, c in enumerate(word):
            if c.isdigit():
                after_upper = i + 1 == len(word) or word[i + 1].isupper()
                upper = i == 0 or (word[i - 1].isupper() and after_upper)
                chars[run.start() + i] = TO_LETTER[c] if upper else _TO_LOWER_LETTER[c]
    return "".join(chars)


# --- names in any case, read by context (ADR-156) ---
#
# Transcripts, OCR and hurried letters lose capitals ("insured: tushar shinde", "MY
# BROTHER KAVYA BHAT"), so after a cue, before a verb of speaking, and beside a listed
# name word, the words are read in any case. A word stops the name when it is an ordinary
# word (FUNCTION_WORDS, COMMON_CAPITALISED, NAME_TITLES, ORDINARY_WORDS), a lower-case
# Hinglish word (HINGLISH_WORDS), a lower-case word ending in -ing or -ly ("i am writing",
# "kindly"), or holds a digit; a comma, a line break or other punctuation ends it too.

_ORDINARY = FUNCTION_WORDS | COMMON_CAPITALISED | ORDINARY_WORDS | frozenset(NAME_TITLES)
_RELATIONS = (
    r"(?:brother|sister|father|mother|son|daughter)(?:[ \-]in[ \-]law)?|wife|husband|uncle"
    r"|aunt|cousin|nephew|niece|friend|neighbou?r|colleague|spouse"
)
_ROLES = (
    r"driver|owner|claimant|insured|assured|customer|caller|witness|nominee|complainant"
    r"|applicant|proposer|policy\s?holder|beneficiary|payee|account\s+holder"
)
_ANY_CASE_CUE = re.compile(
    r"(?<![A-Za-z])(?i:"
    r"(?:mr|mrs|ms|miss|dr|shri|sri|smt|kumari|kum)\b\.?"
    r"|my\s+name\s+is|name\s+is|i\s+am|i'm|this\s+is|speaking\s+with|i,"
    # Relation marks on forms, also as OCR misreads them ("S/|", "S/0"); care of.
    r"|[sdwc][/|\\][o0|l1](?![A-Za-z])|s/d/w\s+of|(?:son|daughter|wife|husband)\s+of"
    r"|care\s+of|father'?s\s+name"
    r"|(?:(?:my|his|her|our|their|your|the)\s+)?(?:" + _RELATIONS + r")(?:'?s?\s+name)?"
    r"|regards|sincerely|faithfully|truly|thanking\s+you|signed(?:\s+by)?"
    r"|spoke|spoken|talked|speak|met|contact(?:ed)?|attn|attention"
    r"|(?:reported|told|informed|driven|attended|accompanied|handed\s+over)\s+by"
    r"|handed\s+over\s+to|statement\s+of|on\s+behalf\s+of|(?:to|with)"
    r")(?![A-Za-z])"
)
# A role is a label before a name ("Insured: tushar shinde", "Driver name - ravi", a role
# word starting its line) or a word of a sentence ("the insured bears the cost"): in a
# sentence only a capitalised or ALL-CAPS name after it is read.
_ROLE_CUE = re.compile(r"(?<![A-Za-z])(?i:(?:" + _ROLES + r")(?P<label>'?s?\s+name)?)(?![A-Za-z'])")
_CUE_TAIL = re.compile(r"[ \t]{0,3}(?:[,:\-][ \t]{0,3})?(?:\r?\n[ \t]{0,3})?")
_PHRASE_GAP = re.compile(r"[ \t]{1,3}")
_MAX_NAME_WORDS = 5
# A name written in lower case has at most three words beside its initials.
_MAX_LOWER_NAME_WORDS = 4


def _name_like(word: str, lower_ok: bool = True) -> bool:
    """Whether one word may be part of a name: an initial ("K", "K.", "k.") or a word that
    is not ordinary, in any case when lower_ok, else with a capital. "I" alone is the
    pronoun."""
    bare = word.rstrip(".")
    if len(bare) == 1:
        return word.endswith(".") or (bare.isupper() and bare != "I")
    key = bare.lower().removesuffix("'s")
    if key in _ORDINARY:
        return False
    if bare.islower():
        return lower_ok and key not in HINGLISH_WORDS and not key.endswith(("ing", "ly"))
    return True


def _phrase_words(text: str, start: int, lower_ok: bool = True) -> list[re.Match[str]]:
    """The name-like words from start, one to three spaces or tabs apart."""
    words: list[re.Match[str]] = []
    pos = start
    while len(words) < _MAX_NAME_WORDS:
        word = _NAME_WORD.match(text, pos)
        if word is None or not _name_like(word.group(), lower_ok):
            break
        if not words and word.group() == "A":
            break  # the article starting a sentence ("Caller: A stone hit the car")
        after = word.end()
        if after < len(text) and (text[after].isalnum() or text[after] in "'@"):
            break  # glued to a digit or an address: not a plain word
        words.append(word)
        gap = _PHRASE_GAP.match(text, after)
        if gap is None:
            break
        pos = gap.end()
    return words


def _real_phrase(words: list[re.Match[str]]) -> bool:
    """A name needs a word of two or more letters, two initials, or an initial with a dot:
    a lone capital after a cue ("Contact A") is not one."""
    long_words = [w for w in words if len(w.group().rstrip(".")) > 1]
    return bool(long_words) or len(words) > 1 or words[0].group().endswith(".")


# The first word of every cue above: the cue patterns are tried only where one starts, so
# a long text costs one pass of a simple word pattern (ADR-031: linear time).
_CUE_FIRST_WORDS = frozenset(
    """
    mr mrs ms miss dr shri sri smt kumari kum my name i i'm this speaking s d w c son daughter
    wife husband care father father's his her our their your the brother sister mother uncle
    aunt cousin nephew niece friend neighbour neighbor colleague spouse regards sincerely
    faithfully truly thanking signed spoke spoken talked speak met contact contacted attn
    attention reported told informed driven attended accompanied handed statement on to with
    """.split()
)
_ROLE_FIRST_WORDS = frozenset(
    """
    driver owner claimant insured assured customer caller witness nominee complainant
    applicant proposer policy policyholder beneficiary payee account
    """.split()
)
_CUE_START = re.compile(r"(?<![A-Za-z])[A-Za-z][A-Za-z']*")


def _cued_any_case(text: str) -> Iterator[Span]:
    for word in _CUE_START.finditer(text):
        first = word.group().lower()
        if first in _CUE_FIRST_WORDS:
            cue = _ANY_CASE_CUE.match(text, word.start())
            if cue is not None and not (
                cue.group().lower() in ("to", "with") and not _after_speaking(text, cue.start())
            ):
                yield from _phrase_after(text, cue.end(), lower_ok=True)
        if first.removesuffix("'s") in _ROLE_FIRST_WORDS:
            role = _ROLE_CUE.match(text, word.start())
            if role is None:
                continue
            tail = _CUE_TAIL.match(text, role.end())
            label = (
                bool(role.group("label"))
                or _starts_line(text, role.start())
                or bool(tail and tail.group().strip())
            )
            yield from _phrase_after(text, role.end(), lower_ok=label)


def _starts_line(text: str, at: int) -> bool:
    """Whether only white space stands between the start of the line and `at`. It reads
    back over the white space alone, so a long line with many role words costs each
    character once, not once per role word (review 2026-12-16: "driver is " repeated)."""
    k = at
    while k > 0 and text[k - 1] != "\n" and text[k - 1].isspace():
        k -= 1
    return k == 0 or text[k - 1] == "\n"


def _phrase_after(text: str, cue_end: int, lower_ok: bool) -> Iterator[Span]:
    tail = _CUE_TAIL.match(text, cue_end)
    start = tail.end() if tail else cue_end
    if start == cue_end and text[cue_end - 1] != ",":
        return  # a cue glued to the next word is not one
    words = _phrase_words(text, start, lower_ok)
    lower_words = sum(1 for w in words if len(w.group().rstrip(".")) > 1 and w.group().islower())
    if lower_words >= _MAX_LOWER_NAME_WORDS:
        return  # four lower-case words in a row are a sentence ("driver ne bola brake fail")
    if words and _real_phrase(words):
        yield Span(words[0].start(), words[-1].end(), "personal.name")


_SPEAKING = re.compile(r"(?i:spoke|spoken|talked|speak|speaking|told|said|wrote|sent)[ \t]+$")


def _after_speaking(text: str, at: int) -> bool:
    """Whether "to" or "with" at `at` follows a verb of speaking ("spoke to", "sent to")."""
    return _SPEAKING.search(text, max(0, at - 12), at) is not None


_PERSON_VERB = re.compile(
    r"(?<![A-Za-z0-9'\-])(?i:" + "|".join(sorted(PERSON_VERBS)) + r")(?![A-Za-z0-9'\-])"
)


def _before_person_verbs(text: str) -> Iterator[Span]:
    """One to three name-like words right before "called", "told" and the like ("manasi
    gaikwad called twice"), after the start of a line or an ordinary word."""
    for verb in _PERSON_VERB.finditer(text):
        window = max(0, verb.start() - 120)
        before = list(_NAME_WORD.finditer(text, window, verb.start()))
        run: list[re.Match[str]] = []
        edge = verb.start()
        for word in reversed(before):
            glued = (word.start() > 0 and text[word.start() - 1].isalnum()) or (
                word.end() < len(text) and text[word.end()].isalnum()
            )
            if (
                len(run) == 3
                or glued
                or (word.start() == window and window > 0)
                or not _PHRASE_GAP.fullmatch(text, word.end(), edge)
                or not _name_like(word.group())
            ):
                break
            run.insert(0, word)
            edge = word.start()
        if run and _real_phrase(run):
            yield Span(run[0].start(), run[-1].end(), "personal.name")


def _listed_with_neighbours(text: str) -> Iterator[Span]:
    """A listed given name or surname in any case or misread, with no cue and no capital
    ("spoke to rajesh", "RAJESH called"), and the name-like words right beside it
    ("rajesh sundaram", "Meenakshi<line break>Sundaram"): the whole run is one name, so no
    part of it is left in clear (ADR-138, widened by ADR-156: before, a listed word beside
    an unlisted one was left for the gateway to hold)."""
    words = list(_WORD.finditer(text))
    for i, word in enumerate(words):
        if fold_text(word.group()) not in _FOLDED_NAME_WORDS:
            continue
        first = last = i
        while first > 0 and i - first < 2 and _joins(text, words[first - 1], words[first]):
            first -= 1
        while last + 1 < len(words) and last - i < 2 and _joins(text, words[last], words[last + 1]):
            last += 1
        yield Span(words[first].start(), words[last].end(), "personal.name")


def _joins(text: str, left: re.Match[str], right: re.Match[str]) -> bool:
    """Whether two words are one name run: only spaces or line breaks between them, and
    each is a listed name word or name-like."""
    gap = text[left.end() : right.start()]
    if not gap or not gap.isspace() or len(gap) > 3:
        return False
    return all(
        fold_text(w.group()) in _FOLDED_NAME_WORDS or _name_like(w.group()) for w in (left, right)
    )


def names(text: str) -> Iterator[Span]:
    """One to four capitalised words after a cue (Mr, I am, Regards, ...); elsewhere two
    to four capitalised words, or initials and a capitalised word, unless every word is a
    common word; hyphen-joined capitalised words ("Ravi-Kumar"); lower-case words after
    "my name is"; and the display name before an e-mail address in angle brackets.
    Motor-trade business names (organisations) and listed places are left readable
    (ADR-094); other place and business names are still over-masked (W99). Misses
    lower-case and ALL-CAPS names without a cue (W24)."""
    text = letters_view(text)
    yield from _display_names(text)
    for match in _NAME_CUE_LOWER.finditer(text):
        end = match.start("v")
        for word in _WORD.finditer(text, match.start("v"), match.end("v")):
            if word.group().lower() in FUNCTION_WORDS:
                break
            end = word.end()
        if end > match.start("v"):
            yield Span(match.start("v"), end, "personal.name")
    for rule in (_NAME_CUE, _NAME_RUN, _INITIALS, _LOWER_INITIAL, _HYPHEN_NAME):
        group: str | int = "v" if rule is _NAME_CUE else 0
        # Listed places are common words only in a run with no cue (ADR-094): after
        # "Driver:" or "my name is", or as a surname after an initial, a place-like word is
        # still a name.
        places = PLACE_NAMES if rule is _NAME_RUN else frozenset()
        for match in rule.finditer(text):
            start, end = _without_common_edges(text, match.start(group), match.end(group), places)
            if start < end:
                yield Span(start, end, "personal.name")
    yield from _cued_any_case(text)
    yield from _before_person_verbs(text)
    yield from _listed_with_neighbours(text)


# --- catch-all ---

_LONG_DIGITS = re.compile(_NOT_ALNUM_BEFORE + r"\d{9,}" + _NOT_ALNUM_AFTER)
_GROUPED_DIGITS = re.compile(r"(?<![A-Za-z0-9.,])\d{2,6}(?:[ \-]\d{2,6}){2,8}" + _NOT_ALNUM_AFTER)


def long_numbers(text: str) -> Iterator[Span]:
    """Nine or more digits in a row, or ten or more in groups, with no context: masked as
    an account number in doubt (claim ids, dates and amounts are shorter or punctuated)."""
    yield from _spans(_LONG_DIGITS, text, "financial.account")
    yield from _spans(
        _GROUPED_DIGITS,
        text,
        "financial.account",
        check=lambda m: sum(c.isdigit() for c in m.group()) >= 10,
    )


# --- hospital identifiers (ADR-181) ---

# Labels as hospitals print them, also through the OCR's usual look-alikes (0 for O, 1, l
# or | for I). A label never matches inside a longer word.
_NO = r"(?:n[o0]\b\.?|number\b|#)"
_HOSPITAL_LABELS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "medical.uhid",
        re.compile(
            r"(?<![A-Za-z0-9])(?:u\.?[ \t]?h\.?[ \t]?[il1|]\.?[ \t]?d\b\.?(?:[ \t]?" + _NO + r")?"
            r"|mrn\b|m\.?r\.?d?\.?[ \t]?" + _NO + r"|(?:hospital|patient)[ \t]+id\b\.?)",
            re.IGNORECASE,
        ),
    ),
    (
        "medical.ip_number",
        re.compile(
            r"(?<![A-Za-z0-9])(?:[il1|]\.?[ \t]?p\.?[ \t]?d?\.?[ \t]?"
            + _NO
            # "IP No.:" with the "No." lost to the OCR: "IP:" right before a colon.
            + r"|[il1|]p(?:d)?(?=[ \t]{0,3}:)"
            + r"|in[ \t\-]?patient[ \t]+"
            + _NO
            + r"|admission[ \t]+"
            + _NO
            + r")",
            re.IGNORECASE,
        ),
    ),
    (
        "medical.mlc_number",
        re.compile(
            r"(?<![A-Za-z0-9])(?:m\.?[ \t]?[l1|]\.?[ \t]?c\.?[ \t]?"
            + _NO
            + r"|medico[ \t\-]?legal[ \t]+(?:case[ \t]+)?"
            + _NO
            + r")",
            re.IGNORECASE,
        ),
    ),
)
# Between a label and its value: a colon or hash, the wide gaps of a printed form, at most
# one line break (a value printed under its label).
_LABEL_GAP = re.compile(r"[ \t]{0,16}(?:[:#\-,][ \t]{0,16})?(?:\r?\n[ \t]{0,6})?")
# One run of letters, digits, / and -, then up to two more groups after one space when a
# group holds a digit ("1234 5678"), so the next word stays.
_HOSPITAL_VALUE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9/\-]{2,24}(?:[ ](?=[A-Za-z]{0,3}\d)[A-Za-z0-9/\-]{1,12}){0,2}"
)
# The shapes that carry their own label: UHID1234567, IP/2026/12345, MLC/123/26.
_SELF_LABELLED: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "medical.uhid",
        re.compile(r"(?<![A-Za-z0-9])U[ \t]?H[ \t]?[Il1|][ \t]?D[ \t]?[\-:]?[ \t]?\d{6,14}(?!\d)"),
    ),
    (
        "medical.ip_number",
        re.compile(
            # IP/2026/12345, also as the OCR damages it: the I read as / or ' or lost, a
            # slash lost or read as a letter ("P2026/12345", "IP/2026x12345").
            r"(?<![A-Za-z0-9])[Il1|/'!]?PD?[ \t]?/?[ \t]?(?:19|20)\d{2}[ \t]?[/xX]?[ \t]?\d{3,8}"
            r"(?![A-Za-z0-9])"
        ),
    ),
    (
        "medical.mlc_number",
        re.compile(
            r"(?<![A-Za-z0-9])M[L1|]C[ \t]?/[ \t]?\d{1,6}[ \t]?/[ \t]?\d{2,4}(?![A-Za-z0-9])"
        ),
    ),
)


def _labelled_value(text: str, at: int) -> tuple[int, int] | None:
    """The value right after a label ending at `at`, if it holds a digit and four or more
    letters and digits."""
    gap = _LABEL_GAP.match(text, at)
    start = gap.end() if gap else at
    # A sign the OCR read in place of the value's first letter ("/P/2026/12345").
    while start < len(text) and start - at < 40 and text[start] in "/|'!—":
        start += 1
    value = _HOSPITAL_VALUE.match(text, start)
    if value is None:
        return None
    alnum = sum(c.isalnum() for c in value.group())
    if alnum < 4 or not any(c.isdigit() for c in value.group()):
        return None
    return value.start(), value.end()


def medical_identifiers(text: str) -> Iterator[Span]:
    """UHID, IP (in-patient) and MLC (medico-legal case) numbers: after their label, or in
    the shapes that carry the label themselves (ADR-181). Before the shape rules, so a UHID
    that looks like a phone number or a long number is still a UHID."""
    for data_class, label in _HOSPITAL_LABELS:
        for match in label.finditer(text):
            value = _labelled_value(text, match.end())
            if value is not None:
                yield Span(value[0], value[1], data_class)
    for data_class, shape in _SELF_LABELLED:
        yield from _spans(shape, text, data_class)


_REGISTRATION_LABEL = re.compile(
    r"(?<![A-Za-z0-9])(?:regn?d?\.?[ \t]?" + _NO + r"|registration[ \t]+" + _NO + r")",
    re.IGNORECASE,
)
# A council-style value: council letters and a number ("ZQMC/12345", "KMC 54321", with a
# year "MMC/2012/1234"), or a number alone; the number may hold OCR look-alikes, so it
# needs three digits in all. Two-digit numbers are left: a plate's RTO code.
_REGISTRATION_VALUE = re.compile(
    r"(?:[A-Za-z0-9]{2,6}[ \t]?[/\-]?[ \t]?)?[A-Za-z0-9]{3,7}(?:[ \t]?/[ \t]?[A-Za-z0-9]{2,6}){0,2}"
    r"(?![A-Za-z0-9])"
)
_MIN_REGISTRATION_DIGITS = 3
# A doctor near the label: on its line or the two lines before it.
_DOCTOR_CONTEXT = re.compile(
    r"(?<![A-Za-z])(?:dr\b\.?|mbbs|dnb|frcs|doctor|surgeon|physician|consultant"
    r"|medical[ \t]+council|nmc|mci|smc)(?![A-Za-z])",
    re.IGNORECASE,
)
_CONTEXT_CHARS = 240
# With no doctor nearby, only the council shape itself: letters, a slash and four to seven
# digits ("ZQMC/12345"). OCR can drop the doctor's line from a scan entirely; a plate never
# has this shape, and on the gate set, the demo and plan B's other texts it changes no span.
_COUNCIL_SHAPE = re.compile(r"[A-Za-z]{2,6}[ \t]?/[ \t]?\d{4,7}(?![A-Za-z0-9])")


def _doctor_nearby(text: str, at: int) -> bool:
    """A doctor on the label's line or on the two lines before it, blank lines skipped (an
    OCR page often puts empty lines, or the date, between a signature and the number)."""
    window = text[max(0, at - _CONTEXT_CHARS) : at]
    *before, current = window.split("\n")
    previous = [line for line in before if line.strip()][-2:]
    return bool(_DOCTOR_CONTEXT.search("\n".join([*previous, current])))


def doctor_registrations(text: str) -> Iterator[Span]:
    """A doctor's registration number with the medical council (ADR-181): a registration
    label, a council-style value and a doctor on the same line or the two before, or with
    no doctor the council shape alone. After the plate rules, so a vehicle registration
    (even OCR-damaged) is taken as a plate first."""
    for match in _REGISTRATION_LABEL.finditer(text):
        gap = _LABEL_GAP.match(text, match.end())
        start = gap.end() if gap else match.end()
        if not _doctor_nearby(text, match.start()):
            shaped = _COUNCIL_SHAPE.match(text, start)
            if shaped is not None:
                yield Span(shaped.start(), shaped.end(), "medical.registration")
            continue
        value = _REGISTRATION_VALUE.match(text, start)
        if value is not None and sum(c.isdigit() for c in value.group()) >= (
            _MIN_REGISTRATION_DIGITS
        ):
            yield Span(value.start(), value.end(), "medical.registration")


# Order matters: an earlier rule wins the characters it takes.
RULES: tuple[Rule, ...] = (
    emails,  # before handles: a dot after the @ makes it an e-mail, not a UPI id
    upi_handles,  # any other x@y
    cued_values,  # a word naming the class beats a shape ("account <ten digits>")
    medical_identifiers,  # a hospital label beats a shape too (ADR-181)
    shaped_values,  # licence before plate and phone: a licence starts like a plate
    split_values,  # the same shapes written in pieces
    misread_values,  # the same shapes misread by OCR (ADR-138)
    cued_near_values,  # a damaged value right after its class word (ADR-156)
    doctor_registrations,  # after every plate rule: "Reg. No." also names a plate
    addresses,  # before names: "17 Gandhi Road" is an address, not a name
    diagnoses,  # before names: "Canary-grade" style capitals inside a diagnosis
    names,
    long_numbers,  # last: whatever digits are left
)


class SpanSet:
    """Non-overlapping ranges already claimed, kept sorted so a lookup is a bisection."""

    def __init__(self, ranges: Iterable[tuple[int, int]] = ()) -> None:
        self._ranges: list[tuple[int, int]] = []
        for start, end in ranges:
            self.claim(start, end)

    def claim(self, start: int, end: int) -> None:
        """Claim whatever of start..end is still free (ranges may overlap claimed ones)."""
        for part in self.free_parts(Span(start, end, "")):
            self.add(part)

    def overlaps(self, start: int, end: int) -> bool:
        """Whether any claimed range shares a character with start..end."""
        return start < end and self.free_parts(Span(start, end, "")) != [Span(start, end, "")]

    def free_parts(self, span: Span) -> list[Span]:
        """The pieces of span that no claimed range covers."""
        i = max(bisect.bisect_right(self._ranges, (span.start, span.start)) - 1, 0)
        parts, cursor = [], span.start
        while i < len(self._ranges) and self._ranges[i][0] < span.end:
            start, end = self._ranges[i]
            if end > cursor:
                if start > cursor:
                    parts.append(Span(cursor, start, span.data_class))
                cursor = max(cursor, end)
            i += 1
        if cursor < span.end:
            parts.append(Span(cursor, span.end, span.data_class))
        return parts

    def add(self, span: Span) -> None:
        bisect.insort(self._ranges, (span.start, span.end))


def _trim(text: str, span: Span) -> Span | None:
    start, end = span.start, span.end
    while start < end and text[start] in _EDGE_JUNK:
        start += 1
    while end > start and text[end - 1] in _EDGE_JUNK:
        end -= 1
    if not any(c.isalnum() for c in text[start:end]):
        return None
    return Span(start, end, span.data_class)


def find_spans(text: str, protected: Iterable[tuple[int, int]] = ()) -> list[Span]:
    """Every sensitive span in text, not overlapping each other or the protected ranges
    (declared values already found), sorted by position."""
    taken = SpanSet(protected)
    found: list[Span] = []
    for rule in RULES:
        if rule is names:
            # Business names are claimed, unreported, just before the name rule (ADR-094).
            # One that shares a character with a value already taken, or sits right after
            # one ("<declared name> Teja Motors"), is left to the name rule: part of it may
            # be the rest of a name.
            for start, end in organisations(text):
                gap = start
                while gap > 0 and text[gap - 1] in " \t":
                    gap -= 1
                if not taken.overlaps(max(0, gap - 1), end):
                    taken.claim(start, end)
        for candidate in rule(text):
            for part in taken.free_parts(candidate):
                trimmed = _trim(text, part)
                if trimmed is not None:
                    taken.add(trimmed)
                    found.append(trimmed)
    return sorted(found)
