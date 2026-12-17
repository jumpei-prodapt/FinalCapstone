"""The web UI's money display (web/display.py, ADR-169 replaces the removed workbench's
money helpers): Decimal only, Indian grouping and lakh, and a bad value is a dash, never an
exception. Amounts typed into a form go to the API as text; the API validates them
(tests/integration/test_web_screens.py, test_web_hardening.py)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from web.display import rupees


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("240000.00", "₹2,40,000.00 (₹2.40 lakh)"),
        ("420000", "₹4,20,000.00 (₹4.20 lakh)"),
        ("179000.00", "₹1,79,000.00 (₹1.79 lakh)"),
        ("999.5", "₹999.50 (₹0.01 lakh)"),
        (Decimal("12345678.9"), "₹1,23,45,678.90 (₹123.46 lakh)"),
        ("-5000.00", "-₹5,000.00 (-₹0.05 lakh)"),
    ],
)
def test_rupees_uses_indian_grouping_and_lakh(value: object, expected: str) -> None:
    assert rupees(value) == expected


@pytest.mark.parametrize("value", [None, "", "abc", "NaN", "sNaN", "Infinity", "-Infinity"])
def test_a_bad_value_is_a_dash_without_raising(value: object) -> None:
    assert rupees(value) == "—"
