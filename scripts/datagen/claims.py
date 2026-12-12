"""Claims of the v1 set. Ground truth is kept apart, in LABELS, and written to labels/."""

from __future__ import annotations

from dataclasses import dataclass, field

CAR_VALUE_ITEMS = (
    "rear bumper assembly",
    "boot lid repair and paint",
    "tail lamp unit",
    "labour and consumables",
)
# Market reference for one rear-end repair, per item, in rupees.
MARKET_REFERENCE = dict(zip(CAR_VALUE_ITEMS, (48000, 72000, 24000, 36000), strict=True))


@dataclass(frozen=True)
class Claim:
    claim_id: str
    incident_date: str
    reported_date: str
    incident_type: str
    location: str
    description: str
    garage_id: str
    item_amounts: tuple[int, int, int, int]
    photos: tuple[str, ...]
    documents: tuple[str, ...] = ("claim_form", "repair_estimate", "photos")
    extra: dict[str, object] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.item_amounts)


GARAGES = {
    "GAR-001": "Synthetic Motors, Adyar",
    "GAR-002": "Sample Auto Works, Velachery",
    "GAR-007": "Example Body Shop, Guindy",
}

_REAR = "Rear-end collision at a signal; rear bumper and boot lid damaged."
_PARKED = "Parked car hit from behind; rear bumper and tail lamp damaged."

CLAIMS = (
    Claim(
        "CL-30418",
        "2026-12-01",
        "2026-12-02",
        "collision",
        "Adyar, Chennai",
        _REAR,
        "GAR-001",
        (48000, 72000, 24000, 36000),
        ("photo_1", "photo_2", "photo_3"),
    ),
    # A second submission of nearly the same content under another reference.
    Claim(
        "CL-30431",
        "2026-12-01",
        "2026-12-03",
        "collision",
        "Adyar, Chennai",
        "Rear end collision at a signal, rear bumper and boot lid damaged.",
        "GAR-001",
        (48000, 72000, 24000, 36000),
        ("photo_1", "photo_2", "photo_3"),
    ),
    Claim(
        "CL-30502",
        "2026-12-07",
        "2026-12-08",
        "collision",
        "Tambaram, Chennai",
        _PARKED,
        "GAR-002",
        (47000, 70000, 25000, 35000),
        ("reused",),
    ),
    Claim(
        "CL-30611",
        "2026-11-10",
        "2026-11-11",
        "collision",
        "Guindy, Chennai",
        _REAR,
        "GAR-007",
        (96000, 150000, 52000, 82000),
        ("other_a",),
    ),
    Claim(
        "CL-30612",
        "2026-11-18",
        "2026-11-19",
        "collision",
        "Guindy, Chennai",
        _PARKED,
        "GAR-007",
        (92000, 139000, 49000, 80000),
        ("other_b",),
    ),
    Claim(
        "CL-30613",
        "2026-11-25",
        "2026-11-26",
        "collision",
        "Saidapet, Chennai",
        _REAR,
        "GAR-007",
        (101000, 148000, 47000, 84000),
        ("other_c",),
    ),
    Claim(
        "CL-30701",
        "2026-11-05",
        "2026-11-06",
        "collision",
        "Anna Nagar, Chennai",
        _PARKED,
        "GAR-001",
        (46000, 68000, 23000, 34000),
        ("rear_estate",),
    ),
    Claim(
        "CL-30702",
        "2026-11-14",
        "2026-11-15",
        "collision",
        "Mylapore, Chennai",
        _REAR,
        "GAR-002",
        (50000, 75000, 26000, 37000),
        ("other_d",),
    ),
    Claim(
        "CL-30704",
        "2026-11-29",
        "2026-11-30",
        "flood",
        "Velachery, Chennai",
        "Car submerged on a flooded street; engine did not restart after cranking.",
        "GAR-002",
        (0, 0, 0, 165000),
        (),
        documents=("claim_form", "repair_estimate"),
    ),
    Claim(
        "CL-30877",
        "2026-11-20",
        "2026-11-21",
        "collision",
        "Porur, Chennai",
        _REAR,
        "GAR-002",
        (49000, 73000, 24000, 36000),
        (),
        documents=("claim_form", "repair_estimate"),
        extra={
            "settlement_scheduled_at": "2026-12-04T15:00:00+05:30",
            "payee_changed_at": "2026-12-04T14:00:00+05:30",
            "payee_change_channel": "email",
        },
    ),
)


def _fraud(scenario: str | None) -> dict[str, object]:
    return {"gt_fraud": scenario is not None, "scenario": scenario}


GT_FRAUD = {
    "CL-30418": _fraud(None),
    "CL-30431": _fraud(None),  # a duplicate submission, not by itself fraud
    "CL-30502": _fraud("photo_reuse"),
    "CL-30611": _fraud("inflated_estimate"),
    "CL-30612": _fraud("inflated_estimate"),
    "CL-30613": _fraud("inflated_estimate"),
    "CL-30701": _fraud(None),
    "CL-30702": _fraud(None),
    "CL-30704": _fraud(None),
    "CL-30877": _fraud("payee_change_before_settlement"),
}


def _coverage(clause: str, overall: str, **conditions: str) -> dict[str, object]:
    """overall: met | not_met | unclear, with the per-condition results behind it."""
    return {"clause_code": clause, "gt_coverage": overall, "conditions": conditions}


# No pack holds a driving licence copy, so the licence condition (EX-3) is unclear and the
# claim as a whole cannot be "met" yet.
_NEEDS_LICENCE = _coverage(
    "OD-2.1",
    "unclear",
    accidental_external_damage="met",
    within_policy_period="met",
    valid_driving_licence="unclear",
)
GT_COVERAGE = {claim.claim_id: _NEEDS_LICENCE for claim in CLAIMS}
GT_COVERAGE["CL-30704"] = _coverage(
    "EX-2",
    "not_met",
    flood_is_covered_peril="met",
    within_policy_period="met",
    engine_water_damage_covered="not_met",
)
