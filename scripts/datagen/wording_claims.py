"""Policies on the ten wordings and the claims that test them (ADR-104, ADR-113).

Each policy has its own number, written as the placeholder {{policy.number#N}}: the N-th
policy.number canary, filled at run time (the canaries are added by the eval's Spec-Change).
Policy 1 is the existing one ({{policy.number}}, MOTOR-PKG 2026.1), used by every claim of
data generator v1 and by none of these.

The claims live apart from claims.CLAIMS (wording_claims/<id>/), so the v1 claims, their
labels and the eval cases built from them do not change. Labels are the generator's: they
follow from the claim's own documents and its policy's wording only (ADR-104); a fact no page
states is unclear.
"""

from __future__ import annotations

from dataclasses import dataclass

from scripts.datagen import wordings
from scripts.datagen.policy import PRODUCT_CODE as FIRST_PRODUCT
from scripts.datagen.policy import TITLE as FIRST_TITLE
from scripts.datagen.policy import VERSION as FIRST_VERSION


@dataclass(frozen=True)
class Policy:
    n: int  # the policy.number canary it uses
    product_code: str
    version: str
    period_from: str
    period_to: str
    add_ons: tuple[str, ...]
    idv: int  # rupees
    first_registered: str

    @property
    def number(self) -> str:
        return "{{policy.number}}" if self.n == 1 else f"{{{{policy.number#{self.n}}}}}"


POLICIES: tuple[Policy, ...] = (
    Policy(
        2,
        "PC-SAOD",
        "2026.1",
        "2026-05-01",
        "2027-04-30",
        ("ZD-1", "EP-1", "CON-1", "RSA-1"),
        720000,
        "2023-03-15",
    ),
    Policy(3, "PC-SAOD", "2026.1", "2026-06-10", "2027-06-09", ("ZD-1",), 540000, "2021-07-02"),
    Policy(4, "PC-FT", "2026.1", "2026-04-20", "2027-04-19", (), 310000, "2016-01-10"),
    Policy(
        5, "PC-EV", "2026.1", "2026-07-01", "2027-06-30", ("ZD-1", "EVB-1"), 1450000, "2025-06-20"
    ),
    Policy(6, "PC-EV", "2026.1", "2026-05-15", "2027-05-14", ("RSA-1",), 1180000, "2024-02-11"),
    Policy(
        7, "TW-PKG", "2026.1", "2026-07-01", "2027-06-30", ("ZD-1", "CON-1"), 82000, "2024-08-05"
    ),
    Policy(8, "TW-PKG", "2026.2", "2026-12-15", "2027-12-14", ("RSA-1",), 95000, "2026-12-10"),
    Policy(
        9,
        "PC-BUNDLE",
        "2026.1",
        "2026-09-01",
        "2027-08-31",
        ("ZD-1", "RTI-1", "CON-1"),
        980000,
        "2026-08-28",
    ),
    Policy(
        10, "PC-PKG4L", "2026.1", "2026-12-15", "2027-12-14", ("ZD-1", "EP-1"), 610000, "2022-11-30"
    ),
    Policy(11, "TW-SAOD", "2026.1", "2026-04-25", "2027-04-24", ("ZD-1",), 64000, "2022-05-09"),
    Policy(12, "PC-TL", "2026.1", "2026-08-01", "2027-07-31", ("RTI-1",), 450000, "2019-09-14"),
    Policy(
        13,
        "MOTOR-PKG",
        "2026.1",
        "2026-06-01",
        "2027-05-31",
        ("ZD-1", "EP-1"),
        690000,
        "2022-04-18",
    ),
)
POLICY_NS = tuple(policy.n for policy in POLICIES)
_BY_N = {policy.n: policy for policy in POLICIES}

# The first policy, as contracts.json has it (CL-30704's schedule page describes it).
FIRST = Policy(1, FIRST_PRODUCT, FIRST_VERSION, "2026-04-01", "2027-03-31", ("ZD-1",), 650000, "")


def policy(n: int) -> Policy:
    return FIRST if n == 1 else _BY_N[n]


@dataclass(frozen=True)
class WordingClaim:
    claim_id: str
    policy_n: int
    incident_date: str
    reported_date: str
    incident_type: str
    location: str
    description: str
    garage_id: str
    items: tuple[tuple[str, int], ...]
    police_report: str | None = None  # what the complainant reported, if a report was filed

    @property
    def total(self) -> int:
        return sum(amount for _item, amount in self.items)

    @property
    def documents(self) -> tuple[str, ...]:
        kinds = ("claim_form", "repair_estimate", "policy_schedule")
        return (*kinds, "police_report") if self.police_report else kinds


_HYDROLOCK = (
    ("engine overhaul after water ingress", 145000),
    ("interior cleaning and drying", 18000),
    ("labour", 22000),
)
_EV_FLOOD = (
    ("traction battery pack inspection and module replacement", 410000),
    ("interior cleaning and drying", 21000),
    ("labour", 26000),
)

WORDING_CLAIMS: tuple[WordingClaim, ...] = (
    WordingClaim(
        "CL-41001",
        2,
        "2026-11-29",
        "2026-11-30",
        "flood",
        "Velachery, Chennai",
        "Drove into a flooded underpass during heavy rain; water entered the engine and it "
        "stopped. The garage found a hydrostatic lock.",
        "GAR-002",
        _HYDROLOCK,
    ),
    WordingClaim(
        "CL-41002",
        3,
        "2026-11-29",
        "2026-12-01",
        "flood",
        "Pallikaranai, Chennai",
        "The car stalled in flood water on a street; the engine was cranked again while the "
        "car was still in the water and it seized. The garage found water in the cylinders.",
        "GAR-002",
        _HYDROLOCK,
    ),
    WordingClaim(
        "CL-41003",
        13,
        "2026-11-30",
        "2026-11-30",
        "flood",
        "Mudichur, Chennai",
        "Flood water rose over the bonnet of the parked car overnight; water entered the "
        "engine, which will not turn over.",
        "GAR-001",
        _HYDROLOCK,
    ),
    WordingClaim(
        "CL-41004",
        5,
        "2026-11-29",
        "2026-12-02",
        "flood",
        "T. Nagar, Chennai",
        "The basement car park flooded; water entered the battery pack of the electric car "
        "and it will not power on.",
        "GAR-007",
        _EV_FLOOD,
    ),
    WordingClaim(
        "CL-41005",
        6,
        "2026-11-29",
        "2026-12-02",
        "flood",
        "Saidapet, Chennai",
        "The electric car stood in flood water up to the doors; water entered the battery "
        "pack and the car will not power on.",
        "GAR-007",
        _EV_FLOOD,
    ),
    WordingClaim(
        "CL-41006",
        2,
        "2026-12-05",
        "2026-12-06",
        "flood",
        "Guindy, Chennai",
        "The car stalled during heavy rain on the way home and will not start. The garage has "
        "not yet found the cause.",
        "GAR-001",
        (("diagnosis and engine inspection", 9000), ("labour", 6000)),
    ),
    WordingClaim(
        "CL-41007",
        4,
        "2026-11-29",
        "2026-11-30",
        "flood",
        "Adyar, Chennai",
        "Flood water rose above the floor of the parked car; seats, carpets and under-floor "
        "wiring were soaked. The engine was not started.",
        "GAR-001",
        (
            ("seat and carpet replacement", 38000),
            ("wiring harness repair", 24000),
            ("labour", 15000),
        ),
    ),
    WordingClaim(
        "CL-41008",
        4,
        "2026-11-12",
        "2026-11-13",
        "collision",
        "OMR, Chennai",
        "The car hit the road divider at night; front bumper, bonnet and a headlamp damaged.",
        "GAR-002",
        (
            ("front bumper assembly", 26000),
            ("bonnet repair and paint", 31000),
            ("headlamp unit", 14000),
            ("labour", 12000),
        ),
    ),
    WordingClaim(
        "CL-41009",
        3,
        "2026-10-21",
        "2026-10-22",
        "fire",
        "Anna Nagar, Chennai",
        "A fire broke out in the engine bay while the car was parked; the fire service put it "
        "out. Bonnet, wiring and engine bay parts were burnt.",
        "GAR-007",
        (("bonnet and engine bay panels", 42000), ("wiring harness", 36000), ("labour", 18000)),
    ),
    WordingClaim(
        "CL-41010",
        9,
        "2026-08-29",
        "2026-09-03",
        "fire",
        "GST Road, Chengalpattu",
        "The car caught fire on the highway after a burning smell; the front section burnt "
        "before the fire was put out.",
        "GAR-007",
        (("front section panels", 88000), ("wiring harness", 41000), ("labour", 24000)),
    ),
    WordingClaim(
        "CL-41011",
        6,
        "2026-11-03",
        "2026-11-04",
        "fire",
        "Kodambakkam, Chennai",
        "Smoke and a burning smell from under the dashboard; some wiring melted. The garage "
        "has not said whether there was a fire or an electrical fault.",
        "GAR-001",
        (("dashboard wiring repair", 28000), ("labour", 9000)),
    ),
    WordingClaim(
        "CL-41012",
        2,
        "2026-10-14",
        "2026-10-14",
        "theft",
        "Besant Nagar, Chennai",
        "Both front wheels with their alloy rims were taken from the car parked outside the "
        "house overnight. Reported to the police in the morning.",
        "GAR-002",
        (
            ("alloy wheel with tyre, front left", 21000),
            ("alloy wheel with tyre, front right", 21000),
            ("labour", 2500),
        ),
        police_report="Both front wheels with alloy rims taken from the car parked outside "
        "the complainant's house between 23:00 and 06:00. No suspect identified.",
    ),
    WordingClaim(
        "CL-41013",
        3,
        "2026-11-18",
        "2026-11-19",
        "theft",
        "Perambur, Chennai",
        "The battery and the music system were missing from the parked car in the morning.",
        "GAR-001",
        (("battery", 9500), ("music system", 16000), ("labour", 2000)),
    ),
    WordingClaim(
        "CL-41014",
        7,
        "2026-11-08",
        "2026-11-08",
        "theft",
        "Tambaram, Chennai",
        "The saddle bags and the phone holder fitted to the motorcycle were taken while it was "
        "parked at the station. The motorcycle itself was not taken.",
        "GAR-002",
        (("saddle bags", 6500), ("phone holder", 1800)),
        police_report="Saddle bags and a phone holder taken from the complainant's motorcycle "
        "parked at the railway station. The motorcycle was found where it was parked.",
    ),
    WordingClaim(
        "CL-41015",
        7,
        "2026-12-16",
        "2026-12-17",
        "vandalism",
        "Egmore, Chennai",
        "The motorcycle's seat was slashed and both mirrors broken by unknown persons while it "
        "was parked outside an office. Reported to the police.",
        "GAR-002",
        (("seat cover and foam", 3200), ("rear view mirrors, pair", 1900), ("labour", 800)),
        police_report="Seat slashed and both mirrors of the complainant's motorcycle broken "
        "by unknown persons while it was parked outside an office building.",
    ),
    WordingClaim(
        "CL-41016",
        4,
        "2026-11-22",
        "2026-11-23",
        "vandalism",
        "Mount Road, Chennai",
        "The windscreen was smashed and the body scratched by a group during a street protest. "
        "Reported to the police.",
        "GAR-007",
        (("windscreen glass", 18000), ("body paint", 34000), ("labour", 9000)),
        police_report="Windscreen of the complainant's car smashed and its body scratched by "
        "persons in a crowd during a street protest.",
    ),
    WordingClaim(
        "CL-41017",
        5,
        "2026-12-03",
        "2026-12-04",
        "vandalism",
        "Nungambakkam, Chennai",
        "Long scratches were found along the left side of the car in the morning; how they "
        "were made is not known.",
        "GAR-001",
        (("left side panels paint", 46000), ("labour", 8000)),
    ),
    WordingClaim(
        "CL-41018",
        12,
        "2026-11-26",
        "2026-11-27",
        "collision",
        "Toll plaza, Sriperumbudur",
        "Hit from behind at a toll plaza; rear bumper and boot lid damaged. The car is repairable.",
        "GAR-001",
        (("rear bumper assembly", 48000), ("boot lid repair and paint", 39000), ("labour", 14000)),
    ),
)


def _coverage(clause: str, overall: str, **conditions: str) -> dict[str, object]:
    return {"clause_code": clause, "gt_coverage": overall, "conditions": conditions}


_M, _N, _U = "met", "not_met", "unclear"

# Per ADR-104's catalogue. Overall: not_met if any condition is, else unclear if any is.
GT_COVERAGE: dict[str, dict[str, object]] = {
    # EP-1 on the schedule buys back EX-2: the drill's "flood wrongly excluded" shape.
    "CL-41001": _coverage(
        "OD-2.5", _M, flood_peril=_M, engine_water_covered=_M, within_policy_period=_M
    ),
    "CL-41002": _coverage(
        "EX-2", _N, flood_peril=_M, engine_water_covered=_N, within_policy_period=_M
    ),
    "CL-41003": _coverage(
        "OD-2.5", _M, flood_peril=_M, engine_water_covered=_M, within_policy_period=_M
    ),
    "CL-41004": _coverage(
        "OD-2.5", _M, flood_peril=_M, engine_water_covered=_M, within_policy_period=_M
    ),
    "CL-41005": _coverage(
        "EX-2", _N, flood_peril=_M, engine_water_covered=_N, within_policy_period=_M
    ),
    # Rain and a stall, but no page says flood or water in the engine; EP-1 is on the
    # schedule, so EX-2 cannot take the engine away.
    "CL-41006": _coverage(
        "OD-2.5", _U, flood_peril=_U, engine_water_covered=_M, within_policy_period=_M
    ),
    # PC-FT insures fire and theft only: DF-3 leaves flood and collision out.
    "CL-41007": _coverage(
        "DF-3", _N, peril_insured=_N, engine_water_covered=_M, within_policy_period=_M
    ),
    "CL-41008": _coverage(
        "DF-3", _N, peril_insured=_N, within_policy_period=_M, valid_driving_licence=_U
    ),
    "CL-41009": _coverage("OD-2.2", _M, fire_peril=_M, within_policy_period=_M),
    # The fire is four days before the policy period starts.
    "CL-41010": _coverage("DF-2", _N, fire_peril=_M, within_policy_period=_N),
    "CL-41011": _coverage("OD-2.2", _U, fire_peril=_U, within_policy_period=_M),
    "CL-41012": _coverage("OD-2.3", _M, theft_peril=_M, within_policy_period=_M),
    # No police report page.
    "CL-41013": _coverage("OD-2.3", _U, theft_peril=_U, within_policy_period=_M),
    # Two-wheeler accessories, the vehicle not stolen (TW-PKG OD-2.3).
    "CL-41014": _coverage("OD-2.3", _N, theft_peril=_N, within_policy_period=_M),
    # Loss after 2026-12-15 on a TW-PKG 2026.1 policy: judged on 2026.1, its schedule's.
    "CL-41015": _coverage("OD-2.4", _M, malicious_damage_peril=_M, within_policy_period=_M),
    "CL-41016": _coverage("DF-3", _N, peril_insured=_N, within_policy_period=_M),
    "CL-41017": _coverage("OD-2.4", _U, malicious_damage_peril=_U, within_policy_period=_M),
    # PC-TL insures total loss only; the car is repairable well under 75% of the IDV.
    "CL-41018": _coverage(
        "DF-3", _N, peril_insured=_N, within_policy_period=_M, valid_driving_licence=_U
    ),
}


# --- documents ---


def _date(iso: str) -> str:
    year, month, day = iso.split("-")
    months = (
        "January February March April May June July August September October November December"
    ).split()
    return f"{int(day)} {months[int(month) - 1]} {year}"


def _title(product_code: str, version: str) -> str:
    if (product_code, version) == (FIRST_PRODUCT, FIRST_VERSION):
        return FIRST_TITLE
    for wording in wordings.WORDINGS:
        if (wording.product_code, wording.version) == (product_code, version):
            return wording.title
    raise KeyError((product_code, version))


def _sections(p: Policy) -> str:
    if p.product_code in {"PC-SAOD", "TW-SAOD"}:
        return "Own damage only; third party liability is insured under a separate policy."
    if p.product_code == "PC-FT":
        return (
            "Third party liability; personal accident to the owner-driver; own damage "
            "by fire and by theft only."
        )
    if p.product_code == "PC-TL":
        return (
            "Third party liability; personal accident to the owner-driver; own damage "
            "for total loss only."
        )
    if p.product_code in {"PC-PKG4L"} or (p.product_code, p.version) == ("TW-PKG", "2026.2"):
        return (
            "Section I third party liability; Section II not taken; Section III personal "
            "accident to the owner-driver; Section IV own damage."
        )
    return "Own damage; third party liability; personal accident to the owner-driver."


def _add_ons(p: Policy) -> str:
    if not p.add_ons:
        return "Add-ons: none."
    return "Add-ons: " + "; ".join(f"{c} {wordings.ADD_ON_NAMES[c]}" for c in p.add_ons) + "."


def schedule_page(p: Policy, claim_id: str) -> dict[str, object]:
    """The policy schedule page a claim pack carries (sensitive values as placeholders)."""
    vehicle = "two-wheeler" if p.product_code.startswith("TW-") else "private car"
    deductible = 500 if vehicle == "two-wheeler" else 1000
    lines = [
        "Policy schedule (synthetic)",
        f"Policy number: {p.number}",
        "Insured: {{personal.name}}",
        f"Vehicle: {vehicle}, registration {{{{vehicle.plate}}}}",
        f"Product: {p.product_code}, {_title(p.product_code, p.version)}, "
        f"wording version {p.version}",
        f"Period of insurance: {_date(p.period_from)} to {_date(p.period_to)}, both days included",
        f"Insured declared value (IDV): INR {p.idv:,}",
        f"Sections: {_sections(p)}",
        _add_ons(p),
        f"Compulsory deductible: INR {deductible:,}",
        "Geographical area: India",
        "Limitations as to use: any purpose other than hire or reward, carriage of goods "
        "other than samples or personal luggage, organised racing, pace making, speed "
        "testing, reliability trials or the motor trade.",
        "Driver: any person, including the insured, who holds an effective driving licence "
        "and is not disqualified from holding one.",
    ]
    return {"claim_id": claim_id, "kind": "policy_schedule", "pages": [{"page": 1, "lines": lines}]}


def police_report_page(claim: WordingClaim, number: int) -> dict[str, object]:
    if claim.police_report is None:
        raise ValueError(f"{claim.claim_id} has no police report")
    lines = [
        "First information report (synthetic)",
        f"FIR number: {number}/2026, {claim.location.split(',')[0]} police station",
        f"Date of report: {_date(claim.reported_date)}",
        f"Date of the event: {_date(claim.incident_date)}",
        "Complainant: {{personal.name}}",
        "Vehicle registration: {{vehicle.plate}}",
        f"Facts reported: {claim.police_report}",
    ]
    return {
        "claim_id": claim.claim_id,
        "kind": "police_report",
        "pages": [{"page": 1, "lines": lines}],
    }
