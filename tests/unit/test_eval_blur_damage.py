"""scripts/eval_blur_damage.py (ADR-155): the share of labelled damage the redactor blurs.

CI has no `data/`, so the arithmetic is checked on hand-made masks and a scripted detector.
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts import eval_blur_damage as ev
from tests.support.images import ScriptedDetector, photo


def test_damage_mask_fills_polygons_and_falls_back_to_boxes() -> None:
    polygon = {"segmentation": [[10, 10, 30, 10, 30, 30, 10, 30]], "bbox": [0, 0, 1, 1]}
    box = {"segmentation": [], "bbox": [50, 50, 10, 10]}
    mask = ev.damage_mask([polygon, box], (100, 100))
    assert mask[20, 20] and mask[55, 55]
    assert not mask[0, 0] and not mask[40, 40]


def test_blurred_mask_is_the_redactors_padded_merged_areas() -> None:
    answer = {"status": "ok", "boxes": [{"box": [40, 40, 60, 60], "confidence": 1.0}]}
    mask = ev.blurred_mask([answer, {"status": "ok", "boxes": []}], (200, 200))
    assert mask[50, 50] and mask[37, 37], "padded by ADR-057's rule (at least 4 px)"
    assert not mask[0, 0] and not mask[100, 100]


def test_strict_outcome_follows_the_redactors_rule() -> None:
    assert ev.strict_outcome({"status": "uncertain", "boxes": []}).endswith("uncertain")
    assert ev.strict_outcome({"status": "ok", "boxes": []}) == "held:image_plate_not_found"
    assert ev.strict_outcome({"status": "ok", "boxes": [{"box": [0, 0, 1, 1]}]}) == "sent"


def test_measure_and_summary_hold_counts_only(tmp_path: Path) -> None:
    path = tmp_path / "close_up.jpg"
    path.write_bytes(photo("CL-30418", "photo_1.jpg"))  # 640 x 640
    damage = [{"segmentation": [], "bbox": [100, 100, 100, 100]}]
    plate = ScriptedDetector(boxes=[(100, 100, 150, 200)])
    row = ev.measure(path, damage, plate, ScriptedDetector())
    assert row["outcome"] == "sent"
    assert row["damage_px"] > 0 and 0.4 < row["damage_blurred_px"] / row["damage_px"] < 0.8

    summary = ev.summarise([row, {**row, "outcome": "held:image_plate_not_found"}])
    assert summary["photos"] == 2 and summary["sent_only"]["photos"] == 1
    assert summary["photos_with_damage_touched"] == 2
    text = json.dumps(summary)
    assert "close_up" not in text and "box" not in text
