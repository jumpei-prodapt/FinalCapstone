"""The workbench's amount helpers: Decimal only, bad input is a message, never an exception."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ui"))

from workbench.money import rupees, valid_amount  # noqa: E402


@pytest.mark.parametrize(
    ("text", "expected"),
    [("420000", "420000.00"), ("4,20,000.50", "420000.50"), (" 1.5 ", "1.50")],
)
def test_valid_amounts_become_the_apis_decimal_string(text: str, expected: str) -> None:
    assert valid_amount(text) == expected


@pytest.mark.parametrize(
    "text", ["", "abc", "0", "-5", "1.234", "NaN", "sNaN", "Infinity", "1e999999", "1e12"]
)
def test_bad_amounts_are_refused_without_raising(text: str) -> None:
    assert valid_amount(text) is None


def test_rupees_uses_indian_grouping_and_lakh() -> None:
    assert rupees("240000.00") == "₹2,40,000.00 (₹2.40 lakh)"
