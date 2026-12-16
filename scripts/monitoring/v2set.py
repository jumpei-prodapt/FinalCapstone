"""Reading the generator v2 set (data/synthetic_v2, git-ignored; ADR-124) as claim features
and claim forms. Nothing here prints a value: callers get features, counts and forms."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.monitoring.features import ClaimFeatures, features_of
from scripts.datagen.common import ROOT

V2_DIR = ROOT / "data" / "synthetic_v2"
# The usual business: the public-dataset claims. The Chennai flood surge is the event the
# drift view should notice, so it is kept out of the reference (ADR-127).
REFERENCE_SOURCES = frozenset({"kaggle", "mendeley"})


def policies(folder: Path) -> dict[str, dict[str, Any]]:
    with (folder / "policies.jsonl").open(encoding="utf-8") as handle:
        rows = (json.loads(line) for line in handle)
        return {row["policy_number"]: row for row in rows}


def claims(folder: Path) -> Iterator[dict[str, Any]]:
    with (folder / "claims.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            yield json.loads(line)


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def claim_features(record: dict[str, Any], policy: dict[str, Any] | None) -> ClaimFeatures:
    form = record["form"]
    return features_of(
        incident_date=date.fromisoformat(form["incident_date"]),
        reported_date=date.fromisoformat(form["reported_date"]),
        incident_type=form["incident_type"],
        estimate_inr=Decimal(form["estimate_amount"]),
        period_from=_date(policy["period_from"]) if policy else None,
        vehicle_first_registered=_date(policy.get("vehicle_first_registered")) if policy else None,
        product_code=policy["product_code"] if policy else None,
    )


def schedule_body(policy: dict[str, Any]) -> dict[str, Any]:
    """The PUT /policy-schedules body of a generated policy (as scripts/datagen/v2/load.py)."""
    return {
        "policy_number": policy["policy_number"],
        "product_code": policy["product_code"],
        "wording_version": policy["wording_version"],
        "period_from": policy["period_from"],
        "period_to": policy["period_to"],
        "add_ons": list(policy["add_ons"]),
        "idv": policy["idv"],
        "vehicle_first_registered": policy.get("vehicle_first_registered"),
    }
