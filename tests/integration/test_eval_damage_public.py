"""scripts/eval_damage_public.py (ADR-117) on a tiny COCO set built from fixture photos.

CI has no `data/`, so the set is made here: two splits, five images, one of them named
like a fixture source photo (left out). Checks the type mapping, the metric arithmetic,
that a held photo is neither a hit nor a miss, the strict outcome next to the evaluated
one, the refusal to start without a key, and that no canary reaches the outputs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from harness.leak_scan import LeakScanner
from scripts import eval_damage_public as ev
from tests.support.images import photo, plate_box
from tests.support.llm import FakeLLM

CLAIM = "CL-30418"
# category ids as in the Roboflow export
CATEGORIES = [
    {"id": 0, "name": "car-damages"},
    {"id": 1, "name": "Broken part"},
    {"id": 2, "name": "Corrosion"},
    {"id": 3, "name": "Cracked"},
    {"id": 4, "name": "Dent"},
    {"id": 5, "name": "Flaking"},
    {"id": 6, "name": "Missing part"},
    {"id": 7, "name": "Paint chip"},
    {"id": 8, "name": "Scratch"},
]
# split -> [(file name, fixture photo, category ids)]
IMAGES = {
    "test": [
        ("Car-damages-1_png.rf.a1.jpg", "photo_1.jpg", [4, 7, 4]),  # dent, other
        ("Car-damages-2_png.rf.b2.jpg", "photo_2.jpg", [8, 3]),  # scratch, crack
    ],
    "valid": [
        ("Car-damages-3_png.rf.c3.jpg", "photo_3.jpg", [6, 2]),  # missing, other
        ("Car-damages-4_png.rf.d4.jpg", "photo_1.jpg", [1]),  # broken
        ("Car-damages-645_png.rf.e5.jpg", "photo_2.jpg", [5]),  # a fixture source: left out
    ],
}


def _dataset(root: Path) -> Path:
    for split, images in IMAGES.items():
        folder = root / split
        folder.mkdir(parents=True)
        coco: dict[str, Any] = {"categories": CATEGORIES, "images": [], "annotations": []}
        for image_id, (name, source, categories) in enumerate(images):
            (folder / name).write_bytes(photo(CLAIM, source))
            coco["images"].append({"id": image_id, "file_name": name})
            for category in categories:
                coco["annotations"].append(
                    {"id": len(coco["annotations"]), "image_id": image_id, "category_id": category}
                )
        (folder / ev.ANNOTATIONS).write_text(json.dumps(coco), encoding="utf-8")
    return root


class _Answers:
    """A detector answering from a list, one answer per photo in the order redacted."""

    def __init__(self, answers: list[dict[str, Any]]) -> None:
        self._answers = list(answers)

    def detect(self, image: bytes) -> dict[str, Any]:
        return self._answers.pop(0)


def _found() -> dict[str, Any]:
    return {
        "status": "ok",
        "boxes": [{"box": list(plate_box(CLAIM, "photo_1.jpg")), "confidence": 0.9}],
    }


NO_FACES = {"status": "ok", "boxes": []}


def _replies(texts: list[dict[str, Any]]) -> FakeLLM:
    model = FakeLLM()
    pending = list(texts)
    model.respond("damage", lambda _call: pending.pop(0))
    return model


def _run(tmp_path: Path, accept_no_plate: bool) -> tuple[ev.Run, FakeLLM]:
    items, excluded = ev.load(_dataset(tmp_path / "data"))
    gateway, state = ev.build_gateway(fake=True)
    model = _replies(
        [
            {
                "damages": [
                    {"part": "front bumper", "type": "Dent", "severity": "minor"},
                    {"part": "bonnet", "type": "scratch", "severity": "minor"},
                    {"part": "roof", "type": "deformation", "severity": "severe"},
                ]
            },
            {"damages": [{"part": "rear_bumper", "type": "scratch", "severity": "minor"}]},
            {"damage": "the reply is not the schema"},
        ]
    )
    state.llm_transport = model
    # Order redacted: test/1 (plate), test/2 (no plate), valid/3 (unsure), valid/4 (plate).
    plates = _Answers([_found(), NO_FACES, {"status": "uncertain", "boxes": []}, _found()])
    faces = _Answers([NO_FACES] * 4)
    run = ev.evaluate(
        items, gateway, plates, faces, accept_no_plate=accept_no_plate, concurrency=1,
        excluded=excluded,
    )  # fmt: skip
    return run, model


def test_load_maps_the_dataset_classes_and_leaves_out_fixture_sources(tmp_path: Path) -> None:
    items, excluded = ev.load(_dataset(tmp_path / "data"))
    assert excluded == 1
    assert [(i.split, i.file_name, sorted(i.truth)) for i in items] == [
        ("test", "Car-damages-1_png.rf.a1.jpg", ["dent", "other"]),
        ("test", "Car-damages-2_png.rf.b2.jpg", ["crack", "scratch"]),
        ("valid", "Car-damages-3_png.rf.c3.jpg", ["missing", "other"]),
        ("valid", "Car-damages-4_png.rf.d4.jpg", ["broken"]),
    ]
    assert "Car-damages-645" in ev.fixture_stems()


def test_metrics_count_held_photos_apart_from_hits_and_misses(tmp_path: Path) -> None:
    run, model = _run(tmp_path, accept_no_plate=True)

    assert run.model_calls == 3 == len(model.of("damage"))
    by_name = {r.file_name: r for r in run.results}
    first = by_name["Car-damages-1_png.rf.a1.jpg"]
    assert (first.outcome, first.predicted, first.plate) == (
        "assessed", ["deformation", "dent", "scratch"], "found",
    )  # fmt: skip
    second = by_name["Car-damages-2_png.rf.b2.jpg"]
    assert (second.outcome, second.plate, second.strict_reason) == (
        "assessed", "none_accepted", "image_plate_not_found",
    )  # fmt: skip

    m = ev.metrics(run.results)
    assert (m["assessed"], m["held"]) == (2, 2)
    assert m["held_reasons"] == {"image_detection_uncertain": 1, "llm_output_invalid": 1}
    per = m["per_type"]
    assert per["dent"] | {} == {
        "true_positive": 1, "false_positive": 0, "false_negative": 0, "support": 1,
        "precision": 1.0, "recall": 1.0,
    }  # fmt: skip
    assert (per["scratch"]["true_positive"], per["scratch"]["false_positive"]) == (1, 1)
    assert per["crack"]["false_negative"] == 1 and per["crack"]["recall"] == 0.0
    # The broken part and the missing part are on held photos: not misses.
    assert per["broken"]["support"] == 0 and per["broken"]["recall"] is None
    assert per["missing"]["support"] == 0
    assert per["other"]["false_negative"] == 1
    micro = m["micro_scored_types"]
    assert (micro["true_positive"], micro["false_positive"], micro["false_negative"]) == (2, 1, 1)
    assert (micro["precision"], micro["recall"], micro["f1"]) == (0.6667, 0.6667, 0.6667)
    assert m["any_damage"] == {"labelled_damaged": 2, "detected": 2, "rate": 1.0}
    assert m["unlabelled_types_predicted"] == {"deformation": 1}

    assert ev.strict_counts(run.results) == {
        "sent": 2,
        "held": {"image_detection_uncertain": 1, "image_plate_not_found": 1},
    }


def test_without_accept_no_plate_a_photo_without_a_plate_is_held_and_not_sent(
    tmp_path: Path,
) -> None:
    run, model = _run(tmp_path, accept_no_plate=False)
    assert run.model_calls == 2 == len(model.of("damage"))
    held = {r.file_name: r.held_reason for r in run.results if r.outcome == "held"}
    assert held["Car-damages-2_png.rf.b2.jpg"] == "image_plate_not_found"


def test_the_real_mode_refuses_to_start_without_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ev.main(["--dataset", str(_dataset(tmp_path / "data")), "--out", str(tmp_path)]) == 2
    assert not (tmp_path / "results.json").exists()


def test_the_fake_run_writes_codes_and_counts_only(tmp_path: Path) -> None:
    out = tmp_path / "out"
    code = ev.main(
        ["--fake", "--accept-no-plate", "--dataset", str(_dataset(tmp_path / "data")),
         "--out", str(out), "--concurrency", "2"]
    )  # fmt: skip
    assert code == 0
    rows = json.loads((out / "results.json").read_text("utf-8"))
    assert len(rows) == 4
    allowed = set(ev.TYPE_MAP.values()) | set(ev.UNLABELLED)
    for row in rows:
        assert set(row) == {
            "file_name", "split", "truth_types", "predicted_types", "outcome", "held_reason",
            "plate", "strict_outcome", "strict_reason",
        }  # fmt: skip
        assert set(row["predicted_types"]) <= allowed
        assert row["outcome"] in {"assessed", "held"}
    summary = json.loads((out / "summary.json").read_text("utf-8"))
    assert summary["mode"] == "fake" and summary["excluded_fixture_sources"] == 1
    assert summary["metrics"]["photos"] == 4
    scanner = LeakScanner.from_file()
    for name in ("results.json", "summary.json"):
        assert scanner.scan((out / name).read_text("utf-8"), name) == []
