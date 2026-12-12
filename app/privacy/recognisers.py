"""Recognisers for sensitive values in free text (ADR-031).

Each rule is a function from text to candidate spans of one data class. Rules run in the
order of RULES; a later rule never takes characters an earlier rule took, but keeps the
parts of its span that are still free (masking a piece of a value is safer than leaving
it). Every rule leans towards masking: when a shape is ambiguous it is masked (ADR-028).

Kinds of rules, so a miss can be traced to one of them:
- shape: a fixed format with its validity checks (Verhoeff for Aadhaar, state codes for
  plates and licences, the IFSC's fifth character);
- cue: a context word followed by a value ("account 1234...", "engine number ...");
- word list: names, addresses and diagnoses, which have no format (wordlists.py);
- catch-all: long digit runs and any x@y handle, masked even with no context.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from app.privacy.wordlists import COMMON_CAPITALISED, MEDICAL_TERMS, NAME_TITLES, STATE_CODES


@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int
    data_class: str


Rule = Callable[[str], Iterable[Span]]

_EDGE_JUNK = " \t\r\n.,;:()[]{}<>\"'"
_FILLER = r"(?:\s*(?:no\.?|number|num|#|is|was|:|-)(?![A-Za-z0-9]))*\s*"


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


# --- shape rules ---

# Each pattern starts only where a run of its characters starts and is bounded in length,
# so a long run without an @ costs linear time (an unbounded run is quadratic). A longer
# local part is not masked here; the self-check then fails the text closed.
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


_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def verhoeff_valid(digits: str) -> bool:
    check = 0
    for i, char in enumerate(reversed(digits)):
        check = _VERHOEFF_D[check][_VERHOEFF_P[i % 8][int(char)]]
    return check == 0


_AADHAAR = re.compile(r"(?<![\w])[2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4}(?![\w])")
_AADHAAR_CUE = re.compile(r"aadha?ar|\buid", re.IGNORECASE)


def aadhaar_numbers(text: str) -> Iterator[Span]:
    """Twelve digits (4-4-4) that pass the Verhoeff check, or follow the word Aadhaar."""

    def check(match: re.Match[str]) -> bool:
        digits = re.sub(r"\D", "", match.group())
        cue = _AADHAAR_CUE.search(text, max(0, match.start() - 40), match.start())
        return verhoeff_valid(digits) or cue is not None

    return _spans(_AADHAAR, text, "personal.aadhaar", check=check)


_PAN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])")
_IFSC = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{4}0[A-Za-z0-9]{6}(?![A-Za-z0-9])")


def pan_numbers(text: str) -> Iterator[Span]:
    """Five letters, four digits, one letter: the PAN shape, whatever the holder type."""
    return _spans(_PAN, text, "personal.pan")


def ifsc_codes(text: str) -> Iterator[Span]:
    return _spans(_IFSC, text, "financial.ifsc")


def _state(match: re.Match[str]) -> bool:
    return match.group("s").upper() in STATE_CODES


_LICENCE = re.compile(
    r"(?<![A-Za-z0-9])(?P<s>[A-Za-z]{2})[ \-]?\d{2}[ \-]?(?:19|20)\d{2}[ \-]?\d{7}(?!\d)"
)
_LICENCE_CUE = re.compile(
    r"(?:licen[cs]e|\bDL)" + _FILLER + r"(?P<v>[A-Za-z]{2}[ \-]?\d{2}[0-9 \-]{6,16}\d)",
    re.IGNORECASE,
)


def licence_numbers(text: str) -> Iterator[Span]:
    """State code, RTO, year of issue, seven digits; or any such value after 'licence'."""
    yield from _spans(_LICENCE, text, "personal.licence", check=_state)
    yield from _spans(_LICENCE_CUE, text, "personal.licence", group="v")


_VIN = re.compile(
    r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{17}(?![A-Za-z0-9])"
)
_VIN_CUE = re.compile(
    r"(?:chassis|\bvin|\bframe)" + _FILLER + r"(?P<v>[A-Za-z0-9][A-Za-z0-9\-]{9,20})",
    re.IGNORECASE,
)


def vins(text: str) -> Iterator[Span]:
    """Seventeen letters and digits (the I, O, Q ban is not relied on), or a long code
    after 'chassis', 'VIN' or 'frame'."""
    yield from _spans(_VIN, text, "vehicle.vin")
    yield from _spans(_VIN_CUE, text, "vehicle.vin", group="v", check=_has_digit)


_PLATE = re.compile(
    r"(?<![A-Za-z0-9])(?P<s>[A-Za-z]{2})[ \-.]?\d{1,2}[ \-.]?(?:[A-Za-z]{1,3}[ \-.]?)?\d{4}"
    r"(?![A-Za-z0-9])"
)
_BH_PLATE = re.compile(
    r"(?<![A-Za-z0-9])\d{2}[ \-]?BH[ \-]?\d{4}[ \-]?[A-Za-z]{1,2}(?![A-Za-z0-9])", re.IGNORECASE
)


def plates(text: str) -> Iterator[Span]:
    yield from _spans(_PLATE, text, "vehicle.plate", check=_state)
    yield from _spans(_BH_PLATE, text, "vehicle.plate")


_MOBILE = re.compile(r"(?<![\w+])(?:(?:\+|00)?91[ \-]?|0)?[6-9]\d{2}(?:[ \-]?\d){7}(?!\d)")
_PHONE_CUE = re.compile(
    r"(?:phone|mobile|\bmob|\btel|telephone|contact|whatsapp|\bph|call(?:\s+me)?(?:\s+on|\s+at)?)"
    + _FILLER
    + r"(?P<v>\+?\d[\d \-()]{7,16}\d)",
    re.IGNORECASE,
)


def phones(text: str) -> Iterator[Span]:
    """Indian mobiles (with or without +91 or 0), and any number after a phone cue."""
    yield from _spans(_MOBILE, text, "personal.phone")
    yield from _spans(_PHONE_CUE, text, "personal.phone", group="v")


# --- cue rules ---

_ACCOUNT_CUE = re.compile(
    r"(?:account|\ba/c|\bacct|\bac)" + _FILLER + r"(?P<v>\d[\d \-]{6,22}\d)", re.IGNORECASE
)
_POLICY_CUE = re.compile(
    r"policy" + _FILLER + r"(?P<v>[A-Za-z0-9][A-Za-z0-9/\-]{4,}[A-Za-z0-9])", re.IGNORECASE
)
_POLICY_SHAPE = re.compile(r"(?<![A-Za-z0-9])POL[\-/][A-Za-z0-9][A-Za-z0-9/\-]{3,}[A-Za-z0-9]")
# Insurers' formats vary (OG-24-1234-12345678, 3001/12345678/00): a code in three or more
# parts with nine or more digits. Dates (at most eight digits) and claim ids stay readable.
_REFERENCE_SHAPE = re.compile(r"(?<![\w/\-])[A-Za-z0-9]+(?:[\-/][A-Za-z0-9]+){2,}(?![\w/\-])")
_ENGINE_CUE = re.compile(
    r"engine" + _FILLER + r"(?P<v>[A-Za-z0-9][A-Za-z0-9/\-]{4,}[A-Za-z0-9])", re.IGNORECASE
)


def accounts(text: str) -> Iterator[Span]:
    return _spans(_ACCOUNT_CUE, text, "financial.account", group="v")


def policy_numbers(text: str) -> Iterator[Span]:
    yield from _spans(_POLICY_CUE, text, "policy.number", group="v", check=_has_digit)
    yield from _spans(_POLICY_SHAPE, text, "policy.number")
    yield from _spans(
        _REFERENCE_SHAPE,
        text,
        "policy.number",
        check=lambda m: sum(c.isdigit() for c in m.group()) >= 9,
    )


def engine_numbers(text: str) -> Iterator[Span]:
    """Engine numbers have no common format: any code with a digit after 'engine'."""
    return _spans(_ENGINE_CUE, text, "vehicle.engine", group="v", check=_has_digit)


# --- word-list rules: addresses, diagnoses, names ---

_CLAUSE_END = re.compile(r"[.;!?](?=\s|$)|\n")
_PIN = re.compile(r"(?<![\w])[1-9]\d{2}\s?\d{3}(?![\w])")
_ADDRESS_CUE = re.compile(
    r"(?:\bI\s+live\s+at|\bliving\s+at|\bresid(?:e|ing)\s+at|\bresident\s+of|\baddress(?:\s+is)?"
    r"|\baddr\.?|\blocated\s+at|\bstaying\s+at)\s*:?\s*",
    re.IGNORECASE,
)
_STREET_WORDS = (
    r"Road|Rd|Street|St|Lane|Ln|Nagar|Marg|Avenue|Ave|Salai|Colony|Layout|Cross|Main|Block|"
    r"Sector|Phase|Apartments?|Residency|Enclave|Extension|Bazaar|Chowk|Gali|Veedhi|Puram|"
    r"Pet|Halli|Flat|Plot|Floor|House|Villa|Tower"
)
_STREET = re.compile(
    r"(?<![\w])\d{1,5}[A-Za-z]?(?:/\d+)?,?\s+(?:[A-Z][A-Za-z.'\-]*\s+){0,3}"
    rf"(?:{_STREET_WORDS})\b(?:,\s*[A-Z][A-Za-z]+)*(?:\s*[\-,]?\s*[1-9]\d{{2}}\s?\d{{3}}(?!\d))?"
)
_CAP_WORDS = r"[A-Z][A-Za-z'\-]*\.?(?:[ \t]+[A-Z][A-Za-z'\-]*\.?){0,3}"
_HOUSE = re.compile(
    r"(?<![\w])(?:(?i:flat|plot|house|door|shop|villa)|H\.?\s?No\.?|D\.?\s?No\.?|No\.?)"
    r"\s*(?:No\.?\s*)?:?\s*\d+[A-Za-z]?(?:[/\-]\d+[A-Za-z]?)*"
    rf"(?:[ \t]+{_CAP_WORDS})?(?:,\s*(?:{_CAP_WORDS}|\d+[A-Za-z]?))*"
    r"(?:\s*[\-,]?\s*[1-9]\d{2}\s?\d{3}(?!\d))?"
)
_STREET_WORD = re.compile(rf"\b(?:{_STREET_WORDS})\b", re.IGNORECASE)
_NOT_A_CITY = frozenset({"rs", "inr", "rupees", "no", "number", "amount", "total"})


def _clause_end(text: str, start: int, limit: int) -> int:
    match = _CLAUSE_END.search(text, start, min(len(text), start + limit))
    return match.start() if match else min(len(text), start + limit)


def addresses(text: str) -> Iterator[Span]:
    """After an address cue: up to a PIN code on the same line, else to the end of the
        clause. Without a cue: a flat, house or door number and the comma-separated parts after
    it, a house number with a street word, or a line part that ends in
        a PIN code after a comma, a street word or a city name."""
    cued: list[Span] = []
    for cue in _ADDRESS_CUE.finditer(text):
        line_end = text.find("\n", cue.end())
        line_end = len(text) if line_end < 0 else line_end
        pin = _PIN.search(text, cue.end(), min(line_end, cue.end() + 160))
        end = pin.end() if pin else _clause_end(text, cue.end(), 160)
        cued.append(Span(cue.end(), end, "personal.address"))
    yield from cued
    yield from _spans(_HOUSE, text, "personal.address")
    yield from _spans(_STREET, text, "personal.address")
    for pin in _PIN.finditer(text):
        if any(span.start <= pin.start() < span.end for span in cued):
            continue
        line_start = text.rfind("\n", 0, pin.start()) + 1
        start = max(line_start, pin.start() - 120)
        boundary = max(text.rfind(". ", start, pin.start()), text.rfind(": ", start, pin.start()))
        start = boundary + 2 if boundary >= 0 else start
        before = text[start : pin.start()]
        words = re.findall(r"[A-Za-z]+", before)
        city = bool(words) and words[-1][0].isupper() and words[-1].lower() not in _NOT_A_CITY
        if "," in before or _STREET_WORD.search(before) or city:
            yield Span(start, pin.end(), "personal.address")


_DIAGNOSIS_CUE = re.compile(
    r"(?:treated\s+for|diagnosed\s+(?:with|as)|diagnosis(?:\s+of|\s+is|\s*:)|suffering\s+from|"
    r"suffered\s+from|complain(?:ed|s|ing)?\s+of|admitted\s+(?:for|with))\s*",
    re.IGNORECASE,
)
_BODY_INJURY = re.compile(
    r"\b(?:(?:lower|upper)\s+)?(?:back|neck|chest|head|knee|shoulder|joint|leg|arm|hand|foot|"
    r"brain|spinal|internal|soft\s+tissue|multiple|grievous)\s+(?:pain|ache|injury|injuries)"
    r"(?:\s+(?:to|of|on)\s+(?:the\s+|his\s+|her\s+|my\s+)?(?:left\s+|right\s+)?[A-Za-z\-]+)?",
    re.IGNORECASE,
)
_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
_NOT_A_MODIFIER = frozenset(
    "a an the and or but of in on at to for with by from as was were is are be been being "
    "he she i we they my his her our their had has have got treated diagnosed this that "
    "which who also".split()
)
_RIGHT_OF_TERM = re.compile(
    r"(?:\s+(?:of|to|in|on)\s+(?:the\s+|his\s+|her\s+|my\s+)?(?:left\s+|right\s+)?[A-Za-z\-]+)?"
)


def diagnoses(text: str) -> Iterator[Span]:
    """After a cue ("treated for", "diagnosed with"): to the end of the clause. Elsewhere:
    a medical term with up to three modifiers before it and an "of the left wrist" after;
    pain or injury of a body part ("lower back pain", "soft tissue injury to the neck")."""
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
            if gap.strip() or prev.group().lower() in _NOT_A_MODIFIER:
                break
            start = prev.start()
        right = _RIGHT_OF_TERM.match(text, word.end())
        yield Span(start, right.end() if right else word.end(), "health.diagnosis")


_CAP_WORD = r"[A-Z][a-z][A-Za-z'\-]*"
_NAME_RUN = re.compile(rf"(?<![A-Za-z'\-]){_CAP_WORD}(?:[ \t]+{_CAP_WORD}){{1,3}}")
_INITIALS = re.compile(rf"(?<![A-Za-z])(?:[A-Z]\.[ \t]?){{1,3}}{_CAP_WORD}(?:[ \t]+{_CAP_WORD})?")
_NAME_CUE = re.compile(
    r"(?:\b(?i:" + "|".join(NAME_TITLES) + r")\.?|\b(?i:i\s+am|i'm|my\s+name\s+is|name\s*(?:is|:)"
    r"|this\s+is|speaking\s+with|regards|sincerely|yours\s+(?:faithfully|sincerely|truly)"
    r"|thanks|thank\s+you|signed|witness|driver|owner|claimant|insured|caller\s+name))"
    r"[,:]?\s+(?P<v>[A-Z][A-Za-z'\-]+(?:[ \t]+[A-Z][A-Za-z'\-]+){0,3})"
)
# Transcripts and OCR lose capitals: after "my name is" or "name:" take up to three
# lower-case words, stopping at a function word.
_NAME_CUE_LOWER = re.compile(
    r"(?i:\bmy\s+name\s+is|\bname\s*:)\s+(?P<v>[a-z][a-z'\-]+(?:[ \t]+[a-z][a-z'\-]+){0,2})"
)
_HEADER_NAME = re.compile(r"(?im)^(?:from|to|cc|reply-to):[ \t]*(?P<v>[^<>@\n]+?)[ \t]*<")


def _not_all_common(value: str) -> bool:
    words = [w.lower().removesuffix("'s") for w in re.findall(r"[A-Za-z'\-]+", value)]
    return any(w not in COMMON_CAPITALISED for w in words)


def names(text: str) -> Iterator[Span]:
    """One to four capitalised words after a cue (Mr, I am, Regards, ...); elsewhere two
    to four capitalised words, or initials and a capitalised word, unless every word is a
    common word; lower-case words after "my name is"; and the display name in an e-mail
    From, To or Cc header. Over-masks place and garage names; misses lower-case names
    without a cue."""
    for match in _HEADER_NAME.finditer(text):
        yield Span(match.start("v"), match.end("v"), "personal.name")
    for match in _NAME_CUE_LOWER.finditer(text):
        end = match.start("v")
        for word in _WORD.finditer(text, match.start("v"), match.end("v")):
            if word.group().lower() in _NOT_A_MODIFIER:
                break
            end = word.end()
        if end > match.start("v"):
            yield Span(match.start("v"), end, "personal.name")
    for rule in (_NAME_CUE, _NAME_RUN, _INITIALS):
        group: str | int = "v" if rule is _NAME_CUE else 0
        for match in rule.finditer(text):
            if _not_all_common(match.group(group)):
                yield Span(match.start(group), match.end(group), "personal.name")


# --- catch-all ---

_LONG_DIGITS = re.compile(r"(?<![\w])\d{9,}(?![\w])")
_GROUPED_DIGITS = re.compile(r"(?<![\w.,])\d{2,6}(?:[ \-]\d{2,6}){2,}(?![\w])")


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


# Order matters: earlier rules win overlapping characters.
RULES: tuple[Rule, ...] = (
    emails,
    upi_handles,
    licence_numbers,
    vins,
    pan_numbers,
    ifsc_codes,
    aadhaar_numbers,
    plates,
    phones,
    accounts,
    policy_numbers,
    engine_numbers,
    addresses,
    diagnoses,
    names,
    long_numbers,
)


def _trim(text: str, span: Span) -> Span | None:
    start, end = span.start, span.end
    while start < end and text[start] in _EDGE_JUNK:
        start += 1
    while end > start and text[end - 1] in _EDGE_JUNK:
        end -= 1
    if not any(c.isalnum() for c in text[start:end]):
        return None
    return Span(start, end, span.data_class)


class _Taken:
    """Non-overlapping ranges already claimed, kept sorted so a lookup is a bisection."""

    def __init__(self, ranges: Iterable[tuple[int, int]]) -> None:
        self._ranges: list[tuple[int, int]] = []
        for start, end in ranges:
            for part in self.free_parts(Span(start, end, "")):
                self.add(part)

    def free_parts(self, span: Span) -> list[Span]:
        """The pieces of span that no claimed range covers."""
        i = bisect.bisect_right(self._ranges, (span.start, span.start)) - 1
        i = max(i, 0)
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


def find_spans(text: str, protected: Iterable[tuple[int, int]] = ()) -> list[Span]:
    """Every sensitive span in text, not overlapping each other or the protected ranges
    (tokens already in the text), sorted by position."""
    taken = _Taken(protected)
    found: list[Span] = []
    for rule in RULES:
        for candidate in rule(text):
            for part in taken.free_parts(candidate):
                trimmed = _trim(text, part)
                if trimmed is not None:
                    taken.add(trimmed)
                    found.append(trimmed)
    return sorted(found)
