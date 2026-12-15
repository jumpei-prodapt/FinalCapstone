"""python -m scripts.datagen.v2 [--out DIR] [--seed N] [--sample DIR]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scripts.datagen.common import ROOT
from scripts.datagen.v2.build import DEFAULT_SEED, build

SAMPLE = ROOT / "evidence" / "datagen-v2" / "sample"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the v2 claim set (public + synthetic).")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "synthetic_v2")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--sample", type=Path, default=None, help=f"e.g. {SAMPLE}")
    args = parser.parse_args(argv)
    manifest = build(args.out, args.seed, sample_out=args.sample)
    sys.stdout.write(json.dumps(manifest["counts"], indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
