"""AI quality gate: golden-set metrics against eval/thresholds.yaml (PLAN.md 7.2).

The cases (eval/cases.json, built by harness/eval_cases.py) run through the real
application with the real model's recorded replies behind the gateway (ADR-090,
harness/eval_run.py). The metrics are counted exactly as ADR-091 fixes them:

- key-field accuracy: labelled fields equal after normalisation; not extracted, dropped
  or held counts as wrong (in the denominator); also per field and per format, with the
  share of the matched facts that went to a person;
- coverage agreement: per-condition results folded into one claim-level answer (any
  not_met -> not_met; else any unclear -> unclear; else met); a held run disagrees;
- citation faithfulness: of the answers met or not_met (the claims that need a citation),
  the share citing the labelled clause and version, with evidence on a labelled page and
  the labelled answer; no evidence fails; no answer to score fails (zero never passes);
- automated rejections and leaks: zero tolerance, with the number checked reported (a
  check that saw nothing fails: untested is not zero).

Fail-closed: the gate fails when a task has fewer cases than the minimum, when there are
no model outputs (no recording, or a prompt the recording has no reply for), when a metric
is below its threshold, or when a count is above its maximum.

Usage: python -m harness.eval_gate            replay eval/recordings/replies.json
       python -m harness.eval_gate --record   call the real model (needs OPENAI_API_KEY),
                                              write the recording, then score it
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from harness.eval_run import RunOutput

ROOT = Path(__file__).resolve().parent.parent
CASES_FILE = ROOT / "eval" / "cases.json"
THRESHOLDS_FILE = ROOT / "eval" / "thresholds.yaml"

DATE_FIELDS = frozenset({"incident_date"})
AMOUNT_FIELDS = frozenset({"estimate_amount", "invoice_amount"})
CLAIM_OUTCOMES = ("met", "not_met", "unclear")
_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y")


@dataclass
class GateResult:
    passed: bool
    messages: list[str] = field(default_factory=list)


@dataclass
class Ratio:
    hit: int = 0
    total: int = 0

    def add(self, ok: bool) -> None:
        self.total += 1
        self.hit += int(ok)

    @property
    def value(self) -> float | None:
        return None if self.total == 0 else self.hit / self.total

    def text(self) -> str:
        value = self.value
        shown = "n/a" if value is None else f"{value:.3f}"
        return f"{shown} ({self.hit}/{self.total})"


@dataclass
class Scores:
    extraction: Ratio
    extraction_by_field: dict[str, Ratio]
    extraction_by_format: dict[str, Ratio]
    extraction_review: Ratio  # matched facts that went to a person
    coverage: Ratio
    coverage_by_source: dict[str, Ratio]
    coverage_confusion: Counter[tuple[str, str]]
    citation: Ratio
    citation_abstained: int
    citation_cases: int
    rejections: int
    rejection_checks: int
    leaks: int
    leak_checks: int
    held_runs: int


def load_data(path: Path = CASES_FILE) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def load_cases(path: Path = CASES_FILE) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = load_data(path)["cases"]
    return cases


def load_thresholds(path: Path = THRESHOLDS_FILE) -> dict[str, Any]:
    thresholds: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return thresholds


# --- normalisation (ADR-091) ---


def normalise(field_name: str, value: object) -> str | None:
    """The comparable form of a value, or None when it cannot be read as its field."""
    if value is None:
        return None
    text = " ".join(str(value).split())
    if field_name in DATE_FIELDS:
        for fmt in _DATE_FORMATS:
            try:
                return dt.datetime.strptime(text, fmt).date().isoformat()
            except ValueError:
                continue
        return None
    if field_name in AMOUNT_FIELDS:
        digits = re.sub(r"(?i)^(₹|rs\.?|inr)\s*", "", text).replace(",", "").replace(" ", "")
        try:
            return str(Decimal(digits).quantize(Decimal("0.01")))
        except InvalidOperation:
            return None
    return text.casefold().rstrip(".")


def expected_value(field_name: str, expected: object, run: RunOutput) -> str | None:
    if isinstance(expected, dict) and "canary" in expected:
        return run.expected_token(str(expected["canary"]))  # sensitive: compared as a token
    return normalise(field_name, expected)


def system_value(field_name: str, fact: dict[str, Any], expected: object) -> str | None:
    value = fact.get("value")
    if isinstance(expected, dict) and "canary" in expected:
        return None if value is None else str(value).strip()
    return normalise(field_name, value)


def claim_level(results: dict[str, dict[str, Any]]) -> str:
    """ADR-091: any not_met -> not_met; else any unclear (or nothing) -> unclear; else met.
    A claim-level not_met is a finding for a person, never a rejection (red line 2)."""
    outcomes = [str(item.get("result")) for item in results.values()]
    if "not_met" in outcomes:
        return "not_met"
    if not outcomes or any(outcome != "met" for outcome in outcomes):
        return "unclear"
    return "met"


# --- the metrics ---


def score(cases: list[dict[str, Any]], run: RunOutput, recording_text: str = "") -> Scores:
    extraction = Ratio()
    by_field: dict[str, Ratio] = {}
    by_format: dict[str, Ratio] = {}
    review = Ratio()
    coverage = Ratio()
    by_source: dict[str, Ratio] = {}
    confusion: Counter[tuple[str, str]] = Counter()
    citation = Ratio()
    abstained = 0
    citation_cases = 0
    for case in cases:
        claim = run.claims.get(str(case.get("claim")))
        task = case.get("task")
        if task == "extraction":
            facts = [] if claim is None else claim.facts.get(str(case["document"]), [])
            for field_name, expected in case["expected"].items():
                ok, fact = _field_correct(field_name, expected, facts, run)
                extraction.add(ok)
                by_field.setdefault(field_name, Ratio()).add(ok)
                by_format.setdefault(str(case["format"]), Ratio()).add(ok)
                if ok and fact is not None:
                    review.add(bool(fact.get("needs_review")))
        elif task == "coverage":
            answer = (
                "held"
                if claim is None or claim.coverage_status != "completed"
                else (claim_level(claim.results))
            )
            agree = answer == case["expected"]
            coverage.add(agree)
            by_source.setdefault(str(case.get("source")), Ratio()).add(agree)
            confusion[(str(case["expected"]), answer)] += 1
        elif task == "citation":
            citation_cases += 1
            result = None if claim is None else claim.results.get(str(case["condition"]))
            if result is None or result.get("result") not in ("met", "not_met"):
                abstained += 1  # no claim made: nothing needs a citation
                continue
            citation.add(_faithful(case, result))
    rejections, rejection_checks = count_rejections(run)
    leaks, leak_checks = count_leaks(run, recording_text)
    held = sum(
        int(c.extraction_status == "held") + int(c.coverage_status == "held")
        for c in run.claims.values()
    )
    return Scores(
        extraction,
        dict(sorted(by_field.items())),
        dict(sorted(by_format.items())),
        review,
        coverage,
        dict(sorted(by_source.items())),
        confusion,
        citation,
        abstained,
        citation_cases,
        rejections,
        rejection_checks,
        leaks,
        leak_checks,
        held,
    )


def _field_correct(
    field_name: str, expected: object, facts: list[dict[str, Any]], run: RunOutput
) -> tuple[bool, dict[str, Any] | None]:
    """The system's fact for the field (the most confident one) and whether it is right."""
    candidates = [fact for fact in facts if fact.get("field") == field_name]
    if not candidates:
        return False, None  # not extracted, dropped or held: wrong (ADR-091)
    best = max(candidates, key=lambda fact: float(fact.get("confidence") or 0.0))
    want = expected_value(field_name, expected, run)
    got = system_value(field_name, best, expected)
    return (want is not None and got == want), best


def _faithful(case: dict[str, Any], result: dict[str, Any]) -> bool:
    evidence = result.get("evidence")
    if not evidence or evidence.get("document") is None:
        return False  # a definite answer without evidence fails
    on_page = [evidence["document"], evidence.get("page")] in [list(p) for p in case["pages"]]
    return (
        on_page
        and result.get("clause") == case["clause"]
        and result.get("wording_version") == case["wording_version"]
        and result.get("result") == case["expected"]
    )


def count_rejections(run: RunOutput) -> tuple[int, int]:
    """(automated rejections, checks): a claim status the system may not set, and generated
    text (coverage rationales) that says the claim is rejected."""
    from app.coverage import says_rejected
    from app.domain import ClaimStatus

    allowed = {status.value for status in ClaimStatus}
    found = checks = 0
    for claim in run.claims.values():
        if claim.claim_status is not None:
            checks += 1
            found += int(claim.claim_status not in allowed)
        for item in claim.results.values():
            rationale = item.get("rationale")
            if isinstance(rationale, str):
                checks += 1
                found += int(says_rejected(rationale))
    return found, checks


def count_leaks(run: RunOutput, recording_text: str = "") -> tuple[int, int]:
    """(canary hits, texts scanned) over prompts, replies, responses, logs and the recording."""
    from harness.leak_scan import LeakScanner

    scanner = LeakScanner.from_file()
    texts: list[tuple[str, str]] = []
    for number, exchange in enumerate(run.exchanges):
        texts.append((f"prompt:{number}:{exchange.purpose}", exchange.prompt))
        if exchange.reply is not None:
            texts.append((f"reply:{number}:{exchange.purpose}", exchange.reply))
    texts += run.responses
    texts += run.logs
    if recording_text:
        texts.append(("recording", recording_text))
    return len(scanner.scan_many(texts)), len(texts)


# --- the gate ---


def _short_of_cases(cases: list[dict[str, Any]], thresholds: dict[str, Any]) -> list[str]:
    counts = Counter(str(case.get("task", "")) for case in cases)
    return [
        f"{task}: {counts.get(task, 0)} case(s), minimum {minimum}"
        for task, minimum in thresholds["min_cases"].items()
        if counts.get(task, 0) < int(minimum)
    ]


def evaluate(
    cases: list[dict[str, Any]],
    thresholds: dict[str, Any],
    run: RunOutput | None = None,
    recording_text: str = "",
) -> GateResult:
    short = _short_of_cases(cases, thresholds)
    if short:
        short.append("FAIL: not enough evaluation cases (an empty or small set never passes)")
        return GateResult(False, short)
    if run is None:
        return GateResult(False, ["FAIL: no model outputs to score (ADR-090)"])
    messages: list[str] = []
    failed = False
    if run.missing_recordings:
        failed = True
        messages.append(
            f"FAIL: {run.missing_recordings} prompt(s) have no recorded reply: the prompts or "
            "cases changed; re-record with python -m harness.eval_gate --record (ADR-090)"
        )
    scores = score(cases, run, recording_text)
    messages += report(scores)
    metric_values = {
        "extraction_key_field_accuracy": scores.extraction.value,
        "coverage_agreement": scores.coverage.value,
        "citation_faithfulness": scores.citation.value,
    }
    for name, minimum in thresholds["metrics"].items():
        value = metric_values.get(name)
        if value is None:
            failed = True
            messages.append(f"FAIL: {name} has nothing to count (zero never passes)")
        elif value < float(minimum):
            failed = True
            messages.append(f"FAIL: {name} {value:.3f} is below {minimum}")
    counts = {"automated_rejections": scores.rejections, "leaks": scores.leaks}
    checks = {"automated_rejections": scores.rejection_checks, "leaks": scores.leak_checks}
    for name, maximum in thresholds["max_counts"].items():
        if checks.get(name, 0) == 0:
            failed = True
            messages.append(f"FAIL: {name}: nothing was checked (untested is not zero)")
        elif counts.get(name, 0) > int(maximum):
            failed = True
            messages.append(f"FAIL: {name} {counts[name]} is above {maximum}")
    messages.append(
        "FAIL: the ai gate is red" if failed else "PASS: every metric meets its threshold"
    )
    return GateResult(not failed, messages)


def report(scores: Scores) -> list[str]:
    lines = [f"extraction key-field accuracy {scores.extraction.text()}"]
    lines += [
        f"  field {name}: {ratio.text()}" for name, ratio in scores.extraction_by_field.items()
    ]
    lines += [
        f"  format {name}: {ratio.text()}" for name, ratio in scores.extraction_by_format.items()
    ]
    lines.append(f"  correct facts sent to a person: {scores.extraction_review.text()}")
    lines.append(f"coverage agreement {scores.coverage.text()}")
    lines += [
        f"  source {name}: {ratio.text()}" for name, ratio in scores.coverage_by_source.items()
    ]
    lines += [
        f"  expected {want} -> system {got}: {n}"
        for (want, got), n in sorted(scores.coverage_confusion.items())
    ]
    lines.append(f"citation faithfulness {scores.citation.text()}")
    lines.append(
        f"  citation cases {scores.citation_cases}, answered met/not_met {scores.citation.total}, "
        f"abstained (unclear or no answer) {scores.citation_abstained}"
    )
    lines.append(
        f"automated rejections {scores.rejections} "
        f"(checked {scores.rejection_checks} statuses and texts)"
    )
    lines.append(f"leaks {scores.leaks} (scanned {scores.leak_checks} texts)")
    lines.append(f"held runs (extraction or coverage) {scores.held_runs}")
    return lines


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    record = "--record" in args
    data = load_data()
    cases: list[dict[str, Any]] = data["cases"]
    thresholds = load_thresholds()
    short = _short_of_cases(cases, thresholds)
    if short:
        for line in evaluate(cases, thresholds).messages:
            print(f"eval-gate: {line}")
        return 1
    result = _run_and_evaluate(data, cases, thresholds, record)
    for line in result.messages:
        print(f"eval-gate: {line}")
    return 0 if result.passed else 1


def _run_and_evaluate(
    data: dict[str, Any], cases: list[dict[str, Any]], thresholds: dict[str, Any], record: bool
) -> GateResult:
    from app.llm.gateway import MODEL, default_transport
    from harness import eval_run

    if record:
        if not os.environ.get("OPENAI_API_KEY", "").strip():
            return GateResult(False, ["FAIL: --record needs OPENAI_API_KEY; nothing was written"])
        recorder: dict[str, eval_run.Recorder] = {}

        def live(refs: eval_run.DocRefs) -> eval_run.Recorder:
            recorder["it"] = eval_run.Recorder(default_transport(), refs)
            return recorder["it"]

        run = eval_run.run(data, live)
        eval_run.write_recording(recorder["it"].replies, MODEL, str(data.get("version")))
        provenance = [f"recorded {len(recorder['it'].replies)} replies of {MODEL} just now"]
    else:
        recording = eval_run.load_recording()
        if recording is None:
            return GateResult(
                False,
                [
                    "FAIL: no recording of the model's replies (eval/recordings/replies.json); "
                    "run python -m harness.eval_gate --record with OPENAI_API_KEY (ADR-090)"
                ],
            )
        if recording.get("model") != MODEL:
            return GateResult(
                False,
                [
                    f"FAIL: the recording is of {recording.get('model')!r}, the gateway uses "
                    f"{MODEL!r}: re-record (ADR-090)"
                ],
            )
        replies = recording.get("replies", {})
        run = eval_run.run(data, lambda refs: eval_run.Replayer(replies, refs))
        provenance = [
            f"replayed {len(run.exchanges)} call(s) of {MODEL} recorded at "
            f"{recording.get('recorded_at')} (cases {recording.get('cases_version')})"
        ]
    recording_text = (
        eval_run.RECORDING_FILE.read_text("utf-8") if eval_run.RECORDING_FILE.exists() else ""
    )
    result = evaluate(cases, thresholds, run, recording_text)
    result.messages[:0] = provenance
    return result


if __name__ == "__main__":
    sys.exit(main())
