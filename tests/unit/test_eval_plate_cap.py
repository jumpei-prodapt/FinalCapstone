"""scripts/eval_plate_cap.py (ADR-160): the cap against the redactor before it, photo by
photo. The parts that decide the verdict: model answers reused, moves and new leaks counted."""

from __future__ import annotations

from typing import Any

import numpy as np

from app.imaging import detectors
from scripts import eval_plate_cap as ev


def test_a_model_runs_once_for_the_same_pixels() -> None:
    calls: list[Any] = []

    def model(rgb: Any) -> list[Any]:
        calls.append(rgb)
        return [(0.0, 0.0, 1.0, 1.0, 0.9)]

    reused = ev.Reused(model)
    pixels = np.zeros((4, 4, 3), dtype=np.uint8)

    assert reused(pixels) == reused(pixels.copy())
    assert len(calls) == 1
    reused(np.ones((4, 4, 3), dtype=np.uint8))
    assert len(calls) == 2
    reused.forget()
    reused(pixels)
    assert len(calls) == 3


def test_moves_count_only_changes() -> None:
    pairs = [("sent", "sent"), ("sent", "held"), ("sent", "held"), ("held", "sent")]
    assert ev._moves(pairs) == {"sent -> held": 2, "held -> sent": 1}


def test_a_plate_newly_sent_sharp_fails_the_run_and_a_fixed_one_does_not() -> None:
    plates = {"after": {"against_before": {"plates_newly_sent_sharp": 1}}}
    fixed = {"after": {"against_before": {"plates_newly_sent_sharp": 0}}}
    lighting = {
        "relit": {"after": {"against_before": {"photos_moved": {"held -> sent_sharp": 1}}}},
        "held_out": {"after": {"against_before": {"photos_moved": {}}}},
    }
    fixtures = {"after": {"photos": 12, "sent_sharp": 1}}

    assert ev.newly_sharp(plates) == 1
    assert ev.newly_sharp(fixed) == 0
    assert ev.newly_sharp(lighting) == 1
    assert ev.newly_sharp(fixtures) == 1


def test_the_alternative_changes_the_constant_only_while_it_runs() -> None:
    seen: list[float] = []

    class Probe:
        def detect(self, image: bytes) -> Any:
            seen.append(detectors.SURE_BOX_MAX_AREA_SHARE)
            return {"status": "ok", "boxes": []}

    before = detectors.SURE_BOX_MAX_AREA_SHARE
    ev._Patched(Probe(), SURE_BOX_MAX_AREA_SHARE=0.059).detect(b"")

    assert seen == [0.059]
    assert detectors.SURE_BOX_MAX_AREA_SHARE == before
