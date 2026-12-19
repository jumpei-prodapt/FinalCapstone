"""The claims operations report (ADR-179) on real data of this repo, for the evidence file
evidence/claims-monitoring.md:

    uv run python -m scripts.monitoring.claims_run demo   [--dir DIR]
    uv run python -m scripts.monitoring.claims_run volume [--v2 DIR] [--claims N]

`demo` seeds the demo into its own state folder (default data/claims-monitoring-demo/,
never data/demo/ of `make demo`), reads GET /monitoring/claims as the claims manager on
the seed, runs the demo walk's scenes (scripts/demo/walk.py, in process, no model key)
and reads it again.

`volume` files N claims of the generator v2 set (public-dataset claims and the Chennai
flood surge, with their schedules; `uv run python -m scripts.datagen.v2` first) on a
temporary SQLite file, computes each claim's recommendation as an adjuster, and reads the
report, timing the read. No model stage runs, so the recommendation mix shows the rules on
claims whose model stages are not run; it is not a forecast of the live mix.

Both write the API's JSON to evidence/claims-monitoring/ and scan every log record and
response of the run for the canary values (data classes only, never a value).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

from scripts.datagen.common import ROOT

OUT_DIR = ROOT / "evidence" / "claims-monitoring"
DEMO_STATE = ROOT / "data" / "claims-monitoring-demo"
WINDOW_HOURS = "24"


def _write(name: str, body: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{name}.json").write_text(json.dumps(body, indent=1) + "\n", "utf-8")


def _summary(body: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": body["summary"]["status"],
        "claims": body["claims"],
        "held": {k: body["held"][k] for k in ("count", "by_reason", "oldest_age_hours")},
        "recommendations": body["recommendations"],
        "cycle_times": body["cycle_times"],
        "approvals_pending": body["approvals"]["pending"]["count"],
        "payout_requests": body["approvals"]["window"],
        "payee_changes_on_hold": body["payee_changes_on_hold"]["count"],
        "open_investigations": body["open_investigations"]["count"],
        "checks": {c["metric"]: c["status"] for c in body["checks"]},
    }


def demo(directory: Path) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from scripts.demo.env import paths
    from scripts.demo.seed import seed
    from scripts.demo.walk import in_process_app, read_tokens, run_walk
    from scripts.sim.env import captured_logs, leak_classes

    directory = directory.resolve()
    if directory == paths().directory.resolve():
        raise SystemExit("refusing to use the running demo's data directory")
    directory.mkdir(parents=True, exist_ok=True)
    os.environ.pop("OPENAI_API_KEY", None)
    out: dict[str, Any] = {"state_dir": str(directory.relative_to(ROOT))}
    with captured_logs() as logs:
        seed(directory)
        tokens = read_tokens(directory)
        texts: list[tuple[str, str]] = []
        with TestClient(in_process_app(directory), raise_server_exceptions=False) as http:
            headers = {"Authorization": f"Bearer {tokens['claims_manager']}"}

            def read(name: str) -> None:
                started = time.perf_counter()
                response = http.get(
                    "/monitoring/claims", params={"hours": WINDOW_HOURS}, headers=headers
                )
                elapsed = round(time.perf_counter() - started, 3)
                if response.status_code != 200:
                    raise SystemExit(f"{name}: HTTP {response.status_code}")
                texts.append((f"{name}.json", response.text))
                _write(f"demo-{name}", response.json())
                out[name] = {"read_seconds": elapsed, **_summary(response.json())}

            read("seed")
            steps = run_walk(http, tokens)
            out["walk_steps"] = len(steps)
            out["walk_failed"] = sorted({s.scene for s in steps if not s.ok})
            read("after-walk")
        texts += list(logs.texts())
    out["leaks_in_logs_and_reports"] = leak_classes(texts)
    out["texts_scanned"] = len(texts)
    return out


def volume(v2: Path, count: int) -> dict[str, Any]:
    from scripts.monitoring.v2set import claims, policies, schedule_body
    from scripts.sim.env import environment, leak_classes

    by_policy = policies(v2)
    pool = list(claims(v2))
    rng = random.Random(7)  # noqa: S311  # nosec B311 - sampling only
    records = rng.sample(pool, min(count, len(pool)))
    out: dict[str, Any] = {"v2_claims": len(pool), "sampled": len(records), "seed": 7}
    with environment() as env:
        api: Any = env.api
        texts: list[tuple[str, str]] = []
        started = time.perf_counter()
        filed: list[str] = []
        refused: dict[str, int] = {}
        for record in records:
            policy = by_policy[record["form"]["policy_number"]]
            api.call("manager", "PUT", "/policy-schedules", json=schedule_body(policy))
            response = api.submit_claim(record["form"])
            if response.status_code in (200, 201):
                filed.append(str(response.json()["claim_id"]))
            else:
                key = str(response.status_code)
                refused[key] = refused.get(key, 0) + 1
        out["filed"] = len(filed)
        out["not_filed_by_status"] = refused
        out["file_seconds"] = round(time.perf_counter() - started, 1)
        started = time.perf_counter()
        recommended: dict[str, int] = {}
        for claim_id in filed:
            response = api.call("adj_a", "POST", f"/claims/{claim_id}/recommendation")
            key = str(response.status_code)
            recommended[key] = recommended.get(key, 0) + 1
        out["recommendation_http"] = recommended
        out["recommend_seconds"] = round(time.perf_counter() - started, 1)
        reads = []
        for _ in range(3):
            started = time.perf_counter()
            response = api.call("manager", "GET", f"/monitoring/claims?hours={WINDOW_HOURS}")
            reads.append(round(time.perf_counter() - started, 3))
            if response.status_code != 200:
                raise SystemExit(f"report: HTTP {response.status_code}")
        texts.append(("volume.json", response.text))
        _write("volume", response.json())
        out["read_seconds"] = reads
        out["report"] = _summary(response.json())
        texts += list(env.logs.texts())
    out["leaks_in_logs_and_reports"] = leak_classes(texts)
    out["texts_scanned"] = len(texts)
    return out


def main(argv: list[str] | None = None) -> int:
    from scripts.monitoring.v2set import V2_DIR

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("demo")
    d.add_argument("--dir", type=Path, default=DEMO_STATE)
    v = sub.add_parser("volume")
    v.add_argument("--v2", type=Path, default=V2_DIR)
    v.add_argument("--claims", type=int, default=2000)
    args = parser.parse_args(argv)
    result = demo(args.dir) if args.mode == "demo" else volume(args.v2, args.claims)
    _write(f"run-{args.mode}", result)
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 1 if result["leaks_in_logs_and_reports"] else 0


if __name__ == "__main__":
    sys.exit(main())
