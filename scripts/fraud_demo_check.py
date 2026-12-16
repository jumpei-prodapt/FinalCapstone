"""Replay demo Q1 and the Q2 fraud batch on a fresh copy of the demo seed.

    DEMO_DIR=$(mktemp -d) uv run python -m scripts.fraud_demo_check

Seeds the demo (scripts.demo.seed) into DEMO_DIR, which must be set: the seed deletes the
demo database it points at, so the default data/demo/ is refused. Then, as an adjuster:
CL-30418's recommendation (Q1), the fraud check on every claim and every claim's
recommendation (Q2). Prints claim ids, signal codes, recommendations and the reserve only.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any


def main() -> int:
    if not os.environ.get("DEMO_DIR"):
        sys.stderr.write("set DEMO_DIR to an empty folder; the seed resets the demo database\n")
        return 2
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from scripts.demo import seed as demo_seed
    from scripts.demo.env import TOKENS_FILE

    filed = demo_seed.seed()
    users = json.loads(TOKENS_FILE.read_text("utf-8"))
    adjuster = next(name for name, user in sorted(users.items()) if user["role"] == "adjuster")
    headers = {"Authorization": f"Bearer {users[adjuster]['token']}"}
    app = create_app(Settings.from_env())
    out: dict[str, Any] = {}
    with TestClient(app) as http:
        q1 = http.post("/claims/CL-30418/recommendation", headers=headers).json()
        out["q1"] = {
            "recommendation": q1["recommendation"],
            "reasons": sorted(reason["code"] for reason in q1["reasons"]),
            "reserve": (q1["reserve"] or {}).get("amount"),
        }
        claims = sorted(set(filed.values()))
        signals = {
            claim: sorted(
                signal["code"]
                for signal in http.post(f"/claims/{claim}/fraud-check", headers=headers).json()[
                    "signals"
                ]
            )
            for claim in claims
        }
        out["q2"] = {
            "claims_checked": len(claims),
            "signals": sum(len(codes) for codes in signals.values()),
            "claims_with_a_signal": sum(1 for codes in signals.values() if codes),
            "codes": signals,
            "recommendations": {
                claim: http.post(f"/claims/{claim}/recommendation", headers=headers).json()[
                    "recommendation"
                ]
                for claim in claims
            },
        }
    app.state.db.engine.dispose()
    sys.stdout.write(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
