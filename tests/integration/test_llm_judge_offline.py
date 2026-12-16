"""The answer-quality judge end to end, offline (ADR-133): eval claims through the real
application, copilot and judge answered by the stand-in model behind the gateway."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from harness.leak_scan import LeakScanner
from scripts.llm_judge import run as judge_run
from scripts.llm_judge.standin import StandInModel


@pytest.fixture(scope="module")
def offline_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    out = tmp_path_factory.mktemp("judge")
    seen: list[StandInModel] = []
    original = judge_run.StandInModel

    class Recording(original):  # type: ignore[misc, valid-type]
        def __init__(self) -> None:
            super().__init__()
            seen.append(self)

    judge_run.StandInModel = Recording  # type: ignore[misc]
    try:
        assert judge_run.main(["--max-claims", "3", "--workers", "1", "--out", str(out)]) == 0
    finally:
        judge_run.StandInModel = original  # type: ignore[misc]
    result = json.loads((Path(out) / "results.json").read_text("utf-8"))
    return {"result": result, "calls": seen[0].calls, "text": (out / "results.json").read_text()}


def test_every_answer_is_judged_and_reported(offline_run: dict[str, Any]) -> None:
    result = offline_run["result"]
    metrics = result["metrics"]
    assert metrics["answers"] >= 12 and metrics["completed"] == metrics["answers"]
    for name in (
        "faithfulness",
        "answer_relevancy",
        "citation_expected_source",
        "citation_support",
        "abstain_correctness",
    ):
        assert metrics[name]["n"] > 0, name
    assert result["run"]["judge_model"] == "gpt-6.1-terra"
    assert result["run"]["copilot_model"] == "gpt-6-luna"
    assert result["calibration"]["held"] == 0
    for name, agree in result["calibration"]["agreement"].items():
        assert agree["n"] > 0 and agree["accuracy"] is not None, name


def test_the_judge_runs_only_as_a_gateway_purpose_on_its_own_model(
    offline_run: dict[str, Any],
) -> None:
    calls = offline_run["calls"]
    judged = [c for c in calls if c["purpose"] == "judge"]
    assert judged and all(c["model"] == "gpt-6.1-terra" for c in judged)
    assert all(c["model"] == "gpt-6-luna" for c in calls if c["purpose"] == "copilot")


def test_no_clear_value_reaches_the_model_or_the_results(offline_run: dict[str, Any]) -> None:
    scanner = LeakScanner.from_file()
    sent = [(c["purpose"], m["content"]) for c in offline_run["calls"] for m in c["messages"]]
    assert sent
    assert not scanner.scan_many(sent)
    assert any("tok_" in text for _, text in sent)  # the eval claims' values went as tokens
    assert not scanner.scan(offline_run["text"], "results.json")


def test_results_hold_ids_and_numbers_not_text(offline_run: dict[str, Any]) -> None:
    text = offline_run["text"]
    # Words of the eval documents and of the stand-in answers stay out of the file.
    for fragment in ("Synthetic Motors", "According to the source", "REPAIR ESTIMATE", "tok_"):
        assert fragment not in text
