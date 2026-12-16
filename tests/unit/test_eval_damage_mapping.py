"""scripts/eval_damage_public.py scoring under ADR-128: `deformation` scored as Dent, the
ADR-118 scores and a naive baseline beside it, and re-scoring an earlier run offline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import damage
from scripts import eval_damage_public as ev


def _results() -> list[ev.Result]:
    return [
        ev.Result("a.jpg", "test", ["dent"], ["deformation"], "assessed", plate="found"),
        ev.Result("b.jpg", "test", ["scratch", "broken"], ["scratch"], "assessed"),
        ev.Result("c.jpg", "valid", ["dent"], [], "held", "image_detection_uncertain"),
    ]


def test_deformation_is_scored_as_dent_under_adr_128_only() -> None:
    after = ev.metrics(_results())
    before = ev.metrics(_results(), ev.ADR118_PREDICTED_AS)
    assert after["predicted_as"] == {"deformation": "dent"}
    assert after["per_type"]["dent"]["true_positive"] == 1
    assert after["per_type"]["dent"]["false_negative"] == 0
    assert before["per_type"]["dent"]["true_positive"] == 0
    assert before["per_type"]["dent"]["false_negative"] == 1
    # The held photo's dent is neither a hit nor a miss under either mapping.
    assert after["per_type"]["dent"]["support"] == before["per_type"]["dent"]["support"] == 1
    assert after["unlabelled_types_predicted"] == {"deformation": 1}


def test_the_baseline_answers_dent_and_scratch_on_assessed_photos_only() -> None:
    card = ev.scorecard(_results())
    base = card["baseline_dent_scratch"]
    assert (base["assessed"], base["held"]) == (2, 1)
    micro = base["micro_scored_types"]
    # a: dent TP, scratch FP; b: scratch TP, dent FP, broken FN
    assert (micro["true_positive"], micro["false_positive"], micro["false_negative"]) == (2, 2, 1)
    assert set(card) == {"metrics", "metrics_adr118_mapping", "baseline_dent_scratch"}


def test_rescore_reads_an_earlier_run_without_a_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    run = ev.Run(_results(), excluded=0, model_calls=2)
    ev.write(tmp_path, run, {"note": "summary not read by --rescore"})
    assert ev.main(["--rescore", str(tmp_path / "results.json")]) == 0
    doc = json.loads((tmp_path / "rescored.json").read_text("utf-8"))
    assert doc["metrics"] == ev.metrics(_results())
    assert doc["metrics_adr118_mapping"] == ev.metrics(_results(), {})
    assert doc["metrics_plate_found_only"]["assessed"] == 1


def test_a_new_run_does_not_overwrite_the_damage_v2_evidence() -> None:
    assert ev.DEFAULT_OUT.name == damage.PROMPT_VERSION
    assert ev.DEFAULT_OUT.parent.name == "damage-public"
