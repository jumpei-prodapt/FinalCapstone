"""The blur/damage trade-off runner (scripts/experiments/blur_damage_tradeoff.py): its
patterns, masks, cap rule, cost meter and scoring. No model and no photo file is used."""

from __future__ import annotations

import argparse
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


# --- the single-detector arms ---


def test_arms_are_fixed() -> None:
    assert bd.SINGLE_ARMS == ("shape", "lpd", "yolo", "text", "lpd_yolo", "stack")
    assert bd.ABLATIONS == ("no_shape", "no_lpd", "no_yolo", "no_text")
    assert bd.ARMS == bd.SINGLE_ARMS + bd.ABLATIONS
    with pytest.raises(ValueError):
        bd.Arm("faces", None)  # type: ignore[arg-type]


def test_an_arm_blurs_from_its_floor_and_releases_only_on_its_own_vouch() -> None:
    plate = (10.0, 10.0, 50.0, 25.0)  # a plate's geometry in a 200 x 200 photo
    weak = [(*plate, 0.3)]
    strong = [(*plate, 0.8)]
    below = [(*plate, 0.05)]
    # Found, blurred, not vouched: held as uncertain.
    answer = bd.arm_answer([(weak, 0.1)], 200, 200, 0.7)
    assert answer["status"] == "uncertain" and len(answer["boxes"]) == 1
    # Vouched: released, its box blurred.
    assert bd.arm_answer([(strong, 0.1)], 200, 200, 0.7)["status"] == "ok"
    # Below the floor: no box, so "ok" with nothing (the redactor holds it: no plate).
    assert bd.arm_answer([(below, 0.1)], 200, 200, 0.7) == {"status": "ok", "boxes": []}


def test_a_low_box_of_one_model_is_vouched_for_by_the_other_in_a_combined_arm() -> None:
    lpd = [(10.0, 10.0, 50.0, 25.0, 0.2)]
    yolo = [(100.0, 100.0, 140.0, 115.0, 0.9)]
    answer = bd.arm_answer([(lpd, 0.1), (yolo, 0.05)], 200, 200, 0.7)
    assert answer["status"] == "ok"
    assert len(answer["boxes"]) == 2


def test_a_box_without_a_plates_geometry_is_dropped_from_blur_and_vouching() -> None:
    huge = [(0.0, 0.0, 190.0, 120.0, 0.95)]  # over a quarter of the photo
    assert bd.arm_answer([(huge, 0.1)], 200, 200, 0.7) == {"status": "ok", "boxes": []}


def test_text_rows_alone_release_on_any_row_they_blur() -> None:
    row = [(10.0, 10.0, 14.0, 30.0, 0.6)]  # tall and narrow: not a plate's geometry
    answer = bd.arm_answer([(row, 0.0)], 200, 200, None, plate_like=False)
    assert answer["status"] == "ok" and len(answer["boxes"]) == 1


def test_small_plate_photos_keep_photos_with_a_plate_under_40_px() -> None:
    class Photo:
        def __init__(self, *plates: tuple[int, int, int, int]) -> None:
            self.plates = plates

    small, big = Photo((0, 0, 39, 10)), Photo((0, 0, 40, 10))
    mixed = Photo((0, 0, 100, 30), (5, 5, 30, 12))
    assert bd.small_plate_photos([small, big, mixed]) == [small, mixed]


def test_plate_summary_drops_timings() -> None:
    by_width = {"under_40px": {"plates": 1, "missed": 0, "sent_sharp": 0, "held": 1, "found": 1}}
    summary = {
        "photos": {"count": 2, "sent": 1, "held": 1, "held_reasons": {}, "redact_seconds": {}},
        "plates": {"plates": 2, "found": 2, "missed": 0, "sent_sharp": 0, "sent_unjudged": 0,
                   "held": 1, "coverage": {}},
        "sent_with_a_sharp_plate": 0,
        "plates_by": {"width": by_width},
    }  # fmt: skip
    slim = bd.plate_summary(summary)
    assert "redact_seconds" not in slim["photos"]
    assert slim["by_width"]["under_40px"] == {"plates": 1, "missed": 0, "sent_sharp": 0, "held": 1}


def test_cached_without_keep_runs_every_time() -> None:
    calls: list[bytes] = []
    cached = bd.Cached(lambda data: calls.append(data), keep=False)
    cached(b"a")
    cached(b"a")
    assert calls == [b"a", b"a"]


def test_every_arm_lists_its_model_files() -> None:
    assert set(bd.ARM_MODELS) == set(bd.ARMS)
    assert bd.ARM_MODELS["shape"] == []
    assert {f["file"] for f in bd.ARM_MODELS["stack"]} == {
        f["file"] for name in ("lpd", "yolo", "text") for f in bd.ARM_MODELS[name]
    }


# --- the leave-one-out arms ---


def _png(width: int = 200, height: int = 200) -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), (128, 128, 128)).save(out, format="PNG")
    return out.getvalue()


def _stub_detectors(shape_status: str = "ok") -> bd.Detectors:
    plate = (10.0, 10.0, 50.0, 25.0)

    class Shape:
        def detect(self, _image: bytes) -> dict[str, Any]:
            return {"status": shape_status, "boxes": []}

    def lpd(_rgb: Any) -> list[Any]:
        return [(*plate, 0.9)]  # vouches on its own

    def yolo(_rgb: Any) -> list[Any]:
        return [(100.0, 100.0, 140.0, 115.0, 0.3)]  # blurred, never vouches

    def text(_rgb: Any) -> list[Any]:
        return [(150.0, 20.0, 160.0, 30.0, 0.5)]

    parts = {"shape": Shape(), "lpd": lpd, "yolo": yolo, "text": text}
    used = parts if bd.has_text_rows() else {k: v for k, v in parts.items() if k != "text"}
    stack = detectors.VouchedPlateDetector(**used)
    return bd.Detectors(stack, None, *parts.values(), None)  # type: ignore[arg-type]


def test_an_ablation_is_the_stack_with_one_part_finding_nothing() -> None:
    det = _stub_detectors()
    image = _png()
    rows = 1 if bd.has_text_rows() else 0  # the text-row pass exists only with PR #102
    stack = bd.Arm("stack", det).detect(image)
    assert stack["status"] == "ok" and len(stack["boxes"]) == 2 + rows
    # Without LPD-YuNet, the only vouching box is gone: held as uncertain, rest blurred.
    no_lpd = bd.Arm("no_lpd", det).detect(image)
    assert no_lpd["status"] == "uncertain" and len(no_lpd["boxes"]) == 1 + rows
    assert len(bd.Arm("no_yolo", det).detect(image)["boxes"]) == 1 + rows
    assert len(bd.Arm("no_text", det).detect(image)["boxes"]) == 2
    with pytest.raises(ValueError):
        bd.ablated("stack", det)


def test_without_the_shape_detector_its_doubt_no_longer_holds_the_photo() -> None:
    det = _stub_detectors(shape_status="uncertain")
    image = _png()
    assert bd.Arm("stack", det).detect(image)["status"] == "uncertain"
    assert bd.Arm("no_shape", det).detect(image)["status"] == "ok"


def test_each_ablation_loads_the_stacks_files_less_its_own() -> None:
    files = {name: {f["file"] for f in bd.ARM_MODELS[name]} for name in bd.ARMS}
    assert files["no_shape"] == files["stack"]
    for part in ("lpd", "yolo", "text"):
        assert files[f"no_{part}"] == files["stack"] - files[part]


# --- a redactor variant against the measured patterns ---


def _run(pattern: str, rep: int, rows: list[dict[str, Any]], commit: str = "abc") -> dict[str, Any]:
    return {"pattern": pattern, "rep": rep, "photos": len(rows), "rows": rows,
            "app_commit": commit, "inr": "0.5", "errors": {}}  # fmt: skip


def _row(i: int, outcome: str = "assessed", strict: str = "sent") -> dict[str, Any]:
    held = "image_detection_uncertain" if outcome == "held" else None
    return {"i": i, "truth": ["dent"], "predicted": ["dent"] if i % 2 else [],
            "outcome": outcome, "held": held, "strict": strict}  # fmt: skip


def test_a_variant_is_scored_on_the_photos_every_run_assessed(tmp_path: Path) -> None:
    base, variant = tmp_path / "base", tmp_path / "variant"
    (base / "real").mkdir(parents=True)
    (variant / "real").mkdir(parents=True)
    (base / "offline.json").write_text(json.dumps({"_send_positions": [1, 2, 3, 4]}), "utf-8")
    p1 = [_row(1), _row(2), _row(3), _row(4, strict="held:image_plate_not_found")]
    (base / "real" / "P1-r1.json").write_text(json.dumps(_run("P1", 1, p1)), "utf-8")
    capped = [_row(1), _row(2, "held", "held:image_detection_uncertain"), _row(3), _row(4)]
    (variant / "real" / "P1-r1.json").write_text(json.dumps(_run("P1", 1, capped, "def")), "utf-8")
    report = tmp_path / "out.json"
    args = argparse.Namespace(
        out=base, variant_out=variant, label="B", compare=["P1"], report=report
    )
    assert bd.variant_report(args) == 0
    doc = json.loads(report.read_text("utf-8"))
    assert doc["scored_common"] == 3  # photo 2 is held by the variant
    assert doc["scored_variant_strict_sent"] == 3
    assert doc["variant"]["held_by_redactor"] == 1
    assert doc["variant"]["app_commit"] == "def"
    assert doc["variant"]["strict_outcomes"] == {"held:image_detection_uncertain": 1, "sent": 3}
    # Photos 1 and 3 are found, 4 is missed: recall 2/3 for both on the same photos.
    assert doc["variant"]["common_recall"] == [0.6667, 0.6667]
    assert doc["base"]["P1"]["common_recall"] == [0.6667, 0.6667]
