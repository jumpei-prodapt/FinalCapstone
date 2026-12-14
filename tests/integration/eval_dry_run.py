"""Dry run of the ai gate's eval claims with a stand-in model that answers nothing (W96).
Run: uv run python -m tests.integration.eval_dry_run [-v] [--fail-on-held]

Every eval claim goes through the real application (harness.eval_run.run), as in the gate,
but the model behind the gateway is a stand-in that replies {"facts": [], "results": []}.
No API key and no recording are needed. What it shows does not depend on the model:

- how many claims have their extraction run held, and why (the gateway's check runs on
  the tokenised page text before any reply is read);
- what the gateway's check found in the texts it held: the kinds only (data classes,
  self-check shapes, listed name words, canary tripwire hits), as the gateway sees them;
- with -v, where: the words around each recogniser finding, with every recognised value
  in the window replaced by its class, so a value is never printed. A text that holds a
  canary anywhere is not shown at all;
- the gate's own report for this run, including its "held runs" line. Coverage runs are
  held `llm_output_invalid` here because the stand-in's empty reply is not a coverage
  answer: that part of the count is the stand-in's, not the recognisers';
- how many extraction prompts carry each eval garage name (from the cases) in clear.

It wraps the gateway's check for the whole process while it runs, so run it on its own
(one run per process), not from inside a test session.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from typing import Any

from app.llm import gateway
from app.privacy import scan
from app.privacy.recognisers import find_spans
from harness import eval_gate, eval_run
from harness.leak_scan import LeakScanner


class EmptyModel:
    """Answers every prompt with an empty JSON object of facts and results."""

    def __init__(self) -> None:
        self.exchanges: list[eval_run.Exchange] = []

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        reply = json.dumps({"facts": [], "results": []})
        self.exchanges.append(eval_run.Exchange(purpose, json.dumps(messages), reply))
        return reply


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def _windows(text: str) -> list[str]:
    """For each recogniser finding in the checked view: the words around it, with every
    recognised value in the window replaced by its class."""
    view = scan.visible_text(scan.without_tokens(text))
    spans = find_spans(view)
    shown: list[str] = []
    for span in spans:
        start, end = max(0, span.start - 40), min(len(view), span.end + 20)
        window = view[start:end]
        for other in sorted(spans, reverse=True):
            if other.end <= start or other.start >= end:
                continue
            a, b = max(other.start, start) - start, min(other.end, end) - start
            window = window[:a] + f"[{other.data_class}]" + window[b:]
        shown.append(" ".join(window.split()))
    return shown


def _garages(data: dict[str, Any]) -> list[str]:
    names = set()
    for case in data["cases"]:
        fields = case.get("expected")
        expected = fields.get("garage_name") if isinstance(fields, dict) else None
        if isinstance(expected, str):
            names.add(expected.split(",")[0].strip())
    return sorted(names)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.integration.eval_dry_run")
    parser.add_argument("-v", "--verbose", action="store_true", help="show where (values masked)")
    parser.add_argument(
        "--fail-on-held", action="store_true", help="exit 1 when any extraction run is held"
    )
    args = parser.parse_args(argv)
    scanner = LeakScanner.from_file()
    kinds: collections.Counter[str] = collections.Counter()
    windows: set[str] = set()
    checked = gateway.LLMGateway._blocked

    def blocked(self: gateway.LLMGateway, *texts: str) -> bool:
        hit = checked(self, *texts)
        for text in texts if hit else ():
            kinds.update(scan.clear_value_findings(text))
            if scan.listed_name_words(text):
                kinds["listed_name_word"] += 1
            kinds.update(f"tripwire:{c}" for c in self._tripwire.classes_in(text))
            if args.verbose:
                if scanner.scan(text):
                    windows.add("<the text holds a canary: not shown>")
                else:
                    windows.update(_windows(text))
        return hit

    gateway.LLMGateway._blocked = blocked  # type: ignore[method-assign]
    try:
        data = eval_gate.load_data()
        out = eval_run.run(data, lambda refs: EmptyModel())
    finally:
        gateway.LLMGateway._blocked = checked  # type: ignore[method-assign]

    held = sorted(ref for ref, run in out.claims.items() if run.extraction_status == "held")
    reasons = collections.Counter(out.claims[ref].extraction_reason for ref in held)
    _out(f"claims: {len(out.claims)}")
    _out(f"extraction held: {len(held)} {' '.join(held)}")
    for reason, count in sorted(reasons.items(), key=lambda item: str(item[0])):
        _out(f"  reason {reason}: {count}")
    coverage = collections.Counter(
        f"{run.coverage_status}/{run.coverage_reason}" for run in out.claims.values()
    )
    for status, count in sorted(coverage.items()):
        _out(f"coverage {status}: {count}")
    _out(f"gateway findings in held texts: {sum(kinds.values())}")
    for kind, count in sorted(kinds.items()):
        _out(f"  {kind}: {count}")
    for window in sorted(windows):
        _out(f"    {window}")
    result = eval_gate.evaluate(data["cases"], eval_gate.load_thresholds(), out)
    for line in result.messages:
        _out(f"gate: {line}")
    prompts = [e.prompt for e in out.exchanges if e.purpose == "extraction"]
    for garage in _garages(data):
        count = sum(garage in prompt for prompt in prompts)
        _out(f"garage name {garage!r} in clear in {count} of {len(prompts)} extraction prompts")
    return 1 if args.fail_on_held and held else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
