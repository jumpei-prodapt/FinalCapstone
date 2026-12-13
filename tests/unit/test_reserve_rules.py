"""The reserve's pure rules (app/reserve.py, ADR-061, ADR-062) and how the recommendation
reads a stage's read point (ADR-066): no database, no model."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app import reserve
from app.domain import PartMaterial
from app.models import AuditEvent
from app.recommendation import _read_point

RULE = reserve.WORDING_RULES[("MOTOR-PKG", "2026.1")]
INCIDENT = date(2026, 12, 1)


def _inputs(
    lines: list[tuple[int, PartMaterial | None]],
    *,
    zero: bool = False,
    idv: int = 65_000_000,
    registered: date | None = date(2024, 6, 15),
) -> reserve.Inputs:
    return reserve.Inputs(
        estimate_id="est",
        lines=tuple(
            reserve.Line(n, amount, material) for n, (amount, material) in enumerate(lines, 1)
        ),
        schedule_id="sch",
        product_code="MOTOR-PKG",
        wording_version="2026.1",
        rule=RULE,
        idv_paise=idv,
        zero_depreciation=zero,
        vehicle_first_registered=registered,
        incident_date=INCIDENT,
        materials_version="v1",
    )


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2024, 8, 31), 6, date(2025, 2, 28)),  # clamped to the month's last day
        (date(2023, 8, 31), 6, date(2024, 2, 29)),  # leap year
        (date(2025, 12, 1), 12, date(2026, 12, 1)),
        (date(2026, 11, 30), 1, date(2026, 12, 30)),
    ],
)
def test_add_months_keeps_the_day_or_the_months_last(
    day: date, months: int, expected: date
) -> None:
    assert reserve.add_months(day, months) == expected


def test_a_vehicle_registered_after_the_incident_has_no_metal_depreciation() -> None:
    assert reserve.metal_rate(date(2027, 1, 1), INCIDENT) == Decimal("0.00")


def test_a_registration_on_the_31st_ages_by_calendar_months() -> None:
    """2026-05-31 + 6 months is 2026-11-30, before the incident: over 6 months, 5%."""
    assert reserve.metal_rate(date(2026, 5, 31), INCIDENT) == Decimal("0.05")


def test_zero_depreciation_ignores_the_material_and_resolves_every_line() -> None:
    result = reserve.compute(
        _inputs([(4_800_000, None), (2_000_000, PartMaterial.METAL)], zero=True)
    )
    assert result.status == reserve.FINAL and result.unresolved_lines == ()
    assert {line["clause_code"] for line in result.basis["lines"]} == {"ZD-1"}
    assert result.basis["steps"][1]["clause_code"] == "ZD-1"
    assert result.amount_paise == 6_800_000 - 100_000


def test_unresolved_lines_are_reserved_at_the_upper_bound_with_the_amount_at_stake() -> None:
    result = reserve.compute(
        _inputs([(100_001, None), (100_000, PartMaterial.METAL)], registered=None)
    )
    assert result.status == reserve.PROVISIONAL
    assert result.unresolved_lines == (1, 2)
    assert result.basis["depreciation_unresolved"] == "1000.01"  # 500.005 rounds half up
    assert result.amount_paise == 200_001 - 100_000


def test_the_deductible_takes_what_is_left_and_no_more() -> None:
    result = reserve.compute(_inputs([(50_000, PartMaterial.LABOUR)]))
    assert result.basis["steps"][-1] == {
        "step": "deductible",
        "clause_code": "OD-4",
        "amount": "500.00",
        "subtotal": "0.00",
    }
    assert result.amount_paise == 0


def test_the_basis_carries_line_numbers_and_never_an_item_name() -> None:
    result = reserve.compute(_inputs([(100_000, PartMaterial.GLASS)]))
    assert set(result.basis["lines"][0]) == {
        "line_no",
        "amount",
        "material",
        "depreciation_rate",
        "depreciation",
        "clause_code",
    }


def _event(seq: int, reason: str | None) -> AuditEvent:
    return AuditEvent(id=seq, reason=reason)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [("read:12", 12), ("signals:2", 40), (None, 40), ("read:x", 40), ("read:", 40)],
)
def test_the_read_point_is_the_mark_or_else_the_row_itself(
    reason: str | None, expected: int
) -> None:
    assert _read_point(_event(40, reason)) == expected
