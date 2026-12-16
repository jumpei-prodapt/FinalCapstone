"""uv run python -m scripts.datagen.nearreal [--claims N] [--seed S] [--out DIR]
[--committed-sample DIR]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scripts.datagen.nearreal import build


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claims", type=int, default=build.CLAIMS)
    parser.add_argument("--seed", type=int, default=build.SEED)
    parser.add_argument("--out", type=Path, default=build.DEFAULT_OUT)
    parser.add_argument(
        "--committed-sample",
        type=Path,
        default=None,
        help="also write the canary-identity sample here (evidence/near-real-data/sample)",
    )
    args = parser.parse_args(argv)
    if args.committed_sample is not None:
        build.committed_sample(args.committed_sample, args.seed)
    manifest = build.build(args.out, args.claims, args.seed)
    shown = {k: v for k, v in manifest.items() if k not in ("files_sha256", "levels")}
    sys.stdout.write(json.dumps(shown, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
