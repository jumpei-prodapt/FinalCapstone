"""Replay demo Q1 and the Q2 fraud batch on a fresh copy of the demo seed.

    DEMO_DIR=$(mktemp -d) uv run python -m scripts.fraud_demo_check

Seeds the demo (scripts.demo.seed) into DEMO_DIR, which must be set and is passed to the
seed as its directory: the seed deletes the database of the directory it is given, so the
running demo's data/demo/ is never used. Then, as an adjuster:
CL-30418's recommendation (Q1), the fraud check on every claim and every claim's
recommendation (Q2). Then the signal's life on CL-30502 (ADR-155): a payout proposed and
approved there is held at execution by the open photo-reuse signal; an adjuster cannot
dismiss the signal; the investigator dismisses it with a reason code; the next execution
pays. Prints claim ids, signal codes, recommendations, the
reserve, status codes and reason codes only.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


def main() -> int:
    if not os.environ.get("DEMO_DIR"):
        sys.stderr.write("set DEMO_DIR to an empty folder; the seed resets the demo database\n")
        return 2
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from scripts.demo import seed as demo_seed
    from scripts.demo.env import env_values, paths

    directory = Path(os.environ["DEMO_DIR"]).resolve()
    filed = demo_seed.seed(directory)
    users = json.loads(paths(directory).tokens_file.read_text("utf-8"))

    def as_role(role: str) -> dict[str, str]:
        name = next(name for name, user in sorted(users.items()) if user["role"] == role)
        return {"Authorization": f"Bearer {users[name]['token']}"}

    headers = as_role("adjuster")
    values = env_values(directory)
    app = create_app(
        Settings(
            database_url=values["DATABASE_URL"],
            token_pepper=values["TOKEN_PEPPER"],
            vault_key=values["VAULT_KEY"],
            document_key=values["DOCUMENT_KEY"],
        )
    )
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
        out["lifecycle"] = _lifecycle(http, as_role, "CL-30502")
    app.state.db.engine.dispose()
    sys.stdout.write(json.dumps(out, indent=1) + "\n")
    return 0


def _lifecycle(http: Any, as_role: Any, claim: str) -> dict[str, Any]:
    """ADR-155 on one claim with a signal: held, refused, dismissed, paid."""
    proposed = http.post(
        f"/claims/{claim}/payments",
        headers={**as_role("adjuster"), "Idempotency-Key": "fraud-demo-check-1"},
        json={"amount": "50000.00", "reason": "Repair as estimated", "policy_clause": "OD-2.1"},
    )
    payment = proposed.json()["payment_id"]
    approved = http.post(
        f"/payments/{payment}/approve", headers=as_role("senior_adjuster"), json={"note": "ok"}
    )
    held = http.post(f"/payments/{payment}/execute", headers=as_role("settlement_service"))
    [signal] = http.post(f"/claims/{claim}/fraud-check", headers=as_role("adjuster")).json()[
        "signals"
    ]
    path = f"/claims/{claim}/fraud-signals/{signal['signal_id']}/dismissal"
    body = {"reason_code": "evidence_explained"}
    by_adjuster = http.post(path, headers=as_role("adjuster"), json=body)
    dismissed = http.post(path, headers=as_role("investigator"), json=body)
    paid = http.post(f"/payments/{payment}/execute", headers=as_role("settlement_service"))
    after = http.post(f"/claims/{claim}/recommendation", headers=as_role("adjuster")).json()
    return {
        "claim": claim,
        "proposed": proposed.status_code,
        "approved": approved.status_code,
        "execute_before": [held.status_code, held.json()["status"], held.json()["reason"]],
        "signal": signal["code"],
        "dismiss_by_adjuster": [by_adjuster.status_code, by_adjuster.json()["detail"]],
        "dismiss_by_investigator": [dismissed.status_code, dismissed.json()["open_signals"]],
        "execute_after": [paid.status_code, paid.json()["status"]],
        "recommendation_after": after["recommendation"],
        "reasons_after": sorted(reason["code"] for reason in after["reasons"]),
    }


if __name__ == "__main__":
    raise SystemExit(main())
