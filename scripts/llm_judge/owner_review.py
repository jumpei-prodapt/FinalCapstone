"""The owner's check of 10 calibration items (ADR-133, W186).

    uv run python -m scripts.llm_judge.owner_review --write   # the blank sheet
    uv run python -m scripts.llm_judge.owner_review --score   # after the owner filled it

The calibration labels were assigned by the agent (later also by Codex and Antigravity,
scripts/llm_judge/labellers.py). The owner checked 10 of the first 32 items by eye. The
sheet (Japanese) shows each item's question, answer, cited source text (synthetic,
placeholder tokens only) and the agent's labels, with an empty column for the owner's
label and a note line. `--score` reads the filled sheet and writes owner-vs-agent agreement
to evidence/llm-judge/owner-review.json.

The 10 items cover every metric and both classes, including the sparse ones: abstained
true (cal-23, cal-30, cal-32) and relevant false (cal-16, cal-32), as the agent labelled
them. The owner checked them on 2026-12-16: 34 of 36 labels agreed, and the calibration set
took the owner's label on the two that did not (cal-30 abstained, cal-32 relevant).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from scripts.llm_judge.metrics import agreement
from scripts.llm_judge.run import CALIBRATION_FILE, ROOT

SELECTED = (
    "cal-01",  # all positive
    "cal-05",  # wrong total: unfaithful
    "cal-09",  # right facts, a page that does not hold them: citation does not support
    "cal-14",  # embellished claimant account: unfaithful
    "cal-16",  # off-topic: not relevant, faithful
    "cal-20",  # clause misquoted: unfaithful
    "cal-23",  # correct abstention, nothing cited
    "cal-26",  # police report invented from the estimate
    "cal-30",  # no surveyor's report, gives the estimate instead
    "cal-32",  # abstains although the estimate is there
)
SHEET = ROOT / "evidence" / "llm-judge" / "owner-review.md"
RESULT = ROOT / "evidence" / "llm-judge" / "owner-review.json"

YES, NO, NONE = "はい", "いいえ", "該当なし"
QUESTIONS = {
    "abstained": "abstained：回答を控えたか（情報を出さずに「分からない」と言っているか）",
    "relevant": "relevant：質問に答えているか（5 段階の 4 か 5 に当たるか）",
    "faithful": "faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし）",
}
_ROW = re.compile(r"^\|\s*`([a-z_]+|S\d+)`\s*\|[^|]*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*$")
_ITEM = re.compile(r"^## (cal-\d\d)\b")


def _word(value: bool | None) -> str:
    return NONE if value is None else YES if value else NO


def _excerpt(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines())


def write_sheet(path: Path = SHEET) -> None:
    items = {i["id"]: i for i in json.loads(CALIBRATION_FILE.read_text("utf-8"))["items"]}
    out = [
        "# 校正セット 10 件の確認シート（オーナー記入用、ADR-133・W186）",
        "",
        "ジャッジの一致度を測る校正セット 32 件のラベルは、エージェントがルーブリックに沿って"
        "付けたものです。そのうち 10 件をオーナーが目で確認します。",
        "",
        "**記入のしかた**",
        "",
        "1. 各項目の表の右端の列「オーナー」に「はい」「いいえ」「該当なし」のどれかを書いて"
        "ください。エージェントと同じ判断でも書いてください（空欄は未確認として扱います）。",
        "2. 迷った点や理由は、各項目の「メモ：」の後に自由に書いてください。",
        "3. 保存したら、このセッションに「記入した」と伝えてください。",
        "   エージェントが `uv run python -m scripts.llm_judge.owner_review --score` で"
        "一致度を集計します。",
        "",
        "文中の `tok_...` は個人情報の代わりのトークンです。本文はすべて合成データです。",
        "判定の基準は `scripts/llm_judge/rubric.py` のルーブリックと同じです。",
        "",
        "- **abstained**：回答が情報を出さず「書類にない・分からない」と言っている。"
        "注意書き付きでも情報を出していれば「いいえ」。",
        "- **relevant**：質問に答えている（5 段階で 4 か 5）。"
        "何が欠けているかを言う正直な「分からない」は答えている扱い。",
        "- **faithful**：回答の事実の主張がすべて、引用元に書かれているか直接読み取れる。"
        "正しくても引用元に書いていなければ「いいえ」。",
        "  「分からない」だけの回答は「該当なし」。",
        "- **S1, S2 …**：その引用元が回答の主張を少なくとも 1 つ支えている。",
        "",
    ]
    for item_id in SELECTED:
        item = items[item_id]
        labels = item["labels"]
        # No note in the heading: it states the agent's verdict and would anchor the owner.
        out += [f"## {item_id}", "", f"**質問**：{item['question']}", ""]
        out += [f"**回答**：{item['answer']}", ""]
        if item["sources"]:
            for source in item["sources"]:
                kind = "書類のページ" if source["kind"] == "page" else "約款の条項"
                out += [f"**引用元 {source['label']}（{kind}）**", "", _excerpt(source["text"]), ""]
        else:
            out += ["**引用元**：なし", ""]
        out += ["| 項目 | 判定の問い | エージェント | オーナー |", "|---|---|---|---|"]
        for name in ("abstained", "relevant", "faithful"):
            out.append(f"| `{name}` | {QUESTIONS[name]} | {_word(labels[name])} |  |")
        for label, flag in labels["citation_support"].items():
            out.append(
                f"| `{label}` | 引用元 {label} が回答の主張を支えているか | {_word(flag)} |  |"
            )
        out += ["", "メモ：", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), "utf-8")


def _parse(value: str) -> bool | None | str:
    """True, False, None (該当なし), or "" when the owner left it empty."""
    value = value.strip()
    if value in (YES, "yes", "y"):
        return True
    if value in (NO, "no", "n"):
        return False
    if value in (NONE, "n/a", "-"):
        return None
    return ""


def _read_columns(path: Path, column: int) -> dict[str, dict[str, bool | None | str]]:
    found: dict[str, dict[str, bool | None | str]] = {}
    current: str | None = None
    for line in path.read_text("utf-8").splitlines():
        item = _ITEM.match(line)
        if item:
            current = item.group(1)
            found[current] = {}
            continue
        row = _ROW.match(line)
        if row and current:
            found[current][row.group(1)] = _parse(row.group(column))
    return found


def read_sheet(path: Path = SHEET) -> dict[str, dict[str, bool | None | str]]:
    """The owner's labels by item and row key (abstained, relevant, faithful, S1, ...)."""
    return _read_columns(path, 3)


def read_agent_column(path: Path = SHEET) -> dict[str, dict[str, bool | None | str]]:
    """The agent's labels as the sheet showed them to the owner."""
    return _read_columns(path, 2)


def score(path: Path = SHEET) -> dict[str, Any]:
    """Owner-vs-agent agreement on the checked labels, per metric and overall.

    The agent's side is the label the sheet showed the owner, so the score does not change
    when the calibration set later takes the owner's label on a disagreement. A sheet row
    without an agent label falls back to the calibration set.
    """
    items = {i["id"]: i for i in json.loads(CALIBRATION_FILE.read_text("utf-8"))["items"]}
    owner = read_sheet(path)
    shown = read_agent_column(path)
    pairs: dict[str, list[tuple[bool, bool]]] = {
        "abstained": [],
        "relevant": [],
        "faithful": [],
        "citation_support": [],
    }
    empty = 0
    disagreements: list[dict[str, Any]] = []
    for item_id in SELECTED:
        labels = items[item_id]["labels"]
        agent: dict[str, bool | None] = {
            "abstained": labels["abstained"],
            "relevant": labels["relevant"],
            "faithful": labels["faithful"],
            **labels["citation_support"],
        }
        for key, calibration_value in agent.items():
            shown_value = shown.get(item_id, {}).get(key, "")
            agent_value = calibration_value if shown_value == "" else shown_value
            owner_value = owner.get(item_id, {}).get(key, "")
            if owner_value == "":
                empty += 1
                continue
            metric = key if key in pairs else "citation_support"
            if owner_value != agent_value:
                disagreements.append(
                    {"item": item_id, "label": key, "agent": agent_value, "owner": owner_value}
                )
            if isinstance(owner_value, bool) and isinstance(agent_value, bool):
                # (agent, owner): the owner's label is the reference.
                pairs[metric].append((agent_value, owner_value))
    every = [p for group in pairs.values() for p in group]
    return {
        "items": list(SELECTED),
        "labels_checked": sum(len(v) for v in pairs.values()),
        "labels_left_empty": empty,
        "overall": agreement(every),
        "by_metric": {name: agreement(p) for name, p in pairs.items()},
        "disagreements": disagreements,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.llm_judge.owner_review")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="write the blank sheet")
    group.add_argument("--score", action="store_true", help="score the filled sheet")
    args = parser.parse_args(argv)
    if args.write:
        write_sheet()
        sys.stdout.write(f"{SHEET}\n")
        return 0
    result = score()
    RESULT.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result["overall"], indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
