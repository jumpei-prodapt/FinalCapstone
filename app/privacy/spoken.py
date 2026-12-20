"""Numbers and codes said as words, as speech-to-text writes them (ADR-182, W322).

Speech-to-text that leaves numbers as words writes a phone as "nine eight four five double
one ..." and a plate as "w b two zero h c ...". The rules that find values (the declared
values, the recognisers, the self-check shapes) look for digits, so this module gives them a
view of the text in which each such run is written in digits and capitals, and maps what
they find back to the words that were said.

    spoken_view(text) -> SpokenView: the view, where each of its characters came from, and
        where the rewritten runs are
    find_spoken(text, known, taken) -> SpokenFound list: ranges of the original text found in
        the view, with the declared token, or the value in its written form
    spoken_findings(text) -> names of the guard's findings: what still looks like an
        identifier said aloud (fail closed; never the text)

A run is a sequence of spoken tokens with only spaces, hyphens, commas or full stops between
them: digit words (English, and Hindi "ek", "do", ...), teens and tens ("thirty nine" is 39),
"double" or "triple" before a digit, single letters and radio-alphabet words, and written
digits. Inside a run, and only between two other tokens, the common sound-alikes count as
digits ("oh", "to", "for", "won", "ate") and fillers, timestamps and speaker labels are
skipped. A run is rewritten only when it gives six or more characters and holds a digit
said as a word (or seven or more single digits written one by one): ordinary text ("one or
two days", "a two wheeler") is never rewritten, and a rewritten run is replaced only where
an existing rule finds a value in it. Amounts ("one lakh forty thousand") break a run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.privacy.recognisers import Span, SpanSet, find_spans
from app.privacy.text import find_known, find_near_known
from app.privacy.tokens import class_of_token

_DIGIT = {
    word: str(value)
    for value, words in enumerate(
        (
            "zero shunya sunya",
            "one ek",
            "two do",
            "three teen",
            "four char chaar",
            "five paanch panch",
            "six chhe chhah chah",
            "seven saat",
            "eight aath",
            "nine nau",
        )
    )
    for word in words.split()
}
_TEEN = {
    word: str(10 + i)
    for i, word in enumerate(
        "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
    )
}
_TENS = {
    word: str(2 + i)
    for i, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())
}
# The usual sound-alikes of digits. Taken only between two other run tokens.
_SOUND_ALIKE = {"oh": "0", "to": "2", "too": "2", "for": "4", "won": "1", "ate": "8"}
_REPEAT = {"double": 2, "triple": 3}
_RADIO = {
    word: word[0].upper()
    for word in (
        "alpha alfa bravo charlie delta echo foxtrot golf hotel india juliet juliett kilo lima "
        "mike november oscar papa quebec romeo sierra tango uniform victor whiskey whisky "
        "xray yankee zulu"
    ).split()
}
# Skipped inside a run (never at its edges): what a speaker or the transcript puts between
# the parts of one value.
_FILLERS = frozenset("uh uhh um umm uhm er erm hmm haan accha achha okay ok so actually ji".split())
_SKIPPED = re.compile(
    r"\[\d{1,2}:\d{2}(?::\d{2})?\]"  # a timestamp
    r"|(?i:spk|speaker)[ _]?\d{1,2}:"  # a speaker label
    r"|(?i:agent|caller|customer):"
)
_ITEM = re.compile(_SKIPPED.pattern + r"|[A-Za-z]+|\d+")
_GAP = re.compile(r"[\s,.\-]{1,4}")

MIN_CHARS = 6  # characters a run gives before it is rewritten
MIN_ALIKE_CHARS = 8  # characters a run with no digit word but a sound-alike gives
MIN_SINGLE_WRITTEN = 7  # single digits written one by one ("9 8 1 2 ...") that make a run
HOLD_DIGITS_SAID = 7  # digits said one by one in a run that hold it
HOLD_DIGITS = 8  # digits in a run, however said, that hold it
HOLD_SEGMENTS = 3  # letter and digit groups in a run ("WB 20 HC 5996" has 4) that hold it
MIN_CODE_CHARS = 8  # characters of letters and digits that two halves of a code give
MIN_CODE_SIDE = 3  # and that each half gives


@dataclass(frozen=True)
class _Piece:
    start: int
    end: int
    out: str  # digits or upper-case letters
    # said: digit words, one by one; pair: a teen or a tens; written: digits; letter; alike: a
    # sound-alike; skip: a filler, timestamp or speaker label; other: any other word; lost:
    # an other word kept inside a run, standing for what was misheard
    kind: str


_DIGITS = frozenset({"said", "alike", "written", "pair"})


def _pieces(text: str) -> list[_Piece | None]:
    """Each word as a piece; None where anything but a short gap stands between two words."""
    items = list(_ITEM.finditer(text))
    pieces: list[_Piece | None] = []
    i = 0
    while i < len(items):
        match = items[i]
        word = match.group().lower()
        after = items[i + 1] if i + 1 < len(items) else None
        follow = after.group().lower() if after else ""
        joined = after is not None and _GAP.fullmatch(text[match.end() : after.start()])
        two = after.end() if after is not None else match.end()
        if _SKIPPED.fullmatch(match.group()) or word in _FILLERS:
            piece = _Piece(match.start(), match.end(), "", "skip")
        elif word.isdigit():
            piece = _Piece(match.start(), match.end(), word, "written")
        elif word in _REPEAT and joined:
            digit = _DIGIT.get(follow) or _SOUND_ALIKE.get(follow)
            # "double" before a word that is no digit: one misheard digit, said twice.
            piece = _Piece(
                match.start(),
                two,
                digit * _REPEAT[word] if digit else "",
                "said" if digit else "other",
            )
            i += 1
        elif word in _DIGIT:
            piece = _Piece(match.start(), match.end(), _DIGIT[word], "said")
        elif word in _TEEN:
            piece = _Piece(match.start(), match.end(), _TEEN[word], "pair")
        elif word in _TENS and joined and follow in _DIGIT and _DIGIT[follow] != "0":
            piece = _Piece(match.start(), two, _TENS[word] + _DIGIT[follow], "pair")
            i += 1
        elif word in _TENS:
            piece = _Piece(match.start(), match.end(), _TENS[word] + "0", "pair")
        elif word == "x" and follow == "ray" and joined:
            piece = _Piece(match.start(), two, "X", "letter")
            i += 1
        elif len(word) == 1:
            piece = _Piece(match.start(), match.end(), word.upper(), "letter")
        elif word in _RADIO:
            piece = _Piece(match.start(), match.end(), _RADIO[word], "letter")
        elif word in _SOUND_ALIKE:
            piece = _Piece(match.start(), match.end(), _SOUND_ALIKE[word], "alike")
        else:
            piece = _Piece(match.start(), match.end(), "", "other")
        pieces.append(piece)
        if i + 1 < len(items) and not _GAP.fullmatch(text[piece.end : items[i + 1].start()]):
            pieces.append(None)  # anything else between two words ends a run
        i += 1
    return pieces


def _trimmed(run: list[_Piece]) -> list[_Piece]:
    """Without skipped pieces or sound-alikes at either edge, nor skipped pieces inside."""
    while run and run[0].kind in {"skip", "alike"}:
        run = run[1:]
    while run and run[-1].kind in {"skip", "alike"}:
        run = run[:-1]
    return [p for p in run if p.kind != "skip"]


def _runs(text: str) -> list[list[_Piece]]:
    """Maximal runs. One other word between two runs of digits is taken as a misheard part
    of one number (kept as `lost`, giving no character) when the two together say seven or
    more digits one by one ("six zero six nein one oh nine ..."); any other word ends a run."""
    groups: list[tuple[list[_Piece], _Piece | None]] = []  # a run and the word after it
    current: list[_Piece] = []
    for piece in [*_pieces(text), None]:
        if piece is not None and piece.kind != "other":
            current.append(piece)
            continue
        groups.append((_trimmed(current), piece))
        current = []
    runs: list[list[_Piece]] = []
    merged: list[_Piece] = []
    lost = False
    for index, (run, after) in enumerate(groups):
        merged, lost = (merged + run, lost) if merged else (run, False)
        follow = groups[index + 1][0] if index + 1 < len(groups) else []
        if (
            after is not None
            and after.kind == "other"
            and not lost
            and merged
            and follow
            and _one_number(merged, follow)
        ):
            merged = [*merged, _Piece(after.start, after.end, "", "lost")]
            lost = True
            continue
        if merged:
            runs.append(merged)
        merged, lost = [], False
    return runs


def _one_number(left: list[_Piece], right: list[_Piece]) -> bool:
    """Whether two runs with one other word between them read as one identifier: seven or
    more digits said one by one, each side ending in a digit; or a code of two or more
    letters and four or more digits in eight or more characters."""
    if left[-1].kind in _DIGITS and right[0].kind in _DIGITS:
        if _said_digits(left) + _said_digits(right) >= HOLD_DIGITS_SAID:
            return True
    if min(sum(len(p.out) for p in side) for side in (left, right)) < MIN_CODE_SIDE:
        return False
    out = "".join(p.out for p in [*left, *right])
    letters = sum(c.isalpha() for c in out)
    return len(out) >= MIN_CODE_CHARS and letters >= 2 and len(out) - letters >= 4


def _said_digits(run: list[_Piece]) -> int:
    """Digits said one by one: a digit word, a repeat, a sound-alike, a single written digit."""
    return sum(
        len(p.out)
        for p in run
        if p.kind in {"said", "alike"} or (p.kind == "written" and len(p.out) == 1)
    )


def _rewritten(run: list[_Piece]) -> bool:
    """Whether a run is long enough to be an identifier and was said, not written: it holds
    a digit word; or, with no digits written, letters and a sound-alike ("u b i n oh x p
    ..." is an IFSC); or seven or more single digits written one by one ("9 8 1 2 ...").
    Written numbers joined by words ("from 2026-04-15 to 2027-04-14") are never a run."""
    chars = sum(len(p.out) for p in run)
    if chars < MIN_CHARS:
        return False
    if any(p.kind in {"said", "pair"} for p in run):
        return True
    written = [p for p in run if p.kind == "written"]
    letters = sum(len(p.out) for p in run if p.kind == "letter")
    if not written:
        return chars >= MIN_ALIKE_CHARS and letters >= 4 and any(p.kind == "alike" for p in run)
    return (
        letters == 0
        and len(written) >= MIN_SINGLE_WRITTEN
        and all(p.kind == "written" and len(p.out) == 1 for p in run)
    )


@dataclass(frozen=True)
class SpokenView:
    text: str  # the original text with each rewritten run in digits and capitals
    source: list[tuple[int, int]]  # for each character of text, the original range it stands for
    runs: list[tuple[int, int]]  # the rewritten runs, as ranges of text
    said_digits: list[int]  # for each run, the digits said one by one


# The system's own claim reference said aloud ("c l eight zero ..."), a letter maybe said
# twice: no personal data, so never rewritten (the PIN rule would read its digits).
_CLAIM_REF = re.compile(r"C{1,2}L{1,2}\d{4,6}")


def _written(run: list[_Piece]) -> str:
    return "".join(p.out for p in run)


def spoken_view(text: str) -> SpokenView:
    """The text with every run long enough to be an identifier written in digits and upper
    case letters (a space where letters meet digits), everything else as it was."""
    out: list[str] = []
    source: list[tuple[int, int]] = []
    runs: list[tuple[int, int]] = []
    said: list[int] = []
    cursor = 0
    for run in _runs(text):
        if not _rewritten(run) or _CLAIM_REF.fullmatch(_written(run)):
            continue
        for index in range(cursor, run[0].start):
            out.append(text[index])
            source.append((index, index + 1))
        start = len(out)
        previous = ""
        for piece in run:
            if not piece.out:
                continue  # a lost word gives no character
            if previous and previous.isdigit() != piece.out[0].isdigit():
                out.append(" ")
                source.append((piece.start, piece.start))
            for char in piece.out:
                out.append(char)
                source.append((piece.start, piece.end))
            previous = piece.out[-1]
        runs.append((start, len(out)))
        said.append(_said_digits(run))
        cursor = run[-1].end
    for index in range(cursor, len(text)):
        out.append(text[index])
        source.append((index, index + 1))
    return SpokenView("".join(out), source, runs, said)


@dataclass(frozen=True)
class SpokenFound:
    start: int  # in the original text
    end: int
    data_class: str
    token: str | None  # the declared value's token, or None for a value found in the view
    value: str  # the value as the view writes it (digits and capitals)


def _blank(text: str, ranges: list[tuple[int, int]]) -> str:
    chars = list(text)
    for start, end in ranges:
        chars[start:end] = " " * (end - start)
    return "".join(chars)


_TRAILING_DIGITS = re.compile(r"(\d{6,})\D*$")


def _said_forms(known: dict[str, str]) -> dict[str, str]:
    """The declared values as a caller says them: a phone without its country code, and a
    policy number's last group of six or more digits said alone ("POL-MTR-12345678" said as
    "one two three ..."). Each keeps the declared token: it is the same value."""
    said = dict(known)
    for value, token in known.items():
        data_class = class_of_token(token)
        digits = re.sub(r"\D", "", value)
        if data_class == "personal.phone" and len(digits) > 10:
            said.setdefault(digits[-10:], token)
        if data_class == "policy.number":
            trailing = _TRAILING_DIGITS.search(value)
            if trailing and trailing.group(1) != value.strip():
                said.setdefault(trailing.group(1), token)
    return said


def find_spoken(
    text: str, known: dict[str, str], taken: list[tuple[int, int]]
) -> list[SpokenFound]:
    """Values said as words: the declared values (`known`, clear value -> token), their near
    spellings and what the recognisers find, all looked for in the view and kept only where
    they touch a rewritten run, mapped back to the original words. Ranges overlapping
    `taken` (already found in the original text) are left out. Sorted by position."""
    view = spoken_view(text)
    if not view.runs:
        return []
    known = _said_forms(known)
    declared = find_known(view.text, known)
    declared_ranges = [(k.start, k.end) for k in declared]
    near = find_near_known(view.text, known, declared_ranges)
    ranges = sorted(declared_ranges + [(n.start, n.end) for n in near])
    recognised = find_spans(_blank(view.text, ranges), ranges)
    candidates: list[tuple[int, int, str, str | None]] = [
        (k.start, k.end, class_of_token(k.token), k.token) for k in declared
    ]
    candidates += [(s.start, s.end, s.data_class, None) for s in [*near, *recognised]]
    claimed = SpanSet(taken)
    found: list[SpokenFound] = []
    for start, end, data_class, token in sorted(candidates, key=lambda c: (c[0] - c[1], c[0])):
        if not any(start < run_end and run_start < end for run_start, run_end in view.runs):
            continue
        original_start = min(view.source[i][0] for i in range(start, end))
        original_end = max(view.source[i][1] for i in range(start, end))
        if claimed.overlaps(original_start, original_end):
            continue
        claimed.add(Span(original_start, original_end, data_class))
        value = view.text[start:end]
        found.append(SpokenFound(original_start, original_end, data_class, token, value))
    return sorted(found, key=lambda f: f.start)


_SEGMENT = re.compile(r"[A-Z]+|\d+")


def spoken_findings(text: str) -> list[str]:
    """What still looks like an identifier said aloud in text (tokens already blanked), by
    name, sorted; empty when there is none. `spoken_digits`: a run with seven or more digits
    said one by one, or eight or more digits in all; `spoken_code`: a run of three or more
    letter and digit groups (the shape of a plate); `spoken_value`: a recogniser finds a
    value in a run. Never the text."""
    view = spoken_view(text)
    if not view.runs:
        return []
    found: set[str] = set()
    for (start, end), said in zip(view.runs, view.said_digits, strict=True):
        run = view.text[start:end]
        if said >= HOLD_DIGITS_SAID or sum(c.isdigit() for c in run) >= HOLD_DIGITS:
            found.add("spoken_digits")
        segments = len(_SEGMENT.findall(run))
        letters = sum(c.isalpha() for c in run)
        digits = sum(c.isdigit() for c in run)
        plate = segments >= 2 and letters >= 2 and digits >= 4
        if segments >= HOLD_SEGMENTS or plate:
            found.add("spoken_code")
    for span in find_spans(view.text):
        if any(span.start < end and start < span.end for start, end in view.runs):
            found.add("spoken_value")
    return sorted(found)
