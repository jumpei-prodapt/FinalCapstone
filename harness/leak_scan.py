"""Find known sensitive test values (canaries) in text from any sink.

Sinks: LLM prompts and responses, embedding inputs and vector payloads, logs, traces,
audit details and error messages. A hit reports the data class and where it was found,
never the value itself.

Matching is deliberately loose so that reformatting does not hide a leak: case and
Unicode width are folded, separators are ignored ("TN 09 CA 4321" == "tn09ca4321"),
and phone and account numbers are also matched by their digits.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

CANARY_FILE = Path(__file__).resolve().parent.parent / "eval" / "canaries.json"

_DIGIT_CLASSES = {"personal.phone", "financial.account"}
_MIN_COMPACT_LEN = 6


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _compact(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", _fold(text))


@dataclass(frozen=True)
class Canary:
    data_class: str
    value: str


@dataclass(frozen=True)
class Hit:
    data_class: str
    match_kind: str
    where: str

    def __str__(self) -> str:
        return f"{self.where}: {self.data_class} ({self.match_kind} match)"


def load_canaries(path: Path = CANARY_FILE) -> list[Canary]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    canaries = [Canary(item["data_class"], item["value"]) for item in raw["canaries"]]
    if not canaries:
        raise ValueError(f"{path} has no canaries; an empty list would make every scan pass")
    required = raw.get("required_data_classes")
    if not isinstance(required, list) or not required:
        raise ValueError(f"{path} lists no required_data_classes, so coverage cannot be checked")
    missing = sorted(set(required) - {canary.data_class for canary in canaries})
    if missing:
        # A class without a canary is a class no leak test can catch (names only, no values).
        raise ValueError(f"{path} has no canary for: {', '.join(missing)}")
    return canaries


class LeakScanner:
    def __init__(self, canaries: Iterable[Canary]) -> None:
        self._folded: list[tuple[Canary, str]] = []
        self._compact: list[tuple[Canary, str, str]] = []
        for canary in canaries:
            self._folded.append((canary, _fold(canary.value)))
            compact = _compact(canary.value)
            if len(compact) >= _MIN_COMPACT_LEN:
                self._compact.append((canary, "compact", compact))
            if canary.data_class in _DIGIT_CLASSES:
                digits = re.sub(r"\D", "", canary.value)
                if canary.data_class == "personal.phone":
                    digits = digits[-10:]
                self._compact.append((canary, "digits", digits))
        if not self._folded:
            raise ValueError("LeakScanner needs at least one canary")

    @classmethod
    def from_file(cls, path: Path = CANARY_FILE) -> LeakScanner:
        return cls(load_canaries(path))

    def scan(self, text: str, where: str = "text") -> list[Hit]:
        folded = _fold(text)
        compact = _compact(text)
        hits: dict[str, Hit] = {}
        for canary, needle in self._folded:
            if needle in folded:
                hits.setdefault(canary.data_class, Hit(canary.data_class, "exact", where))
        for canary, kind, needle in self._compact:
            if needle in compact:
                hits.setdefault(canary.data_class, Hit(canary.data_class, kind, where))
        return list(hits.values())

    def scan_many(self, items: Iterable[tuple[str, str]]) -> list[Hit]:
        """Scan (where, text) pairs and return every hit."""
        found: list[Hit] = []
        for where, text in items:
            found.extend(self.scan(text, where))
        return found
