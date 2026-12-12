"""Which claim a document belongs to, decided deterministically (ADR-027, PLAN.md 2.2).

Order: the claim id the sender gave; else the content. A claim is a candidate when its
policy number token and its registration token both appear in the document's tokenised
text (identifiers are compared as tokens, never as clear values), and it is the match
when its incident date also appears in the text. Exactly one match: attached. Anything
else (no candidate, two candidates, no date): needs_review, linked to nothing.
"""

from __future__ import annotations

import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Claim

_POLICY_TOKEN = re.compile(r"\btok_pol_[a-z0-9]+")
_PLATE_TOKEN = re.compile(r"\btok_plate_[a-z0-9]+")

_MONTHS = {
    name: number
    for number, names in enumerate(
        [
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ],
        start=1,
    )
    for name in names
}
# Day first, as dates are written in India: "1 December 2026", "1st of December 2026",
# "01/12/2026" (also with - or . between the numbers).
_WORD_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([A-Za-z]{3,9})\.?,?\s+(\d{4})\b")
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b")


def dates_in(text: str) -> set[date]:
    found: set[date] = set()
    for day, month_name, year in _WORD_DATE.findall(text):
        month = _MONTHS.get(month_name.casefold())
        if month is not None:
            _add(found, int(year), month, int(day))
    for day, month, year in _NUMERIC_DATE.findall(text):
        _add(found, int(year), int(month), int(day))
    return found


def _add(found: set[date], year: int, month: int, day: int) -> None:
    try:
        found.add(date(year, month, day))
    except ValueError:
        pass  # not a calendar date (13/13/2026): ignored, never guessed


def match_claim(session: Session, tokenised_text: str, clear_text: str) -> str | None:
    """The one claim the content points to, or None. clear_text is used only for dates,
    in memory; identifiers are matched on the tokenised text."""
    policies = set(_POLICY_TOKEN.findall(tokenised_text))
    plates = set(_PLATE_TOKEN.findall(tokenised_text))
    if not policies or not plates:
        return None
    candidates = session.scalars(
        select(Claim).where(Claim.policy_number.in_(policies), Claim.vehicle_reg.in_(plates))
    ).all()
    if not candidates:
        return None
    mentioned = dates_in(clear_text) | dates_in(tokenised_text)
    matches = [claim.claim_id for claim in candidates if claim.incident_date in mentioned]
    return matches[0] if len(matches) == 1 else None
