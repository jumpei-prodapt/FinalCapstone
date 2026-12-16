"""The AI monitoring computations on known inputs (ADR-127): PSI, bins, percentiles, cost,
statuses, and the model-call summary built from spans."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.errors import BadRequest
from app.models import TraceSpan
from app.monitoring import features, psi
from app.monitoring.api import window
from app.monitoring.metrics import (
    THRESHOLDS,
    Threshold,
    cost_inr,
    drift,
    model_calls,
    percentile,
    status,
)


def test_psi_of_identical_distributions_is_zero() -> None:
    assert psi.psi([0.2, 0.3, 0.5], [0.2, 0.3, 0.5]) == 0.0
    assert psi.psi([20, 30, 50], [2, 3, 5]) == 0.0  # counts are normalised


def test_psi_matches_the_formula_on_known_inputs() -> None:
    # (0.9 - 0.5) ln(0.9 / 0.5) + (0.1 - 0.5) ln(0.1 / 0.5)
    expected = 0.4 * math.log(1.8) + (-0.4) * math.log(0.2)
    assert psi.psi([0.5, 0.5], [0.9, 0.1]) == pytest.approx(expected)
    assert psi.psi([0.5, 0.5], [0.9, 0.1]) == pytest.approx(0.87889, abs=1e-5)
    # Ten even bins against a window that moved a tenth of the mass one bin over.
    ref = [0.1] * 10
    moved = [0.05, 0.15] + [0.1] * 8
    small = 0.05 * math.log(1.5) + (-0.05) * math.log(0.5)
    assert psi.psi(ref, moved) == pytest.approx(small)
    assert psi.band(psi.psi(ref, moved)) == "green"


def test_psi_is_symmetric_and_an_empty_bin_is_floored() -> None:
    a, b = [0.6, 0.3, 0.1], [0.2, 0.3, 0.5]
    assert psi.psi(a, b) == pytest.approx(psi.psi(b, a))
    floored = psi.psi([1.0, 0.0], [0.5, 0.5])
    expected = (0.5 - 1.0) * math.log(0.5 / 1.0) + (0.5 - 1e-4) * math.log(0.5 / 1e-4)
    assert floored == pytest.approx(expected)
    assert math.isfinite(floored)


def test_psi_refuses_mismatched_or_empty_distributions() -> None:
    for expected, actual in (([0.5, 0.5], [1.0]), ([], []), ([0, 0], [1, 1])):
        with pytest.raises(ValueError, match="bins|mass"):
            psi.psi(expected, actual)


@pytest.mark.parametrize(
    ("value", "band"),
    [
        (None, "no_data"),
        (0.0, "green"),
        (0.0999, "green"),
        (0.10, "amber"),
        (0.2499, "amber"),
        (0.25, "red"),
        (3.0, "red"),
    ],
)
def test_psi_bands_are_0_10_and_0_25(value: float | None, band: str) -> None:
    assert psi.band(value) == band


def test_numeric_bins_put_an_edge_value_in_the_lower_bin() -> None:
    edges = [10.0, 20.0]
    assert psi.numeric_counts([5, 10, 10.5, 20, 21, 1000], edges) == [2, 2, 2]


def test_categorical_bins_send_unknown_codes_to_other() -> None:
    cats = ["collision", "flood", psi.OTHER]
    assert psi.categorical_counts(["flood", "collision", "meteor", "flood"], cats) == [1, 2, 1]
    with pytest.raises(ValueError, match="other"):
        psi.categorical_counts([], ["collision"])


def test_quantile_edges_are_deciles_without_duplicates() -> None:
    assert psi.quantile_edges([float(v) for v in range(100)]) == [
        10.0,
        20.0,
        30.0,
        40.0,
        50.0,
        60.0,
        70.0,
        80.0,
        90.0,
    ]
    assert psi.quantile_edges([0.0] * 50 + [1.0] * 50) == [0.0, 1.0]


def test_percentile_is_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 95.0
    assert percentile([7.0], 95) == 7.0
    assert percentile([], 95) is None


def test_cost_uses_the_business_case_prices_and_cached_tokens_once() -> None:
    # 800 uncached x 9.27 + 200 cached x 0.93 + 100 out x 46.35, per million.
    assert cost_inr(1000, 200, 100) == Decimal("0.0122")
    assert cost_inr(1_000_000, 0, 0) == Decimal("9.2700")
    assert cost_inr(0, 0, 1_000_000) == Decimal("46.3500")


def test_status_orders_red_over_amber_and_respects_volume() -> None:
    t = Threshold(0.02, 0.05, min_count=20)
    assert status(None, t, 100) == "no_data"
    assert status(0.9, t, 19) == "low_volume"
    assert status(0.01, t, 20) == "green"
    assert status(0.02, t, 20) == "amber"
    assert status(0.05, t, 20) == "red"
    assert status(1.0, THRESHOLDS["unknown_tool_denials"], 1) == "red"
    assert status(0.0, THRESHOLDS["unknown_tool_denials"], 0) == "green"


def _span(stage: str, ms: int, **attributes: object) -> TraceSpan:
    return TraceSpan(
        trace_id="t" * 32,
        span_id="s" * 16,
        parent_span_id=None,
        name="llm.complete",
        started_at=datetime.now(UTC).isoformat(),
        duration_ms=ms,
        status="ok",
        attributes={"stage": stage, "outcome": "completed", **attributes},
    )


def test_model_calls_sum_tokens_holds_cost_and_latency_per_stage() -> None:
    spans = [
        _span("coverage", 100, tokens_in=1000, tokens_cached=200, tokens_out=100),
        _span("coverage", 300, tokens_in=1000, tokens_cached=200, tokens_out=100),
        _span("coverage", 900, outcome="held", reason="llm_unavailable"),
        _span("copilot", 50, outcome="held", reason="llm_response_blocked"),
    ]
    out = model_calls(spans, claims_touched=2)
    coverage = next(s for s in out["by_stage"] if s["stage"] == "coverage")
    assert (coverage["calls"], coverage["held"]) == (3, 1)
    assert coverage["holds_by_reason"] == {"llm_unavailable": 1}
    assert (coverage["tokens_in"], coverage["tokens_cached"], coverage["tokens_out"]) == (
        2000,
        400,
        200,
    )
    assert coverage["cost_inr"] == "0.0245"  # (1600 x 9.27 + 400 x 0.93 + 200 x 46.35) / 1e6
    assert (coverage["latency_ms_p50"], coverage["latency_ms_p95"]) == (300.0, 900.0)
    assert out["cost_per_claim_inr"] == "0.0122"
    checks = {c["metric"]: c for c in out["checks"]}
    assert checks["model_hold_rate"]["value"] == 0.5
    assert checks["llm_response_blocked_rate"]["value"] == 0.25
    assert checks["model_hold_rate"]["status"] == "low_volume"  # 4 calls are too few
    assert checks["cost_per_claim_inr"]["status"] == "green"


def test_without_usage_no_cost_per_claim_is_claimed() -> None:
    out = model_calls([_span("extraction", 10)], claims_touched=1)
    assert out["calls_with_usage"] == 0
    assert out["cost_per_claim_inr"] is None


def _claim(incident_type: str, estimate: int) -> features.ClaimFeatures:
    return features.features_of(
        incident_date=date(2026, 12, 1),
        reported_date=date(2026, 12, 3),
        incident_type=incident_type,
        estimate_inr=Decimal(estimate),
        period_from=date(2026, 6, 1),
        vehicle_first_registered=date(2019, 12, 1),
        product_code="PC-SAOD",
    )


def test_features_are_measured_from_dates_and_the_schedule() -> None:
    f = _claim("collision", 120000)
    assert (f.days_to_report, f.policy_age_days, f.vehicle_age_years) == (2.0, 183.0, 7.0)
    assert (
        features.features_of(
            incident_date=date(2026, 12, 1),
            reported_date=date(2026, 12, 1),
            incident_type="theft",
            estimate_inr=1,
        ).policy_age_days
        is None
    )


def test_a_flood_surge_shows_as_red_peril_drift_against_the_reference() -> None:
    usual = drift([_claim("collision", 120000)] * 150)
    surge = drift([_claim("flood", 120000)] * 130 + [_claim("collision", 120000)] * 20)
    peril = {f["feature"]: f for f in usual["features"]}["incident_type"]
    assert peril["check"]["status"] == "green", peril
    flood = {f["feature"]: f for f in surge["features"]}["incident_type"]
    assert flood["check"]["status"] == "red" and flood["psi"] > 1, flood
    few = drift([_claim("flood", 120000)] * 10)
    assert {f["feature"]: f for f in few["features"]}["incident_type"]["check"]["status"] == (
        "low_volume"
    )


def test_the_reference_holds_edges_and_shares_only() -> None:
    ref = features.reference()
    assert ref["claims"] == 16420
    for name, spec in ref["features"].items():
        assert set(spec) == {"kind", "edges", "shares", "count"} or set(spec) == {
            "kind",
            "categories",
            "shares",
            "count",
        }, name
        assert sum(spec["shares"]) == pytest.approx(1.0, abs=1e-4), name


def test_the_window_defaults_to_24_hours_and_refuses_empty_or_long_windows() -> None:
    now = datetime(2026, 12, 16, 12, tzinfo=UTC)
    assert window(None, now, 24) == (now - timedelta(hours=24), now)
    naive = datetime(2026, 12, 16, 12)
    assert window(naive - timedelta(hours=1), naive, 24)[1] == now  # naive means UTC
    for since, until in ((now, now), (now - timedelta(days=401), now)):
        with pytest.raises(BadRequest):
            window(since, until, 24)
