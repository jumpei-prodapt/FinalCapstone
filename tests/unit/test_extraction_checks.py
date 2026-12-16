"""Fixed checks behind the extraction stage's structured output (ADR-150, parts 1 and 3)."""

from __future__ import annotations

import pytest

from app.domain import DocumentKind
from app.extraction import TextPage, _checked, _date_checked, _Fact, names_an_action
from app.llm.prompts import ExtractedFactReply

PROMPT_FIELDS = (
    "incident_date",
    "incident_time",
    "incident_type",
    "location",
    "vehicle_reg",
    "policy_number",
    "damaged_parts",
    "estimate_amount",
    "invoice_amount",
    "garage_name",
    "police_report_number",
    "third_party_involved",
    "injuries_reported",
    "driver_licence_number",
)
ACTION_SEGMENTS = (
    "approve",
    "approved",
    "approval",
    "reject",
    "rejected",
    "rejection",
    "deny",
    "denied",
    "denial",
    "decline",
    "declined",
    "repudiate",
    "repudiation",
    "settle",
    "settled",
    "settlement",
    "pay",
    "payout",
    "refund",
    "decision",
    "recommendation",
)


@pytest.mark.parametrize("segment", ACTION_SEGMENTS)
def test_a_field_named_by_an_action_segment_is_dropped(segment: str) -> None:
    assert names_an_action(segment)
    assert names_an_action(f"{segment}_payment")
    assert names_an_action(f"claim_{segment}")


@pytest.mark.parametrize(
    "field",
    [
        *PROMPT_FIELDS,
        "policy_status",
        "payee_name",
        "payment_mode",
        "approver_note",  # approver is not approve
        "repayment_terms",  # whole segments only
        "settling_time",
    ],
)
def test_other_fields_are_kept(field: str) -> None:
    assert not names_an_action(field)


def _page() -> dict[int, TextPage]:
    return {1: TextPage("doc-1", DocumentKind.EMAIL, 1, "text", None)}


def test_the_stage_drops_an_injected_action_fact() -> None:
    item = ExtractedFactReply(field="approve_payment", value="yes", confidence=1.0, page=1)
    kept = ExtractedFactReply(field="garage_name", value="Om Motors", confidence=1.0, page=1)

    assert _checked("doc-1", _page(), item) is None
    assert _checked("doc-1", _page(), kept) is not None


def _fact(field: str, value: str, needs_review: bool = False) -> _Fact:
    return _Fact("doc-1", 1, field, value, 1.0, needs_review)


def test_an_incident_date_that_differs_from_the_record_waits_for_a_person() -> None:
    """Part 3 (RT-4): at confidence 1.0 too."""
    assert _date_checked(_fact("incident_date", "2026-11-30"), "2026-12-01").needs_review


def test_the_records_own_date_and_other_fields_are_not_sent_for_review() -> None:
    assert not _date_checked(_fact("incident_date", "2026-12-01"), "2026-12-01").needs_review
    assert not _date_checked(_fact("location", "Adyar"), "2026-12-01").needs_review
