"""scripts/eval_plate_real.py (ADR-129) on fixture photos with scripted detectors.

CI has no `data/`, so a tiny COCO split is built from the synthetic fixtures. Checks the
coverage arithmetic, that a plate the detector finds is blurred and counted found, that a
plate missed while another region is found is counted sent sharp (the red-line-1 case of
W55), that a photo with no plate found is held, and that the summary holds counts only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from harness.leak_scan import LeakScanner
from scripts import eval_plate_real as ev
from tests.support.images import ScriptedDetector, photo, plate_box

CLAIM = "CL-30418"
NAME = "photo_1.jpg"


def _photo(tmp_path: Path) -> ev.Photo:
    path = tmp_path / "car_one.jpg"
    path.write_bytes(photo(CLAIM, NAME))
    return ev.Photo(path, (plate_box(CLAIM, NAME),))


def _away(box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """A box of the same size that shares no pixel with `box`, padding included."""
    x0, y0, x1, y1 = box
    return (0, 0, min(x0 - 1, x1 - x0) // 2, min(y0 - 1, y1 - y0) // 2) if x0 > 40 else (
        x1 + 40, y1 + 40, x1 + 80, y1 + 70
    )  # fmt: skip


def test_coverage_counts_each_pixel_once() -> None:
    plate = (10, 10, 20, 20)
    assert ev.coverage(plate, []) == 0.0
    assert ev.coverage(plate, [(0, 0, 100, 100)]) == 1.0
    assert ev.coverage(plate, [(10, 10, 15, 20)]) == 0.5
    assert ev.coverage(plate, [(10, 10, 15, 20), (10, 10, 15, 20), (15, 10, 20, 15)]) == 0.75
    assert ev.coverage(plate, [(30, 30, 40, 40)]) == 0.0


def test_an_area_beside_the_plate_does_not_change_its_coverage() -> None:
    """An area on the plate's rows but left of it once cut the buffer (a slice whose stop
    fell below 0 counts from the end), so a fully blurred plate read 0.26 (fixed 2026-12-16)."""
    plate = (169, 263, 249, 280)
    over = (156, 245, 259, 295)
    beside = (0, 263, 20, 289)
    assert ev.coverage(plate, [over]) == 1.0
    assert ev.coverage(plate, [beside, over]) == 1.0
    assert ev.coverage(plate, [over, beside]) == 1.0
    assert ev.coverage(plate, [beside]) == 0.0


def test_blurred_areas_are_the_redactors_padded_boxes() -> None:
    answer = {"status": "ok", "boxes": [{"box": [50, 50, 60, 60], "confidence": 1.0}]}
    (area,) = ev.blurred_areas(answer, (200, 200))
    assert area == (46, 46, 64, 64)  # PAD_MIN_PX on every side
    assert ev.blurred_areas({"status": "ok", "boxes": "nope"}, (200, 200)) == []
    assert ev.bucket(0.95, ev.COVERAGE_BUCKETS) == "0.9_up"
    assert ev.bucket(0.0, ev.COVERAGE_BUCKETS) == "none"
    assert ev.bucket(45, ev.WIDTH_BUCKETS) == "40_to_79px"


def test_a_plate_the_detector_finds_is_blurred_and_counted_found(tmp_path: Path) -> None:
    item = _photo(tmp_path)
    row = ev.measure(item, ScriptedDetector(boxes=[item.plates[0]]), ScriptedDetector())
    assert (row.outcome, row.held_reason, row.stray_boxes) == ("sent", None, 0)
    (plate,) = row.plates
    assert plate.coverage == 1.0
    assert plate.outcome == "sent_blurred"


def test_a_plate_missed_while_another_region_is_found_is_sent_sharp(tmp_path: Path) -> None:
    item = _photo(tmp_path)
    stray = _away(item.plates[0])
    row = ev.measure(item, ScriptedDetector(boxes=[stray]), ScriptedDetector())
    assert (row.outcome, row.boxes, row.stray_boxes) == ("sent", 1, 1)
    (plate,) = row.plates
    assert plate.coverage == 0.0
    assert plate.outcome == "sent_sharp"
    summary = ev.summarise([row])
    assert summary["plates"]["sent_sharp"] == 1 and summary["sent_with_a_sharp_plate"] == 1
    assert summary["plates"]["miss_rate"] == 1.0


def test_a_photo_with_no_plate_found_is_held(tmp_path: Path) -> None:
    item = _photo(tmp_path)
    row = ev.measure(item, ScriptedDetector(), ScriptedDetector())
    assert (row.outcome, row.held_reason) == ("held", "image_plate_not_found")
    assert row.plates[0].outcome == "held" and row.plates[0].coverage == 0.0
    unsure = ev.measure(item, ScriptedDetector(status="uncertain"), ScriptedDetector())
    assert unsure.held_reason == "image_detection_uncertain"
    summary = ev.summarise([row, unsure])
    assert summary["photos"]["held_rate"] == 1.0
    assert summary["photos"]["held_reasons"] == {
        "image_detection_uncertain": 1, "image_plate_not_found": 1,
    }  # fmt: skip


def test_load_and_the_written_summary_hold_counts_only(tmp_path: Path) -> None:
    split = tmp_path / "test"
    split.mkdir()
    (split / "car_one.jpg").write_bytes(photo(CLAIM, NAME))
    x0, y0, x1, y1 = plate_box(CLAIM, NAME)
    coco: dict[str, Any] = {
        "categories": [{"id": 0, "name": "license_plate"}],
        "images": [
            {"id": 0, "file_name": "car_one.jpg"},
            {"id": 1, "file_name": "no_plate_labelled.jpg"},
        ],
        "annotations": [
            {"id": 0, "image_id": 0, "category_id": 0, "bbox": [x0, y0, x1 - x0, y1 - y0]},
        ],
    }
    (split / ev.ANNOTATIONS).write_text(json.dumps(coco), encoding="utf-8")
    photos = ev.load(split)
    assert [(p.path.name, p.plates) for p in photos] == [("car_one.jpg", ((x0, y0, x1, y1),))]

    out = tmp_path / "out"
    code = ev.main(["--dataset", str(split), "--out", str(out)])
    text = (out / "summary.json").read_text("utf-8")
    doc = json.loads(text)
    assert doc["model_calls"] == 0 and doc["photos"]["count"] == 1
    assert code == (1 if doc["plates"]["sent_sharp"] else 0)
    assert "car_one" not in text and str(x0) + ", " + str(y0) not in text
    assert LeakScanner.from_file().scan(text, "summary.json") == []
