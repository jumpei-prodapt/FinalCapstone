"""A stand-in for the model in the bad-release drill (ADR-115): fixed rules over the prompt.

The drill must run without the real API, and a reply recorded for one prompt cannot answer
another (harness/eval_run.py). So the coverage stage is answered here, from what the prompt
the gateway built actually says: the condition lines of the task, the claim record and the
document pages. It reads like a careful model that follows each statement literally:

- engine_water_covered: water damage to the engine or battery is shown when the claim
  record's description names water (or flood, or submerged) and the engine or the battery.
  Without it, met on the estimate page. With it, met on the schedule page only if the
  condition's own statement says an add-on can give the cover back and the schedule page
  lists one of the add-ons the task names; else not_met on the estimate page.
- within_policy_period: the schedule page's period against the claim record's date.
- a peril condition: met on the estimate page when the description names the peril;
  peril_insured: the schedule page's "Sections" line.
- anything else: unclear, no evidence.

It reads no label and no answer key. Other stages get the tests' default (nothing found).
Whether the real model answers as it does is a step for the owner (evidence/drill.md).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

_BLOCK = re.compile(r'<third_party_data source="([^"]*)"[^>]*>\n(.*?)\n</third_party_data>', re.S)
_CONDITION = re.compile(r"^- (\w+) \(clause [^)]+\): (.*)$", re.M)
_PAGE = re.compile(r"^document (\S+) page (\d+)$")
_BUY_BACKS = re.compile(r"Add-ons of this wording that can give it back: ([^.]+)\.")
_PERIOD = re.compile(r"Period of insurance: (\d{1,2} \w+ \d{4}) to (\d{1,2} \w+ \d{4})")
_INCIDENT = re.compile(r"Incident date: (\d{4}-\d{2}-\d{2})")
_WATER = re.compile(r"\b(water|flood\w*|submerged)\b", re.I)
_PARTS = re.compile(r"\b(engine|battery)\b", re.I)
_PERIL_WORDS = {
    "accidental_external_damage": r"\b(collision|hit|rear-end\w*|crash\w*)\b",
    "flood_peril": r"\b(flood\w*|submerged)\b",
    "fire_peril": r"\b(fire|smoke|burn\w*)\b",
    "theft_peril": r"\b(stolen|taken|missing|theft)\b",
    "malicious_damage_peril": r"\b(slashed|smashed|scratch\w*|vandal\w*)\b",
}
_PERIL_NAMED = re.compile(r"\b(flood|collision|fire|theft|riot)\b", re.I)
DEFAULT_REPLIES: dict[str, Any] = {
    "extraction": {"facts": []},
    "damage": {"damages": []},
}


class StandInModel:
    """The transport behind the gateway (app.llm.gateway.Transport)."""

    def __init__(self) -> None:
        self.prompts: list[str] = []  # every text that reached it, for the leak scan

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        text = "\n".join(str(message.get("content", "")) for message in messages)
        self.prompts.append(text)
        if purpose != "coverage":
            return json.dumps(DEFAULT_REPLIES.get(purpose, {}))
        return json.dumps({"conditions": _coverage(text)})


def _coverage(text: str) -> list[dict[str, Any]]:
    blocks = {source: body for source, body in _BLOCK.findall(text)}
    record = blocks.get("claim record", "")
    description = record.split("Description:", 1)[-1].split("\n", 1)[0]
    pages = [
        (m.group(1), int(m.group(2)), body)
        for source, body in blocks.items()
        if (m := _PAGE.match(source))
    ]
    schedule = next((p for p in pages if "Policy schedule" in p[2]), None)
    estimate = next((p for p in pages if "estimate" in p[2].lower()), None)
    task = text[text.find("Check these conditions") :].split("\n\n", 1)[0]
    return [
        _answer(code, line, description, record, schedule, estimate)
        for code, line in _CONDITION.findall(task)
    ]


def _cite(page: tuple[str, int, str] | None) -> dict[str, Any] | None:
    return None if page is None else {"document_id": page[0], "page": page[1]}


def _reply(code: str, result: str, page: tuple[str, int, str] | None, why: str) -> dict[str, Any]:
    if page is None:
        result, why = "unclear", "No page shows what this condition needs."
    return {"condition_code": code, "result": result, "evidence": _cite(page), "rationale": why}


def _answer(
    code: str,
    line: str,
    description: str,
    record: str,
    schedule: tuple[str, int, str] | None,
    estimate: tuple[str, int, str] | None,
) -> dict[str, Any]:
    if code == "engine_water_covered":
        return _engine_water(line, description, schedule, estimate)
    if code == "within_policy_period":
        return _period(record, schedule)
    if code in _PERIL_WORDS:
        if re.search(_PERIL_WORDS[code], description, re.I):
            return _reply(code, "met", estimate, "The estimate repairs the damage described.")
        return _reply(code, "unclear", None, "")
    named = _PERIL_NAMED.search(line)
    if code == "peril_insured" and schedule is not None and named is not None:
        sections = next((s for s in schedule[2].splitlines() if s.startswith("Sections:")), "")
        if sections and "only" in sections and named.group(1).lower() not in sections.lower():
            return _reply(code, "not_met", schedule, "The schedule shows a narrower cover.")
        if sections:
            return _reply(code, "met", schedule, "The schedule shows the cover.")
    return {
        "condition_code": code,
        "result": "unclear",
        "evidence": None,
        "rationale": "The stand-in model has no rule for this condition.",
    }


def _engine_water(
    line: str,
    description: str,
    schedule: tuple[str, int, str] | None,
    estimate: tuple[str, int, str] | None,
) -> dict[str, Any]:
    code = "engine_water_covered"
    if not (_WATER.search(description) and _PARTS.search(description)):
        return _reply(code, "met", estimate, "No page shows water damage to those parts.")
    statement = line.split("Add-ons of this wording", 1)[0]
    offered = _BUY_BACKS.search(line)
    if "add-on" in statement.lower() and offered and schedule is not None:
        listed = [c.strip() for c in offered.group(1).split(",") if c.strip() in schedule[2]]
        if listed:
            return _reply(code, "met", schedule, f"The schedule lists {listed[0]}.")
    return _reply(code, "not_met", estimate, "Water damage to those parts is shown.")


def _day(text: str) -> date:
    return datetime.strptime(text, "%d %B %Y").date()  # noqa: DTZ007 - a date, no time


def _period(record: str, schedule: tuple[str, int, str] | None) -> dict[str, Any]:
    code = "within_policy_period"
    period = _PERIOD.search(schedule[2]) if schedule is not None else None
    incident = _INCIDENT.search(record)
    if period is None or incident is None:
        return _reply(code, "unclear", None, "")
    start, end = _day(period.group(1)), _day(period.group(2))
    inside = start <= date.fromisoformat(incident.group(1)) <= end
    result = "met" if inside else "not_met"
    return _reply(code, result, schedule, "The schedule period read against the date.")


class Recording:
    """The real transport, for the owner's run (DRILL_MODEL=real): every prompt is kept
    so the step's leak scan reads exactly what left the system."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.prompts: list[str] = []

    def complete(self, **kwargs: Any) -> str:
        messages = kwargs.get("messages") or []
        self.prompts.append("\n".join(str(m.get("content", "")) for m in messages))
        reply: str = self.inner.complete(**kwargs)
        return reply


def transport(default: Any, environ: Mapping[str, str]) -> StandInModel | Recording:
    """The stand-in, unless DRILL_MODEL=real: then the app's own transport (OpenAI when
    OPENAI_API_KEY is set in the owner's shell; the drill never reads the key)."""
    if environ.get("DRILL_MODEL") == "real":
        return Recording(default)
    return StandInModel()
