"""The canary tripwire behind the recognisers (ADR-003, ADR-038).

Canaries are planted values that must never reach a model. The recognisers find kinds of
values; the tripwire finds these exact values in any spacing, case or width, so a planted
value is stopped even where a rule has a gap. It is a second line, not recall: a real
value that is not a canary passes the tripwire.

Where the canaries come from (ADR-038):
- `LLM_TRIPWIRE_FILE` names a JSON file `{"canaries": [{"data_class", "value"}]}`. In
  production it holds the deployment's own planted values (honeytokens), never real data.
  A named file that is missing, unreadable or empty stops the app from starting.
- Without it, the repository's test canaries (`eval/canaries.json`) are used when the file
  exists: development, tests and the evaluation.
- Neither: the tripwire is off and `llm.tripwire_off` is logged once per app.

Only this package reads the canary file (tests/leakage guard). Matches report the data
class only, never the value.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.observability import log_event
from app.privacy.scan import visible_text

ENV_VAR = "LLM_TRIPWIRE_FILE"
REPOSITORY_CANARIES = Path(__file__).resolve().parents[2] / "eval" / "canaries.json"
_MIN_COMPACT = 6
_DIGIT_CLASSES = frozenset({"personal.phone", "financial.account"})


class TripwireConfigError(RuntimeError):
    """The configured tripwire file cannot be used. Carries no value."""


def _fold(text: str) -> str:
    return visible_text(text).casefold()


def _compact(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", _fold(text))


@dataclass(frozen=True)
class _Planted:
    data_class: str
    folded: str = field(repr=False)
    compact: str = field(repr=False)
    digits: str = field(repr=False)


class Tripwire:
    """Exact planted values, matched loosely: case and width folded, separators ignored,
    phone and account numbers also by their digits."""

    def __init__(self, canaries: list[tuple[str, str]]) -> None:
        planted: list[_Planted] = []
        for data_class, value in canaries:
            digits = ""
            if data_class in _DIGIT_CLASSES:
                digits = re.sub(r"[^0-9]", "", _fold(value))  # the same view as the text
                if data_class == "personal.phone":
                    digits = digits[-10:]
            compact = _compact(value)
            planted.append(
                _Planted(
                    data_class,
                    _fold(value),
                    compact if len(compact) >= _MIN_COMPACT else "",
                    digits if len(digits) >= _MIN_COMPACT else "",
                )
            )
        self._planted = tuple(planted)

    def __repr__(self) -> str:
        return f"Tripwire({len(self._planted)} canaries)"

    @property
    def active(self) -> bool:
        return bool(self._planted)

    def classes_in(self, text: str) -> list[str]:
        """The data classes of planted values found in text, sorted (empty when none)."""
        if not self._planted:
            return []
        folded = _fold(text)
        compact = re.sub(r"[^0-9a-z]", "", folded)
        digits = re.sub(r"[^0-9]", "", folded)
        found = {
            p.data_class
            for p in self._planted
            if (p.folded and p.folded in folded)
            or (p.compact and p.compact in compact)
            or (p.digits and p.digits in digits)
        }
        return sorted(found)

    @classmethod
    def off(cls) -> Tripwire:
        return cls([])

    @classmethod
    def from_file(cls, path: Path) -> Tripwire:
        canaries: list[tuple[object, object]] | None = None
        # Raised below, outside the handler, so the error (and the file it quotes) is not kept.
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            raw = json.loads(path.read_text(encoding="utf-8"))
            canaries = [(c["data_class"], c["value"]) for c in raw["canaries"]]
        if canaries is None:
            raise TripwireConfigError("tripwire_file_unreadable")
        if not all(isinstance(cls, str) and isinstance(v, str) for cls, v in canaries):
            # A null or a number would become "None" or "5" and hold ordinary text.
            raise TripwireConfigError("tripwire_file_unreadable")
        checked = [(str(cls_), str(value)) for cls_, value in canaries]
        if not checked or any(not value.strip() for _, value in checked):
            raise TripwireConfigError("tripwire_file_empty")
        return cls(checked)

    @classmethod
    def from_environment(cls) -> Tripwire:
        """The configured file, else the repository's test canaries, else off."""
        configured = os.environ.get(ENV_VAR)
        if configured:
            return cls.from_file(Path(configured))
        if REPOSITORY_CANARIES.is_file():
            return cls.from_file(REPOSITORY_CANARIES)
        log_event("llm.tripwire_off", stage="llm_gateway", reason="no_tripwire_file")
        return cls.off()
