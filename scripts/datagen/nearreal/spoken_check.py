"""What the spoken-number rules (ADR-182) add on the near-real call transcripts, offline.

    uv run python -m scripts.datagen.nearreal.spoken_check   # after the transcripts are built

For every call of data/near_real_1000/transcripts.json, the transcript is tokenised with the
claim's declared values (as intake does after the claim form), once as the app does and once
with the spoken rules switched off. Counted, never a value:

- spans the spoken rules tokenise, split into those on a value the ground truth lists
  (true) and those on other words (false positives);
- transcripts the spoken guard withholds that the app kept before, and for each run the
  guard holds whether it lies on a listed value or not;
- transcripts whose tokenised text differs although no spoken run was rewritten (must be 0).

Writes evidence/near-real-data/plan-b/spoken_check.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.privacy import free_text
from app.privacy.free_text import RecognitionFailed, tokenise_for_measurement_only
from app.privacy.spoken import find_spoken, spoken_findings, spoken_view
from app.privacy.tokens import Tokenizer
from harness import eval_run

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SAMPLE = ROOT / "data" / "near_real_1000"
DEFAULT_OUT = ROOT / "evidence" / "near-real-data" / "plan-b" / "spoken_check.json"
DECLARED = (
    ("name", "personal.name"),
    ("phone", "personal.phone"),
    ("email", "personal.email"),
    ("address", "personal.address"),
    ("licence", "personal.licence"),
    ("policy", "policy.number"),
    ("plate", "vehicle.plate"),
    ("vin", "vehicle.vin"),
    ("account", "financial.account"),
    ("ifsc", "financial.ifsc"),
)


def _value_ranges(text: str, entry: dict[str, Any]) -> list[tuple[int, int]]:
    """Where the ground truth's values sit in the transcript, in the form they were said."""
    lower = text.lower()
    ranges = []
    for item in entry["sensitive"]:
        said = item["said_as"].lower()
        start = lower.find(said)
        while said and start >= 0:
            ranges.append((start, start + len(said)))
            start = lower.find(said, start + 1)
    return ranges


def _on_value(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start < r_end and r_start < end for r_start, r_end in ranges)


def _tokenised(tokenizer: Tokenizer, text: str, known: dict[str, str]) -> str | None:
    try:
        return tokenise_for_measurement_only(tokenizer, text, known).text
    except RecognitionFailed:
        return None


_SPOKEN_HOOKS = ("find_spoken", "spoken_findings")


@contextmanager
def _without_spoken_rules() -> Iterator[None]:
    """Tokenisation as before ADR-182: the two spoken hooks of free_text return nothing."""
    saved = {name: getattr(free_text, name) for name in _SPOKEN_HOOKS}
    for name in _SPOKEN_HOOKS:
        setattr(free_text, name, lambda *args: [])
    try:
        yield
    finally:
        for name, hook in saved.items():
            setattr(free_text, name, hook)


def run(sample: Path) -> dict[str, Any]:
    tokenizer = Tokenizer(eval_run.EVAL_PEPPER, eval_run.EVAL_VAULT_KEY)
    cases = json.loads((sample / "cases.json").read_text("utf-8"))
    claims = {c["ref"]: c for c in cases["claims"]}
    calls = json.loads((sample / "transcripts.json").read_text("utf-8"))["transcripts"]
    counts: Counter[str] = Counter()
    for entry in calls:
        style = entry["style"]
        ident = claims[entry["claim"]]["identity"]
        known = {
            ident[key]: tokenizer.token_for(data_class, ident[key]) for key, data_class in DECLARED
        }
        text = (sample / entry["file"]).read_text("utf-8")
        ranges = _value_ranges(text, entry)
        counts[f"{style}|transcripts"] += 1
        view = spoken_view(text)
        counts[f"{style}|transcripts_with_a_spoken_run"] += int(bool(view.runs))
        with_rules = _tokenised(tokenizer, text, known)
        with _without_spoken_rules():
            without = _tokenised(tokenizer, text, known)
        if not view.runs:
            counts[f"{style}|changed_without_a_spoken_run"] += int(with_rules != without)
            continue
        if with_rules is not None:
            for found in find_spoken(text, known, []):
                where = "on_a_value" if _on_value(found.start, found.end, ranges) else "elsewhere"
                counts[f"{style}|spans_tokenised_{where}"] += 1
        if with_rules is None and without is not None:
            counts[f"{style}|newly_withheld"] += 1
            # Which runs the guard holds, in the text as the other rules leave it.
            for start, end in view.runs:
                source_start = view.source[start][0]
                source_end = view.source[end - 1][1]
                if spoken_findings(text[source_start:source_end]):
                    where = (
                        "on_a_value" if _on_value(source_start, source_end, ranges) else "elsewhere"
                    )
                    counts[f"{style}|held_runs_{where}"] += 1
    return {
        "statement": "Synthetic call transcripts (ADR-165) through the spoken-number rules of "
        "ADR-182, offline, no model; counts only. 'on_a_value' overlaps a value the ground "
        "truth lists in the form it was said; 'elsewhere' does not (a false positive, or a "
        "value the ground truth does not list, such as the claim reference).",
        "transcripts": len(calls),
        "counts": dict(sorted(counts.items())),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    result = run(args.sample)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
