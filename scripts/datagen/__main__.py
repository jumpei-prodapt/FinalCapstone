"""python -m scripts.datagen [--out DIR] [--photos-source DIR]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from scripts.datagen.build import build
from scripts.datagen.common import ROOT

DEFAULT_SOURCE = ROOT / "data" / "Car Damages Kaggle.v1i.coco-segmentation"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the synthetic claim set (v1).")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "synthetic")
    parser.add_argument("--photos-source", type=Path, default=DEFAULT_SOURCE)
    args = parser.parse_args(argv)
    hashes = build(args.out, args.photos_source)
    sys.stdout.write(f"{len(hashes)} files written to {args.out}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
