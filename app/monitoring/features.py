"""The claim features watched for input drift (ADR-127) and the reference they are compared
with.

Six features, all numbers or codes the claim and its policy schedule already hold:
estimate amount (₹), days from incident to report, policy age at the incident (days since
the schedule's period start), vehicle age at the incident (years since first registration),
peril (the claim's incident type) and product (the schedule's product code, the nearest
recorded stand-in for vehicle type: the app keeps no vehicle type). A feature that a claim
does not have (no schedule loaded yet) is left out for that claim and counted as missing.

The reference (reference_v2.json) is built from the generator v2 set by
`uv run python -m scripts.monitoring.reference` and holds bin edges and shares only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

REFERENCE_FILE = Path(__file__).resolve().parent / "reference_v2.json"

NUMERIC = ("estimate_inr", "days_to_report", "policy_age_days", "vehicle_age_years")
CATEGORICAL = ("incident_type", "product_code")
FEATURES = NUMERIC + CATEGORICAL


@dataclass(frozen=True)
class ClaimFeatures:
    estimate_inr: float
    days_to_report: float
    incident_type: str
    policy_age_days: float | None = None
    vehicle_age_years: float | None = None
    product_code: str | None = None

    def get(self, name: str) -> float | str | None:
        value: float | str | None = getattr(self, name)
        return value


def features_of(
    *,
    incident_date: date,
    reported_date: date,
    incident_type: str,
    estimate_inr: Decimal | float,
    period_from: date | None = None,
    vehicle_first_registered: date | None = None,
    product_code: str | None = None,
) -> ClaimFeatures:
    """One claim's features. Used for the reference and for the window alike, so both are
    measured the same way."""
    return ClaimFeatures(
        estimate_inr=float(estimate_inr),
        days_to_report=float((reported_date - incident_date).days),
        incident_type=incident_type,
        policy_age_days=(
            float((incident_date - period_from).days) if period_from is not None else None
        ),
        vehicle_age_years=(
            round((incident_date - vehicle_first_registered).days / 365.25, 2)
            if vehicle_first_registered is not None
            else None
        ),
        product_code=product_code,
    )


@cache
def reference() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(REFERENCE_FILE.read_text("utf-8"))
    return loaded
