"""Second and third labellers of the judge's calibration set (ADR-133, W186)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness.leak_scan import LeakScanner
from scripts.llm_judge import labellers
from scripts.llm_judge.calibration_more import items as more_items
from tests.support.forms import canary

ITEM = {
    "id": "cal-01",
    "note": "n",
    "question": "What total amount does the repair estimate state?",
    "answer": "Rs 92,400.",
    "sources": [{"label": "S1", "kind": "page", "text": "TOTAL: Rs 92,400"}],
    "labels": {
        "abstained": False,
        "relevant": True,
        "faithful": True,
        "citation_support": {"S1": True},
    },
}


def _setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, items: list[dict]) -> Path:
    calibration = tmp_path / "calibration.json"
    calibration.write_text(json.dumps({"items": items}), "utf-8")
    out = tmp_path / "labellers"
    out.mkdir()
    monkeypatch.setattr(labellers, "CALIBRATION_FILE", calibration)
    monkeypatch.setattr(labellers, "OUT", out)
    monkeypatch.setattr(labellers, "SHEET", out / "disagreements.md")
    monkeypatch.setattr(labellers, "AGAINST_AGENT_SHEET", out / "agreed-vs-agent.md")
    monkeypatch.setattr(labellers, "AGENT_FILE", out / "agent-labels.json")
    monkeypatch.setattr(labellers, "_owner", dict)
    return calibration


def _reply(path: Path, **labels: object) -> None:
    row = {"id": "cal-01", **ITEM["labels"], **labels}
    path.write_text(json.dumps(row) + "\n", "utf-8")


def test_the_new_items_make_100_and_carry_no_clear_value() -> None:
    from app.privacy.scan import holds_clear_value

    new = more_items()
    assert [i["id"] for i in new] == [f"cal-{n:02d}" for n in range(33, 101)]
    scanner = LeakScanner.from_file()
    for item in new:
        parts = [item["question"], item["answer"], *(s["text"] for s in item["sources"])]
        assert not any(holds_clear_value(p) for p in parts), item["id"]
        assert not scanner.scan(json.dumps(item))
        assert set(item["labels"]["citation_support"]) == {s["label"] for s in item["sources"]}


def test_the_prompt_holds_the_judges_rubric_and_no_label(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch, [ITEM])
    text = labellers.prompt(1)
    assert labellers.RELEVANCE_INSTRUCTIONS in text
    assert labellers.GROUNDING_INSTRUCTIONS in text
    shown = text.split("The items (JSON):", 1)[1]
    assert '"labels"' not in shown and '"note"' not in shown


def test_the_prompt_is_refused_when_an_item_holds_a_canary(tmp_path, monkeypatch) -> None:
    leaky = {**ITEM, "answer": f"Call the claimant on {canary('personal.phone')}."}
    _setup(tmp_path, monkeypatch, [leaky])
    with pytest.raises(SystemExit, match="refused"):
        labellers.prompt(1)


def test_disagreements_and_agreement_between_labellers(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch, [ITEM])
    _reply(labellers.OUT / "codex-1.jsonl")
    _reply(labellers.OUT / "antigravity-1.jsonl", faithful=False)
    result = labellers.score()
    assert result["disagreements"] == [
        {"item": "cal-01", "label": "faithful", "codex": True, "antigravity": False, "agent": True}
    ]
    assert result["codex_vs_antigravity"]["overall"]["n"] == 4
    labellers.write_sheet(result["disagreements"])
    assert "## cal-01" in labellers.SHEET.read_text("utf-8")


def test_adopt_order_owner_check_then_owner_decision_then_both_labellers(
    tmp_path, monkeypatch
) -> None:
    calibration = _setup(tmp_path, monkeypatch, [ITEM])
    # Both labellers say abstained true and S1 false; they differ on faithful.
    _reply(labellers.OUT / "codex-1.jsonl", abstained=True, citation_support={"S1": False})
    _reply(
        labellers.OUT / "antigravity-1.jsonl",
        abstained=True,
        faithful=False,
        citation_support={"S1": False},
    )
    labellers.write_sheet(labellers.score()["disagreements"])
    sheet = labellers.SHEET.read_text("utf-8").replace(
        "| はい | いいえ | はい |  |", "| はい | いいえ | はい | いいえ |"
    )
    labellers.SHEET.write_text(sheet, "utf-8")
    # The owner checked this item and said it does not abstain.
    monkeypatch.setattr(labellers, "_owner", lambda: {"cal-01": {"abstained": False}})
    counts = labellers.adopt()
    labels = json.loads(calibration.read_text("utf-8"))["items"][0]["labels"]
    assert labels["abstained"] is False  # the owner's check beats both labellers
    assert labels["faithful"] is False  # the owner's decision where they differ
    # Both labellers say S1 does not support, the agent says it does: the owner decides,
    # and until then the agent's label stays.
    assert labels["citation_support"] == {"S1": True}
    assert counts["owner_checked"] == 1 and counts["owner_decided"] == 1
    assert counts["waiting_owner"] == 1


def test_both_labellers_against_the_agent_go_to_the_owner(tmp_path, monkeypatch) -> None:
    calibration = _setup(tmp_path, monkeypatch, [ITEM])
    _reply(labellers.OUT / "codex-1.jsonl", relevant=False)
    _reply(labellers.OUT / "antigravity-1.jsonl", relevant=False)
    (labellers.OUT / "agreement.json").write_text(json.dumps(labellers.score()), "utf-8")
    found = labellers.agreed_against_agent(
        labellers.read_replies("codex"), labellers.read_replies("antigravity")
    )
    assert found == [
        {"item": "cal-01", "label": "relevant", "codex": False, "antigravity": False, "agent": True}
    ]
    labellers.write_sheet(found, labellers.AGAINST_AGENT_SHEET, labellers.AGAINST_AGENT_HEADER)
    filled = labellers.AGAINST_AGENT_SHEET.read_text("utf-8").replace(
        "| いいえ | いいえ | はい |  |", "| いいえ | いいえ | はい | いいえ |"
    )
    labellers.AGAINST_AGENT_SHEET.write_text(filled, "utf-8")
    counts = labellers.adopt()
    assert json.loads(calibration.read_text("utf-8"))["items"][0]["labels"]["relevant"] is False
    assert counts["owner_decided"] == 1 and counts["waiting_owner"] == 0
    assert labellers.owner_sided() == {
        "decided": 1,
        "matches_codex": 1,
        "matches_antigravity": 1,
        "matches_agent": 0,
    }


def test_score_keeps_a_sheet_the_owner_filled_in(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch, [ITEM])
    _reply(labellers.OUT / "codex-1.jsonl")
    _reply(labellers.OUT / "antigravity-1.jsonl", faithful=False)
    labellers.write_sheet(labellers.score()["disagreements"])
    filled = labellers.SHEET.read_text("utf-8").replace(
        "| はい | いいえ | はい |  |", "| はい | いいえ | はい | いいえ |"
    )
    labellers.SHEET.write_text(filled, "utf-8")
    labellers.main(["--score"])
    assert labellers.SHEET.read_text("utf-8") == filled
