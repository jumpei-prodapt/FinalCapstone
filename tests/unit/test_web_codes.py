"""Codes the web UI offers in a form are the API's own, so a new or renamed code cannot
drift unnoticed (ADR-151, third revision)."""

from __future__ import annotations

from app.domain import SignalDismissalReason
from web import claim_screens


def test_the_clearance_reasons_are_the_apis_signal_dismissal_reasons() -> None:
    assert set(claim_screens.CLEARANCES) == {r.value for r in SignalDismissalReason}
    assert len(claim_screens.CLEARANCES) == len(set(claim_screens.CLEARANCES))
