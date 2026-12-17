"""The blur/damage trade-off runner (scripts/experiments/blur_damage_tradeoff.py): its
patterns, masks, cap rule, cost meter and scoring. No model and no photo file is used."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.imaging import detectors, redaction
from scripts.experiments import blur_damage_tradeoff as bd


def test_patterns_are_fixed_and_p1_is_the_app_as_it_is() -> None:
    assert list(bd.PATTERNS) == ["P1", "P2a", "P2b", "P3", "P4a", "P4b", "P6"]
    p1 = bd.PATTERNS["P1"]
    assert (p1.lpd_blur_min, p1.yolo_blur_min, p1.merge, p1.cap_percentile) == (
        None,
        None,
        True,
        None,
    )
    assert (bd.PATTERNS["P2a"].lpd_blur_min, bd.PATTERNS["P2a"].yolo_blur_min) == (0.3, 0.2)
    p6 = bd.PATTERNS["P6"]
    assert (p6.lpd_blur_min, p6.yolo_blur_min, p6.merge, p6.cap_percentile) == (
        0.3,
        0.2,
        False,
        0.99,
    )


def test_applied_sets_the_parameters_and_puts_them_back() -> None:
    before = (
        detectors.LPD_BLUR_MIN,
        detectors.YOLO_BLUR_MIN,
        detectors.MODEL_BOX_MAX_AREA_SHARE,
        redaction._merged,
    )
    with bd.applied(bd.PATTERNS["P6"], {"P4a": 0.14, "P4b": 0.06}):
        assert detectors.LPD_BLUR_MIN == 0.3
        assert detectors.YOLO_BLUR_MIN == 0.2
        assert detectors.MODEL_BOX_MAX_AREA_SHARE == 0.14
        assert redaction._merged is bd.separate
    after = (
        detectors.LPD_BLUR_MIN,
        detectors.YOLO_BLUR_MIN,
        detectors.MODEL_BOX_MAX_AREA_SHARE,
        redaction._merged,
    )
    assert after == before


def test_applied_puts_the_parameters_back_after_an_error() -> None:
    before = detectors.LPD_BLUR_MIN
    with pytest.raises(RuntimeError), bd.applied(bd.PATTERNS["P2b"]):
        raise RuntimeError("boom")
    assert detectors.LPD_BLUR_MIN == before


def test_a_cap_pattern_refuses_to_run_without_the_caps() -> None:
    with pytest.raises(ValueError), bd.applied(bd.PATTERNS["P4a"]):
        pass


def test_the_caps_are_percentiles_of_the_valid_split_rounded_up(tmp_path: Path) -> None:
    coco = {
        "images": [{"id": i, "width": 100, "height": 100} for i in range(100)],
        "annotations": [
            {"image_id": i, "bbox": [0, 0, 10, i + 1]} for i in range(100)
        ],  # area shares 0.001 .. 0.100
    }
    (tmp_path / "_annotations.coco.json").write_text(json.dumps(coco), encoding="utf-8")
    shares = bd.plate_area_shares(tmp_path)
    assert len(shares) == 100
    assert bd.percentile(shares, 0.99) == pytest.approx(0.099)
    caps = bd.caps_from_valid(shares)
    assert caps == {"P4a": 0.099, "P4b": 0.095}
    assert all(
        cap >= bd.percentile(shares, q) for cap, q in zip(caps.values(), (0.99, 0.95), strict=True)
    )


def test_separate_keeps_overlapping_boxes_apart_where_merge_joins_them() -> None:
    boxes = [((0, 0, 10, 10), 6.0), ((5, 5, 40, 12), 6.0)]
    assert bd.separate(boxes) == boxes
    assert redaction._merged(boxes) == [((0, 0, 40, 12), 6.0)]
    answer = {"boxes": [{"box": [10, 10, 20, 20]}, {"box": [18, 30, 60, 40]}]}
    merged = bd.blurred_mask([answer], (100, 100), merge=True)
    apart = bd.blurred_mask([answer], (100, 100), merge=False)
    # Each box alone covers less than their merged bounding box, and is inside it.
    assert apart.sum() < merged.sum()
    assert not (apart & ~merged).any()


def test_damage_mask_uses_polygons_else_boxes() -> None:
    polygon = {"segmentation": [[0, 0, 10, 0, 10, 10, 0, 10]], "bbox": [0, 0, 50, 50]}
    box_only = {"segmentation": [], "bbox": [20, 20, 5, 5]}
    mask = bd.damage_mask([polygon, box_only], (100, 100))
    assert mask[5, 5] and mask[22, 22]
    assert not mask[40, 40]  # inside the polygon's bbox, outside the polygon


def test_blur_summary_counts_hidden_damage_and_outcomes() -> None:
    rows = [
        bd.Offline(0, "sent", True, 0.5, 100, 60, False),
        bd.Offline(1, "held:image_detection_uncertain", False, 0.1, 100, 0, False),
        bd.Offline(2, "held:image_plate_not_found", True, 0.0, 0, 0, True),
    ]
    s = bd.blur_summary(rows)
    assert s["damage_pixels_blurred_share"] == 0.3
    assert s["photos_with_damage_largely_hidden"] == 1
    assert s["released_adr118"] == 2
    assert s["strict"] == {
        "held:image_detection_uncertain": 1,
        "held:image_plate_not_found": 1,
        "sent": 1,
    }


class _Cache:
    def __init__(self, last: Any) -> None:
        self.last = last


def test_no_candidate_means_nothing_at_any_threshold() -> None:
    empty = {"status": "ok", "boxes": []}
    det = bd.Detectors(None, None, _Cache(empty), _Cache([]), _Cache([]), _Cache([]), _Cache(empty))  # type: ignore[arg-type]
    assert bd.no_candidate(det)
    det.text = _Cache([(0.0, 0.0, 5.0, 5.0, 0.9)])  # type: ignore[assignment]
    assert not bd.no_candidate(det)


def test_cached_answers_once_per_input() -> None:
    calls: list[bytes] = []

    def inner(data: bytes) -> dict[str, Any]:
        calls.append(data)
        return {"status": "ok", "boxes": []}

    cached = bd.Cached(inner)
    cached.detect(b"a")
    cached.detect(b"a")
    cached.detect(b"b")
    assert calls == [b"a", b"b"]


def test_rupees_use_the_luna_rates_and_the_rbi_rate() -> None:
    assert bd.rupees(1_000_000, 0, 0) == Decimal("9.270240")
    assert bd.rupees(0, 0, 1_000_000) == Decimal("46.351200")
    assert bd.rupees(1_000_000, 1_000_000, 0) == Decimal("0.9270240")


class _Inner:
    def complete(self, **kwargs: Any) -> str:
        return "{}"


def test_the_meter_refuses_a_call_once_the_cap_is_spent(tmp_path: Path) -> None:
    ledger = bd.Ledger(tmp_path / "ledger.json", Decimal("1"), real=True)
    metered = bd.MeteredTransport(_Inner(), ledger, fake=False)
    metered.complete(purpose="damage")
    assert metered.meter.calls == 1
    ledger.add(Decimal("1"))
    with pytest.raises(bd.CapReached):
        metered.complete(purpose="damage")
    again = bd.Ledger(tmp_path / "ledger.json", Decimal("1"), real=True)
    assert again.spent == Decimal("1")


def test_scores_use_the_damage_eval_definition() -> None:
    rows = [
        {"i": 0, "truth": ["dent", "scratch"], "predicted": ["deformation"], "outcome": "assessed",
         "held": None},
        {"i": 1, "truth": ["broken"], "predicted": ["broken", "crack"], "outcome": "assessed",
         "held": None},
        {"i": 2, "truth": ["dent"], "predicted": [], "outcome": "held",
         "held": "image_detection_uncertain"},
    ]  # fmt: skip
    s = bd.scores(rows)
    # deformation counts as dent (ADR-128): TP dent, broken; FN scratch; FP crack.
    assert (s["tp"], s["fp"], s["fn"], s["held"]) == (2, 1, 1, 1)
    assert s["recall"] == pytest.approx(2 / 3, abs=1e-4)
    only_first = bd.scores(rows, keep={0})
    assert (only_first["tp"], only_first["fn"]) == (1, 1)
    assert bd.span([0.5, None, 0.4]) == [0.4, 0.5]
