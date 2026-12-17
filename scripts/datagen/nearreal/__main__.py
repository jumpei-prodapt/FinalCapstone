"""uv run python -m scripts.datagen.nearreal [--claims N] [--seed S] [--out DIR]
[--committed-sample DIR] [--profile plan-b]

--profile plan-b: 1,000 documents on 320 claims into data/near_real_1000/ (ADR-164)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from scripts.datagen.nearreal import build


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("default", "plan-b"), default="default")
    parser.add_argument("--claims", type=int, default=None)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--committed-sample",
        type=Path,
        default=None,
        help="also write the canary-identity sample here (evidence/near-real-data/sample)",
    )
    args = parser.parse_args(argv)
    plan_b = args.profile == "plan-b"
    if plan_b and args.committed_sample is not None:
        parser.error("--committed-sample belongs to the default profile")
    default_claims, default_seed = (
        (build.PLAN_B_CLAIMS, build.PLAN_B_SEED) if plan_b else (build.CLAIMS, build.SEED)
    )
    claims = default_claims if args.claims is None else args.claims
    seed = default_seed if args.seed is None else args.seed
    out = args.out or (build.PLAN_B_OUT if plan_b else build.DEFAULT_OUT)
    if args.committed_sample is not None:
        build.committed_sample(args.committed_sample, seed)
    started = time.monotonic()
    manifest = build.build(out, claims, seed, profile=args.profile)
    shown = {k: v for k, v in manifest.items() if k not in ("files_sha256", "levels")}
    shown["build_seconds"] = round(time.monotonic() - started, 1)
    sys.stdout.write(json.dumps(shown, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
