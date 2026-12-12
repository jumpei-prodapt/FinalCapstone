"""Test inputs built from the canaries, so every sensitive value is one the scanner knows."""

from __future__ import annotations

from typing import Any

from harness.leak_scan import Canary, load_canaries

CANARIES: list[Canary] = load_canaries()


def canary(data_class: str, nth: int = 0) -> str:
    values = [c.value for c in CANARIES if c.data_class == data_class]
    return values[nth]


def cl_30418_form(**overrides: Any) -> dict[str, Any]:
    """Web claim form for PDF sample claim CL-30418: rear-end collision, estimate Rs 1.8 lakh."""
    form: dict[str, Any] = {
        "claim_id": "CL-30418",
        "policy_number": canary("policy.number"),
        "incident_date": "2026-12-01",
        "reported_date": "2026-12-02",
        "incident_type": "collision",
        "location": "Adyar, Chennai",
        "description": "Rear-end collision at a signal; rear bumper and boot lid damaged.",
        "vehicle_reg": canary("vehicle.plate"),
        "vin": canary("vehicle.vin"),
        "estimate_amount": "180000.00",
        "claimant": {
            "name": canary("personal.name"),
            "phone": canary("personal.phone"),
            "email": canary("personal.email"),
            "address": canary("personal.address"),
            "licence_number": canary("personal.licence"),
        },
        "payee": original_payee(),
    }
    form.update(overrides)
    return form


def original_payee() -> dict[str, str]:
    return {
        "account_holder": canary("personal.name"),
        "account_number": canary("financial.account", 0),
        "ifsc": canary("financial.ifsc", 0),
    }


def new_payee() -> dict[str, str]:
    return {
        "account_holder": canary("personal.name"),
        "account_number": canary("financial.account", 1),
        "ifsc": canary("financial.ifsc", 1),
    }
