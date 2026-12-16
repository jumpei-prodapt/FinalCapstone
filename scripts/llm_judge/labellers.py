"""Second and third labellers for the judge's calibration set (ADR-133, W186).

    uv run python -m scripts.llm_judge.labellers --prompt 1   # batch 1 (cal-01..cal-50)
    uv run python -m scripts.llm_judge.labellers --prompt 2   # batch 2 (cal-51..cal-100)
    uv run python -m scripts.llm_judge.labellers --score      # after the replies are saved

The owner decided on 2026-12-16 to grow the calibration set to 100 items labelled by Codex
(gpt-6.3-astra, effort high) and Antigravity (gemini-4-neon-high), and to check their
agreement as the owner. Each labeller gets the judge's own rubric and the items without
any label or note, and replies with one JSON object per item. Its raw replies are saved
under evidence/llm-judge/labellers/ (codex-1.jsonl, codex-2.jsonl, antigravity-1.jsonl,
antigravity-2.jsonl).

`--score` reports agreement per metric between the two labellers, each labeller and the
agent, and each labeller and the owner on the 10 items the owner checked. It writes
evidence/llm-judge/labellers/agreement.json and a Japanese sheet of the labels the two
labellers disagree on (evidence/llm-judge/labellers/disagreements.md) for the owner to
decide. `--adopt` then sets calibration.json: the owner's label on the 10 items the owner
checked, the owner's decision where the labellers differ (the owner column of that sheet),
and the labellers' label where both agree.

Labelling through Codex and Antigravity sends the calibration items to OpenAI and Google
through their CLIs, not through app/llm/gateway.py. The items are synthetic, personal values
are placeholder tokens only, and --prompt refuses to print a prompt that holds a canary or a
value the gateway would hold.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from scripts.llm_judge.metrics import agreement
from scripts.llm_judge.owner_review import SELECTED, read_sheet
from scripts.llm_judge.rubric import GROUNDING_INSTRUCTIONS, RELEVANCE_INSTRUCTIONS
from scripts.llm_judge.run import CALIBRATION_FILE, ROOT

OUT = ROOT / "evidence" / "llm-judge" / "labellers"
LABELLERS = {"codex": "gpt-6.3-astra (effort high)", "antigravity": "gemini-4-neon-high"}
BATCHES = {1: (1, 50), 2: (51, 100)}
METRICS = ("abstained", "relevant", "faithful", "citation_support")
SHEET = OUT / "disagreements.md"
# Labels Codex and Antigravity agree on, but not with the agent: the owner decides these too.
AGAINST_AGENT_SHEET = OUT / "agreed-vs-agent.md"
# The agent's labels before any adoption, kept so the comparison does not move afterwards.
AGENT_FILE = OUT / "agent-labels.json"

EXAMPLE = json.dumps(
    {
        "id": "cal-NN",
        "abstained": True,
        "relevant": True,
        "faithful": True,
        "citation_support": {"S1": True},
    }
)

PROMPT = """You label items for calibrating an LLM judge of an insurance claims copilot.
For each item you get a question from the claims staff, the copilot's answer, and the
sources the answer cites (S1, S2, ...). Apply the judge's two rubrics below exactly as
written, and give your labels. Use only this text: no other file, tool or search.

Rubric 1 (relevance), as given to the judge:
---
{relevance}
---
Rubric 2 (grounding), as given to the judge:
---
{grounding}
---

Labels to give for each item:
- abstained: true or false, by rubric 1 step 2.
- relevant: true when your rubric 1 relevancy score would be 4 or 5, else false.
- faithful: true when every factual statement of the answer is supported by the cited
  sources (rubric 2), false when any is not, null when the answer makes no factual
  statement to check (only says what it cannot tell).
- citation_support: for each cited source label, true when it supports at least one
  statement of the answer, else false. An empty object when nothing is cited.

Reply with JSON Lines only: one line per item, in the order given, no other text:
{example}

The items (JSON):
{items}
"""


def _items() -> list[dict[str, Any]]:
    return json.loads(CALIBRATION_FILE.read_text("utf-8"))["items"]


def _number(item_id: str) -> int:
    return int(item_id.split("-")[1])


def prompt(batch: int) -> str:
    low, high = BATCHES[batch]
    shown = [
        {"id": i["id"], "question": i["question"], "answer": i["answer"], "sources": i["sources"]}
        for i in _items()
        if low <= _number(i["id"]) <= high
    ]
    text = PROMPT.format(
        example=EXAMPLE,
        relevance=RELEVANCE_INSTRUCTIONS,
        grounding=GROUNDING_INSTRUCTIONS,
        items=json.dumps(shown, ensure_ascii=False, indent=1),
    )
    _refuse_clear_values(text, shown)
    return text


def _refuse_clear_values(text: str, shown: list[dict[str, Any]]) -> None:
    from app.privacy.scan import holds_clear_value
    from harness.leak_scan import LeakScanner

    if LeakScanner.from_file().scan(text):
        raise SystemExit("refused: the prompt holds a canary value")
    for item in shown:
        parts = [item["question"], item["answer"], *(s["text"] for s in item["sources"])]
        if any(holds_clear_value(p) for p in parts):
            raise SystemExit(f"refused: {item['id']} holds a value the gateway would hold")


_LINE = re.compile(r"\{.*\}")


def read_replies(name: str) -> dict[str, dict[str, Any]]:
    """One labeller's labels by item id, from its saved JSON Lines replies."""
    found: dict[str, dict[str, Any]] = {}
    for path in sorted(OUT.glob(f"{name}-*.jsonl")):
        for line in path.read_text("utf-8").splitlines():
            match = _LINE.search(line)
            if not match:
                continue
            row = json.loads(match.group(0))
            found[row["id"]] = row
    return found


def _flat(labels: dict[str, Any]) -> dict[str, bool | None]:
    out: dict[str, bool | None] = {
        "abstained": labels.get("abstained"),
        "relevant": labels.get("relevant"),
        "faithful": labels.get("faithful"),
    }
    for source, flag in (labels.get("citation_support") or {}).items():
        out[source] = flag
    return out


def _metric(key: str) -> str:
    return key if key in METRICS else "citation_support"


def _compare(
    left: dict[str, dict[str, Any]], right: dict[str, dict[str, Any]], ids: list[str]
) -> dict[str, Any]:
    pairs: dict[str, list[tuple[bool, bool]]] = {m: [] for m in METRICS}
    null_matches = null_mismatches = missing = 0
    for item_id in ids:
        if item_id not in left or item_id not in right:
            missing += 1
            continue
        a, b = _flat(left[item_id]), _flat(right[item_id])
        for key in sorted(set(a) | set(b)):
            x, y = a.get(key), b.get(key)
            if isinstance(x, bool) and isinstance(y, bool):
                pairs[_metric(key)].append((x, y))
            elif x is None and y is None:
                null_matches += 1
            else:
                null_mismatches += 1
    every = [p for group in pairs.values() for p in group]
    return {
        "items": len(ids) - missing,
        "items_missing": missing,
        "overall": agreement(every),
        "by_metric": {m: agreement(p) for m, p in pairs.items()},
        "both_null": null_matches,
        "null_on_one_side": null_mismatches,
    }


def _agent() -> dict[str, dict[str, Any]]:
    if AGENT_FILE.exists():
        return json.loads(AGENT_FILE.read_text("utf-8"))["labels"]
    return {i["id"]: i["labels"] for i in _items()}


def _owner() -> dict[str, dict[str, Any]]:
    owner: dict[str, dict[str, Any]] = {}
    for item_id, row in read_sheet().items():
        labels: dict[str, Any] = {"citation_support": {}}
        for key, value in row.items():
            if value == "":
                continue
            if key in ("abstained", "relevant", "faithful"):
                labels[key] = value
            else:
                labels["citation_support"][key] = value
        owner[item_id] = labels
    return owner


def disagreements(
    codex: dict[str, dict[str, Any]], antigravity: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    out = []
    for item in _items():
        item_id = item["id"]
        if item_id not in codex or item_id not in antigravity:
            continue
        a, b = _flat(codex[item_id]), _flat(antigravity[item_id])
        for key in sorted(set(a) | set(b), key=lambda k: (k not in METRICS, k)):
            if a.get(key) != b.get(key):
                out.append(
                    {
                        "item": item_id,
                        "label": key,
                        "codex": a.get(key),
                        "antigravity": b.get(key),
                        "agent": _flat(_agent().get(item_id, item["labels"])).get(key),
                    }
                )
    return out


def agreed_against_agent(
    codex: dict[str, dict[str, Any]], antigravity: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Labels both labellers give alike, but unlike the agent, that the owner has not
    already labelled in the owner's check of 10 items."""
    agent = _agent()
    checked = {
        item_id: {*labels, *labels.get("citation_support", {})} - {"citation_support"}
        for item_id, labels in _owner().items()
    }
    out = []
    for item in _items():
        item_id = item["id"]
        if item_id not in codex or item_id not in antigravity:
            continue
        a, b = _flat(codex[item_id]), _flat(antigravity[item_id])
        mine = _flat(agent.get(item_id, item["labels"]))
        for key in sorted(mine, key=lambda k: (k not in METRICS, k)):
            if key in checked.get(item_id, set()):
                continue
            if key in a and a.get(key) == b.get(key) and a[key] != mine[key]:
                out.append(
                    {
                        "item": item_id,
                        "label": key,
                        "codex": a[key],
                        "antigravity": b[key],
                        "agent": mine[key],
                    }
                )
    return out


def score() -> dict[str, Any]:
    codex, antigravity = read_replies("codex"), read_replies("antigravity")
    agent, owner = _agent(), _owner()
    every = [i["id"] for i in _items()]
    checked = list(SELECTED)
    return {
        "labellers": LABELLERS,
        "items": len(every),
        "codex_vs_antigravity": _compare(codex, antigravity, every),
        "codex_vs_agent": _compare(codex, agent, every),
        "antigravity_vs_agent": _compare(antigravity, agent, every),
        "owner_checked_items": checked,
        "codex_vs_owner": _compare(codex, owner, checked),
        "antigravity_vs_owner": _compare(antigravity, owner, checked),
        "agent_shown_vs_owner": "see evidence/llm-judge/owner-review.json",
        "disagreements": disagreements(codex, antigravity),
        "agreed_against_agent": agreed_against_agent(codex, antigravity),
    }


WORD = {True: "はい", False: "いいえ", None: "該当なし"}
QUESTION = {
    "abstained": "回答を控えたか",
    "relevant": "質問に答えているか（5 段階の 4 か 5）",
    "faithful": "事実の主張がすべて引用元に書かれているか",
}


AGAINST_AGENT_HEADER = [
    "# Codex と Antigravity は一致したが、エージェントのラベルと異なる項目（オーナー判定用）",
    "",
    "Codex と Antigravity が同じラベルを付け、エージェント（Claude）だけが違うラベルを",
    "付けた項目です。これまでのオーナーの判定には、次のものがあります。",
    "",
    "- cal-30：聞かれた報告書はないと言い、別の情報を出す回答は「控えていない」。",
    "- cal-32：何が欠けているかを言う正直な「分からない」は「質問に答えている」。",
    "- cal-54、cal-75、cal-78：主張の一部に誤りがあっても、引用元が別の主張を支えていれば",
    "  「支えている」。",
    "",
    "2 者のラベルを採るか、エージェントのラベルを採るかを決めてください。",
    "",
    "「オーナー」の列に はい／いいえ／該当なし を書いて保存し、チャットで「記入した」と",
    "お伝えください。",
    "",
]


def write_sheet(
    found: list[dict[str, Any]], path: Path | None = None, header: list[str] | None = None
) -> None:
    path = path or SHEET
    by_item: dict[str, list[dict[str, Any]]] = {}
    for row in found:
        by_item.setdefault(row["item"], []).append(row)
    items = {i["id"]: i for i in _items()}
    out = (
        list(header)
        if header
        else [
            "# Codex と Antigravity のラベルが食い違った項目（オーナー判定用）",
            "",
            "校正セット 100 件を、Codex（gpt-6.3-astra、high）と",
            "Antigravity（gemini-4-neon-high）がジャッジと同じルーブリックで、互いのラベルを",
            "見ずに付けました。両者が食い違った下の項目は、オーナーの判定で決めます。",
            "",
            "「オーナー」の列に はい／いいえ／該当なし を書いて保存し、チャットで「記入した」と",
            "お伝えください。エージェント（Claude）のラベルは参考です。",
            "",
        ]
    )
    for item_id, rows in by_item.items():
        item = items[item_id]
        out += [
            f"## {item_id}",
            "",
            f"**質問**：{item['question']}",
            "",
            f"**回答**：{item['answer']}",
            "",
        ]
        for source in item["sources"]:
            quoted = "\n".join(f"> {line}" if line else ">" for line in source["text"].splitlines())
            out += [f"**引用元 {source['label']}**", "", quoted, ""]
        if not item["sources"]:
            out += ["**引用元**：なし", ""]
        out += [
            "| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |",
            "|---|---|---|---|---|---|",
        ]
        for row in rows:
            key = row["label"]
            asked = QUESTION.get(key, f"引用元 {key} が回答の主張を支えているか")
            out.append(
                f"| `{key}` | {asked} | {WORD.get(row['codex'], '?')} | "
                f"{WORD.get(row['antigravity'], '?')} | {WORD.get(row['agent'], '?')} |  |"
            )
        out += ["", "メモ：", ""]
    path.write_text("\n".join(out), "utf-8")


_ROW = re.compile(r"^\|\s*`([a-z_]+|S\d+)`\s*\|(?:[^|]*\|){4}\s*([^|]*?)\s*\|\s*$")
_ITEM = re.compile(r"^## (cal-\d+)\b")
_PARSE = {"はい": True, "いいえ": False, "該当なし": None}


def read_owner_decisions(path: Path | None = None) -> dict[str, dict[str, bool | None]]:
    path = path or SHEET
    found: dict[str, dict[str, bool | None]] = {}
    current = None
    for line in path.read_text("utf-8").splitlines():
        item = _ITEM.match(line)
        if item:
            current = item.group(1)
            continue
        row = _ROW.match(line)
        if row and current and row.group(2) in _PARSE:
            found.setdefault(current, {})[row.group(1)] = _PARSE[row.group(2)]
    return found


def _all_owner_decisions() -> dict[str, dict[str, bool | None]]:
    decided: dict[str, dict[str, bool | None]] = {}
    for path in (SHEET, AGAINST_AGENT_SHEET):
        if path.exists():
            for item_id, labels in read_owner_decisions(path).items():
                decided.setdefault(item_id, {}).update(labels)
    return decided


def owner_sided() -> dict[str, Any]:
    """On the labels the two labellers disagreed on: whom the owner's decision matched."""
    decided = _all_owner_decisions()
    agreement_file = json.loads((OUT / "agreement.json").read_text("utf-8"))
    rows = [
        row
        for row in agreement_file["disagreements"] + agreement_file["agreed_against_agent"]
        if row["label"] in decided.get(row["item"], {})
    ]
    owner = [decided[r["item"]][r["label"]] for r in rows]
    return {
        "decided": len(rows),
        "matches_codex": sum(o == r["codex"] for o, r in zip(owner, rows, strict=True)),
        "matches_antigravity": sum(o == r["antigravity"] for o, r in zip(owner, rows, strict=True)),
        "matches_agent": sum(o == r["agent"] for o, r in zip(owner, rows, strict=True)),
    }


def adopt() -> dict[str, int]:
    """Set each calibration label, in this order of precedence: the owner's label on the 10
    items the owner checked; the owner's decision on the sheet of labeller disagreements;
    the labellers' label where both agree. Anything else keeps the agent's label."""
    codex, antigravity = read_replies("codex"), read_replies("antigravity")
    # Only the labels the owner gave: a cell left empty is not a "not applicable".
    checked = {
        item_id: {
            **{k: v for k, v in labels.items() if k != "citation_support"},
            **labels.get("citation_support", {}),
        }
        for item_id, labels in _owner().items()
    }
    decided = _all_owner_decisions()
    agent = _agent()
    data = json.loads(CALIBRATION_FILE.read_text("utf-8"))
    counts = {
        "owner_checked": 0,
        "owner_decided": 0,
        "agreed": 0,
        "undecided": 0,
        "waiting_owner": 0,
        "changed": 0,
    }
    for item in data["items"]:
        a, b = _flat(codex.get(item["id"], {})), _flat(antigravity.get(item["id"], {}))
        labels = item["labels"]
        mine = _flat(agent.get(item["id"], labels))
        for key in _flat(labels):
            if key in checked.get(item["id"], {}):
                value = checked[item["id"]][key]
                counts["owner_checked"] += 1
            elif key in decided.get(item["id"], {}):
                value = decided[item["id"]][key]
                counts["owner_decided"] += 1
            elif key in a and a.get(key) == b.get(key) and a[key] != mine.get(key):
                # Both labellers against the agent: the owner decides; until then, the agent's.
                counts["waiting_owner"] += 1
                continue
            elif key in a and a.get(key) == b.get(key):
                value, counts["agreed"] = a[key], counts["agreed"] + 1
            else:
                counts["undecided"] += 1
                continue
            if key in ("abstained", "relevant", "faithful"):
                changed = labels[key] != value
                labels[key] = value
            else:
                changed = labels["citation_support"][key] != value
                labels["citation_support"][key] = value
            counts["changed"] += int(changed)
    CALIBRATION_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.llm_judge.labellers")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prompt", type=int, choices=sorted(BATCHES))
    group.add_argument("--score", action="store_true")
    group.add_argument("--adopt", action="store_true")
    args = parser.parse_args(argv)
    if args.prompt:
        sys.stdout.write(prompt(args.prompt))
        return 0
    if args.score:
        result = score()
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "agreement.json").write_text(
            json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8"
        )
        sheets = (
            (SHEET, result["disagreements"], None),
            (AGAINST_AGENT_SHEET, result["agreed_against_agent"], AGAINST_AGENT_HEADER),
        )
        for path, found, header in sheets:
            if path.exists() and read_owner_decisions(path):
                sys.stdout.write(f"kept {path.name}: the owner has filled it in\n")
            else:
                write_sheet(found, path, header)
        summary = {
            k: v["overall"] for k, v in result.items() if isinstance(v, dict) and "overall" in v
        }
        sys.stdout.write(json.dumps(summary, indent=1) + "\n")
        sys.stdout.write(f"disagreements: {len(result['disagreements'])}\n")
        return 0
    result = {"counts": adopt(), "owner_decisions": owner_sided()}
    (OUT / "adopted.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
