"""Measure the shared-account and shared-phone rule (ADR-145) on a v2 set.

    uv run python -m scripts.datagen.v2.measure_shared                # offline, ~1 min
    uv run python -m scripts.datagen.v2.measure_shared --signals data/volume_v2/signals.jsonl

Offline, it applies the app's own rule (app.fraud.rules) to the generated claims, with
tokens from app.privacy.tokens under a throwaway key: equal tokens mean equal normalised
values, as in the app. With --signals it reads what the app raised through the API
(scripts.datagen.v2.load) instead. Either way it prints counts only, never a value.

What it calls true: the generator's labels. Members of the flood surge's
`shared_bank_account` role share an account with other people (30 claims, six accounts);
staged-accident ring members share one phone per ring of four. Nothing else was injected
to share, so any other alert is counted against precision and broken down.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from app.fraud import rules
from app.privacy.tokens import Tokenizer
from scripts.datagen.common import ROOT

DEFAULT_DATA = ROOT / "data" / "synthetic_v2"
ACCOUNT, PHONE = "shared_bank_account", "shared_phone"
Row = dict[str, Any]


def _read(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]


def offline_codes(claims: list[Row]) -> dict[str, set[str]]:
    """The rule of ADR-145 on the generated claims: every payee version counts (the
    generator's payee changes are all approved), the claimant phone given at intake."""
    tokenizer = Tokenizer(secrets.token_hex(16), Fernet.generate_key().decode())
    holders: dict[str, rules.Holder] = {}
    accounts: dict[str, set[str]] = {}
    phones: dict[str, str] = {}
    for claim in claims:
        form = claim["form"]
        holders[claim["claim_id"]] = rules.Holder(
            claim_id=claim["claim_id"],
            policy=tokenizer.token_for("policy.number", form["policy_number"]),
            licence=tokenizer.token_for("personal.licence", form["claimant"]["licence_number"]),
        )
        payees = [form["payee"], *([claim["payee_change"]] if claim.get("payee_change") else [])]
        accounts[claim["claim_id"]] = {
            tokenizer.token_for("financial.account", p["account_number"]) for p in payees
        }
        phones[claim["claim_id"]] = tokenizer.token_for("personal.phone", form["claimant"]["phone"])
    by_account: dict[str, set[str]] = defaultdict(set)
    by_phone: dict[str, set[str]] = defaultdict(set)
    for claim_id, tokens in accounts.items():
        for token in tokens:
            by_account[token].add(claim_id)
        by_phone[phones[claim_id]].add(claim_id)

    found: dict[str, set[str]] = {}
    for claim_id, own in holders.items():
        codes = set()
        sharers = {other for token in accounts[claim_id] for other in by_account[token]}
        if rules.shared_with_others(
            own, (holders[o] for o in sharers), rules.SHARED_ACCOUNT_MIN_PEOPLE
        ):
            codes.add(ACCOUNT)
        if rules.shared_with_others(
            own, (holders[o] for o in by_phone[phones[claim_id]]), rules.SHARED_PHONE_MIN_PEOPLE
        ):
            codes.add(PHONE)
        found[claim_id] = codes
    return found


def api_codes(signals: Path) -> dict[str, set[str]]:
    return {row["claim_id"]: set(row["codes"]) & {ACCOUNT, PHONE} for row in _read(signals)}


def _group(label: Row, canary: bool) -> str:
    role = (label["scenario_role"] or "").split(":")[0].rstrip("0123456789")
    where = f"{label['scenario']} / {role}" if label["scenario"] else "no scenario"
    return where + (" (canary identity)" if canary else "")


def measure(claims: list[Row], labels: list[Row], codes: dict[str, set[str]]) -> dict[str, Any]:
    canary = {c["claim_id"] for c in claims if "CANARY" in c["form"]["policy_number"]}
    truth = {
        ACCOUNT: {r["claim_id"] for r in labels if r["scenario_role"] == "shared_bank_account"},
        PHONE: {r["claim_id"] for r in labels if r["scenario"] == "staged_accident"},
    }
    by_id = {r["claim_id"]: r for r in labels}
    result: dict[str, Any] = {"claims": len(claims), "checked": len(codes), "codes": {}}
    for code, expected in truth.items():
        flagged = {claim for claim, found in codes.items() if code in found}
        hit = flagged & expected
        outside = Counter(_group(by_id[c], c in canary) for c in flagged - expected)
        missed = Counter(_group(by_id[c], c in canary) for c in expected - flagged)
        result["codes"][code] = {
            "expected": len(expected),
            "flagged": len(flagged),
            "flagged_expected": len(hit),
            "precision": round(len(hit) / len(flagged), 4) if flagged else None,
            "recall": round(len(hit) / len(expected), 4) if expected else None,
            "flagged_outside": dict(sorted(outside.items())),
            "missed": dict(sorted(missed.items())),
        }
    result["claims_flagged"] = sum(1 for found in codes.values() if found)
    result["canary_identity_claims"] = len(canary)
    result["canary_identity_flagged"] = sum(1 for c in canary if codes.get(c))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--signals", type=Path, default=None)
    args = parser.parse_args(argv)
    claims = _read(args.data / "claims.jsonl")
    labels = _read(args.data / "labels" / "gt_claims.jsonl")
    codes = api_codes(args.signals) if args.signals else offline_codes(claims)
    result = measure(claims, labels, codes)
    result["source"] = "api signals" if args.signals else "offline rule"
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
