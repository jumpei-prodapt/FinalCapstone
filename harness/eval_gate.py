"""AI quality gate: golden-set metrics against eval/thresholds.yaml.

Fail-closed: the gate fails when a task has fewer cases than the minimum (an empty set
never passes), when a metric is below its threshold, or when the metric computation is
not available yet.

Usage: python -m harness.eval_gate
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CASES_FILE = ROOT / "eval" / "cases.json"
THRESHOLDS_FILE = ROOT / "eval" / "thresholds.yaml"


@dataclass
class GateResult:
    passed: bool
    messages: list[str] = field(default_factory=list)


def load_cases(path: Path = CASES_FILE) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["cases"]
    return cases


def load_thresholds(path: Path = THRESHOLDS_FILE) -> dict[str, Any]:
    thresholds: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return thresholds


def evaluate(cases: list[dict[str, Any]], thresholds: dict[str, Any]) -> GateResult:
    messages: list[str] = []
    counts = Counter(str(case.get("task", "")) for case in cases)
    short = False
    for task, minimum in thresholds["min_cases"].items():
        have = counts.get(task, 0)
        if have < int(minimum):
            short = True
            messages.append(f"{task}: {have} case(s), minimum {minimum}")
    if short:
        messages.append("FAIL: not enough evaluation cases (an empty or small set never passes)")
        return GateResult(False, messages)
    # Metric computation arrives with the LLM gateway and extraction (slice 2).
    messages.append("FAIL: metric computation is not implemented yet")
    return GateResult(False, messages)


def main() -> int:
    result = evaluate(load_cases(), load_thresholds())
    for line in result.messages:
        print(f"eval-gate: {line}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
