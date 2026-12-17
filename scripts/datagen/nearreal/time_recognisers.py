"""Seconds `find_spans` takes on the adversarial inputs of
tests/unit/test_free_text_recognisers.py::test_long_adversarial_runs_take_linear_time, and
on the same kind of text at the 500,000-character intake limit (W285). No key, no network.

    uv run python -m scripts.datagen.nearreal.time_recognisers [--rounds 5] [--limit]

Prints the median of the rounds, per input, as JSON. To compare two versions, run it in a
worktree of each, in turn, so both share the machine's load (evidence/pii-recall.md 7.7).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

from app.privacy.recognisers import find_spans

TEST_INPUTS: dict[str, str] = {
    '"a-" * 50_000': "a-" * 50_000,
    '"x." * 50_000': "x." * 50_000,
    '"a" * 100_000 + "@"': "a" * 100_000 + "@",
    '"Abc " * 25_000': "Abc " * 25_000,
    '"From:" + " " * 20_000 + "x"': "From:" + " " * 20_000 + "x",
    '"No. 1" + ", Abc" * 20_000': "No. 1" + ", Abc" * 20_000,
    '"Flat 1 " + " " * 20_000': "Flat 1 " + " " * 20_000,
    '"I live at " * 5_000 + "600020"': "I live at " * 5_000 + "600020",
    '"AB 12 " * 20_000': "AB 12 " * 20_000,
    '"driver is " * 20_000': "driver is " * 20_000,
}
LIMIT = 500_000
LIMIT_UNITS = (
    "a-",
    "x.",
    "Abc ",
    "No. 1, Abc",
    "I live at ",
    "AB 12 ",
    "Mr ab ",
    "PAN AB12 ",
    "driver is ",
)


def limit_inputs() -> dict[str, str]:
    return {
        f"{unit!r} to {LIMIT:,}": (unit * (LIMIT // len(unit) + 1))[:LIMIT] for unit in LIMIT_UNITS
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--limit", action="store_true", help="the 500,000-character texts")
    args = parser.parse_args(argv)
    inputs = limit_inputs() if args.limit else TEST_INPUTS
    seconds: dict[str, list[float]] = {label: [] for label in inputs}
    for _ in range(args.rounds):
        for label, text in inputs.items():
            started = time.perf_counter()
            find_spans(text)
            seconds[label].append(time.perf_counter() - started)
    result = {
        "rounds": args.rounds,
        "load_average": [round(x, 1) for x in os.getloadavg()],
        "median_seconds": {k: round(statistics.median(v), 3) for k, v in seconds.items()},
    }
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
