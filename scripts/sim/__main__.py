"""uv run python -m scripts.sim llm|ocr|surge|all [--out DIR] [--skip-hang] [--claims N]"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _commit() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    try:
        return subprocess.run(  # noqa: S603  # nosec B603 - fixed argv
            [git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("which", choices=["llm", "ocr", "surge", "all"])
    parser.add_argument("--out", type=Path, default=None, help="write <name>.json here")
    parser.add_argument(
        "--skip-hang",
        action="store_true",
        help="skip the hangs (llm: about 6 minutes, ocr: 1 minute)",
    )
    parser.add_argument("--claims", type=int, default=200, help="surge: claims to send")
    parser.add_argument("--concurrency", type=int, default=20, help="surge: parallel clients")
    args = parser.parse_args()

    from app.observability import quiet_third_party_loggers

    quiet_third_party_loggers()
    names = ["llm", "ocr", "surge"] if args.which == "all" else [args.which]
    for name in names:
        started = datetime.now(UTC)
        result: dict[str, Any]
        if name == "llm":
            from scripts.sim import llm_outage

            result = llm_outage.run(skip_hang=args.skip_hang)
        elif name == "ocr":
            from scripts.sim import ocr_outage

            result = ocr_outage.run(skip_hang=args.skip_hang)
        else:
            from scripts.sim import surge

            result = surge.run(claims=args.claims, concurrency=args.concurrency)
        report = {
            "simulation": name,
            "started_utc": started.isoformat(timespec="seconds"),
            "commit": _commit(),
            "python": sys.version.split()[0],
            "result": result,
        }
        text = json.dumps(report, indent=2, default=str)
        sys.stdout.write(text + "\n")
        if args.out is not None:
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / f"{name}.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
