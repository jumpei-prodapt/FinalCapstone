"""Does a scanned or PDF document read as hospital paperwork? (ADR-181, fail closed)

An undeclared medical document would otherwise be an ordinary document, read by every
staff role, extracted, chunked and embedded (W318). The upload runs this on the clear text
of all the document's pages together, in memory, before anything is tokenised or stored;
a positive stores the document as a medical report, so ADR-072 applies to it unchanged.

Deterministic, no model. One strong signal is enough: a heading or label only hospital
paperwork carries. Otherwise three different weak signals are needed: a police report that
says the injured person was taken to hospital and admitted holds two and stays a police
report. Labels are also matched through the OCR's look-alikes (0 for o, 1, l or | for i).

The answer is a reason code, never the text or the word that matched.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

STRONG_SIGNAL = "strong_signal"
WEAK_SIGNALS = "weak_signals"
DETECTED_ON_REFRESH = "detected_on_refresh"
WEAK_NEEDED = 3

_I = "[il1|]"
_O = "[o0]"
_NO = rf"(?:n{_O}\b|number\b|#)"

# One is enough: hospital headings and labels.
_STRONG = re.compile(
    "|".join(
        (
            rf"d{_I}scharge[ \-]?summary",
            rf"medic{_O}[ \-]?legal",
            rf"(?<![a-z0-9])u\.? ?h\.? ?{_I}\.? ?d(?![a-z])",
            r"(?<![a-z0-9])mrn(?![a-z])",
            rf"(?<![a-z0-9]){_I}\.? ?p\.? ?d?\.? ?{_NO}",
            rf"{_I}n[ \-]?patient",
            rf"disab{_I}l{_I}ty certificate",
            rf"certificate {_O}f (?:permanent )?disab{_I}l{_I}ty",
            rf"medical b{_O}ard",
            r"medical (?:and )?fitness certificate",
        )
    )
)

# Three different groups are needed.
_WEAK: tuple[re.Pattern[str], ...] = (
    re.compile(rf"h{_O}sp{_I}tal|nursing h{_O}me"),
    re.compile(rf"(?<![a-z])pat{_I}ent(?![a-z])"),
    re.compile(rf"d{_I}agn{_O}s[ei]s|(?<![a-z])icd[ \-]?10"),
    re.compile(
        rf"(?<![a-z])(?:adm{_I}tted|d{_I}scharged)(?![a-z])"
        rf"|date {_O}f (?:adm{_I}ss{_I}{_O}n|d{_I}scharge)"
    ),
    re.compile(rf"(?<![a-z])(?:ward|{_O}pd|{_I}cu|casualty)(?![a-z])"),
    re.compile(rf"(?<![a-z])(?:dr\.?|mbbs|surge{_O}n|phys{_I}c{_I}an|c{_O}nsultant)(?![a-z])"),
    re.compile(rf"pharmac|prescr{_I}pt{_I}{_O}n|(?<![a-z])rx(?![a-z])"),
    re.compile(rf"(?<![a-z0-9])m\.? ?{_I}\.? ?c\.? ?{_NO}"),
)


def _view(pages: Iterable[str | None]) -> str:
    """All readable pages together, lower case, runs of white space as one space."""
    return " ".join(" ".join(page.casefold().split()) for page in pages if page)


def looks_medical(pages: Iterable[str | None]) -> str | None:
    """The reason code when the document reads as hospital paperwork, else None."""
    text = _view(pages)
    if not text:
        return None
    if _STRONG.search(text):
        return STRONG_SIGNAL
    if sum(1 for pattern in _WEAK if pattern.search(text)) >= WEAK_NEEDED:
        return WEAK_SIGNALS
    return None
