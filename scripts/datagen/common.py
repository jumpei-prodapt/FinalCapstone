"""Shared helpers. Sensitive values come only from eval/canaries.json."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CANARY_FILE = ROOT / "eval" / "canaries.json"


def load_canaries() -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for item in json.loads(CANARY_FILE.read_text(encoding="utf-8"))["canaries"]:
        values.setdefault(item["data_class"], []).append(item["value"])
    return values


PLACEHOLDER = re.compile(r"\{\{([a-z]+\.[a-z]+)(?:#([0-9]+))?\}\}")


def fill(text: str, canaries: dict[str, list[str]]) -> str | None:
    """Replace {{class}} (the first canary of the class) and {{class#N}} (the N-th) with the
    canary values; None when one of them has no canary yet (wording_claims.POLICIES)."""
    missing = False

    def value(match: re.Match[str]) -> str:
        nonlocal missing
        values = canaries.get(match.group(1), [])
        n = int(match.group(2) or 1)
        if not 1 <= n <= len(values):
            missing = True
            return match.group(0)
        return values[n - 1]

    filled = PLACEHOLDER.sub(value, text)
    return None if missing else filled


def write_text(out: Path, name: str, text: str) -> None:
    path = out / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def write_json(out: Path, name: str, data: Any) -> None:
    write_text(out, name, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
