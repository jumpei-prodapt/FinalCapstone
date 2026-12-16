"""The answer-quality judge end to end, offline (ADR-133): eval claims through the real
application, copilot and judge answered by the stand-in model behind the gateway."""

from __future__ import annotations

import argparse
import json
import os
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
    assert result["calibration"]["held_items"] == 0
    for name, agree in result["calibration"]["agreement"].items():
        assert agree["n"] > 0 and agree["accuracy"] is not None, name
        assert agree["labelled"] == agree["judged"] + agree["held"], name
        assert agree["kappa_95"] is not None, name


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


def test_a_citation_that_cannot_be_read_counts_as_unsupported(tmp_path: Path) -> None:
    from harness.eval_gate import load_data

    data = load_data()
    app, tokens, client = judge_run._app(str(tmp_path), StandInModel())
    try:
        call = judge_run._caller(client, tokens, data["claims"][0]["ref"])
        loaded = judge_run.load_eval_claim(call, data, data["claims"][0])
        page = next(iter(loaded.doc_refs))
        citations = [
            {"document_id": page, "page": 1},
            {"document_id": page, "page": 99},
            {"clause_code": "NO-SUCH-CLAUSE"},
        ]
        sources, unresolved = judge_run._sources(app.state, loaded.ref, citations)
    finally:
        app.state.db.engine.dispose()
    assert [s.label for s in sources] == ["S1"]
    assert unresolved == 2


def test_the_near_real_tripwire_list_never_lands_in_the_output_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample, out, scratch = tmp_path / "sample", tmp_path / "out", tmp_path / "scratch"
    for folder in (sample, out, scratch):
        folder.mkdir()
    (sample / "cases.json").write_text(json.dumps({"claims": [], "cases": []}), "utf-8")
    (sample / "tripwire.json").write_text(json.dumps({"canaries": []}), "utf-8")
    monkeypatch.delenv("LLM_TRIPWIRE_FILE", raising=False)
    args = argparse.Namespace(source="near-real", sample=str(sample), out=str(out))
    judge_run._source(args, scratch)
    assert os.environ["LLM_TRIPWIRE_FILE"] == str(scratch / "tripwire.json")
    assert list(out.iterdir()) == []


def test_main_restores_the_tripwire_setting_and_removes_its_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample, out = tmp_path / "sample", tmp_path / "out"
    sample.mkdir()
    (sample / "cases.json").write_text(json.dumps({"claims": [], "cases": []}), "utf-8")
    (sample / "tripwire.json").write_text(json.dumps({"canaries": []}), "utf-8")
    monkeypatch.delenv("LLM_TRIPWIRE_FILE", raising=False)
    argv = ["--source", "near-real", "--sample", str(sample), "--out", str(out)]
    assert judge_run.main([*argv, "--skip-calibration"]) == 0
    assert "LLM_TRIPWIRE_FILE" not in os.environ
    assert sorted(p.name for p in out.iterdir()) == ["results.json"]


def test_nothing_under_evidence_llm_judge_holds_a_canary_or_a_tripwire_list() -> None:
    folder = judge_run.ROOT / "evidence" / "llm-judge"
    files = [p for p in folder.rglob("*") if p.is_file()]
    assert files
    assert not [p for p in files if p.name == "tripwire.json"]
    scanner = LeakScanner.from_file()
    assert not scanner.scan_many((str(p), p.read_text("utf-8")) for p in files)


def test_owner_review_sheet_round_trip(tmp_path: Path) -> None:
    from scripts.llm_judge import owner_review

    sheet = tmp_path / "sheet.md"
    owner_review.write_sheet(sheet)
    text = sheet.read_text("utf-8")
    assert text.count("\n## cal-") == len(owner_review.SELECTED) == 10
    assert not LeakScanner.from_file().scan(text)
    # The owner agrees everywhere except one label of cal-05.
    items = {i["id"]: i for i in json.loads(judge_run.CALIBRATION_FILE.read_text())["items"]}
    lines, current = [], None
    for line in text.splitlines():
        if line.startswith("## cal-"):
            current = line[3:]
        elif line.startswith("| `") and current:
            key = line.split("`")[1]
            labels = items[current]["labels"]
            value = labels["citation_support"].get(key) if key.startswith("S") else labels[key]
            if current == "cal-05" and key == "faithful":
                value = not value
            word = {True: "はい", False: "いいえ", None: "該当なし"}[value]
            line = line.rstrip().removesuffix("|").rstrip() + f" {word} |"
        lines.append(line)
    sheet.write_text("\n".join(lines), "utf-8")
    result = owner_review.score(sheet)
    assert result["labels_left_empty"] == 0
    assert result["disagreements"] == [
        {"item": "cal-05", "label": "faithful", "agent": False, "owner": True}
    ]
    assert result["overall"]["n"] == result["labels_checked"] - 0
    assert result["overall"]["accuracy"] < 1.0


def test_owner_review_scores_against_the_labels_the_sheet_showed(tmp_path: Path) -> None:
    """The calibration set later takes the owner's label on a disagreement: the recorded
    agreement must still compare the owner with what the agent had labelled."""
    from scripts.llm_judge import owner_review

    sheet = tmp_path / "sheet.md"
    owner_review.write_sheet(sheet)
    lines = []
    for line in sheet.read_text("utf-8").splitlines():
        if line.startswith("| `"):
            cells = line.split("|")
            # Shown agent label: the opposite of the owner's, on every row.
            cells[3], cells[4] = " いいえ ", " はい "
            line = "|".join(cells)
        lines.append(line)
    sheet.write_text("\n".join(lines), "utf-8")
    result = owner_review.score(sheet)
    assert result["labels_left_empty"] == 0
    assert result["overall"]["accuracy"] == 0.0
    assert all(d["agent"] is False and d["owner"] is True for d in result["disagreements"])
