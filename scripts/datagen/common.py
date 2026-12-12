"""Shared helpers. Sensitive values come only from eval/canaries.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CANARY_FILE = ROOT / "eval" / "canaries.json"


def load_canaries() -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for item in json.loads(CANARY_FILE.read_text(encoding="utf-8"))["canaries"]:
        values.setdefault(item["data_class"], []).append(item["value"])
    return values


def write_text(out: Path, name: str, text: str) -> None:
    path = out / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def write_json(out: Path, name: str, data: Any) -> None:
    write_text(out, name, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
