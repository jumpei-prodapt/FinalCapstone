"""Public rows to claims, policies and customers (the mapping table in README.md).

A Kaggle row becomes one claim on its own policy (the row has a policy number and the
policy's type, deductible and age). A Mendeley row becomes one detailed policy with its
customer and the incident the row describes. The public labels are kept as ground truth,
apart from what the application reads.
"""

from __future__ import annotations

import calendar
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median
from typing import Any

from scripts.datagen.v2 import identity

TODAY = date(2026, 12, 15)
LATEST_REPORT = date(2026, 12, 13)  # before the Chennai flood day
FLOOD_DAY = date(2026, 12, 14)

# Repair items per damaged zone and their market rates in rupees (synthetic, one mid-size
# car). The rear set is generator v1's (claims.MARKET_REFERENCE); the others are new.
ZONES: dict[str, dict[str, int]] = {
    "rear": {
        "rear bumper assembly": 48000,
        "boot lid repair and paint": 72000,
        "tail lamp unit": 24000,
        "labour and consumables": 36000,
    },
    "front": {
        "front bumper assembly": 42000,
        "bonnet repair and paint": 65000,
        "headlamp unit": 28000,
        "radiator support panel": 22000,
        "labour and consumables": 36000,
    },
    "side": {
        "door panel repair and paint": 38000,
        "outside rear view mirror unit": 9000,
        "quarter panel repair and paint": 45000,
        "side skirt": 12000,
        "labour and consumables": 36000,
    },
    "flood": {
        "engine hydrostatic lock repair": 85000,
        "wiring harness replacement": 40000,
        "interior cleaning and upholstery": 30000,
        "labour and consumables": 36000,
    },
}
MARKET_RATES = {item: rate for zone in ZONES.values() for item, rate in zone.items()}
ZONE_WORDS = {
    "rear": "rear bumper and boot lid",
    "front": "front bumper and bonnet",
    "side": "door and quarter panel",
    "flood": "engine and interior after water entry",
}

# Kaggle VehiclePrice (US dollars, 1990s) to an IDV band in rupees and a repair-cost factor
# for the car's segment. Normal estimates stay below the inflation ratio of 1.5
# (app/fraud/rules.py) by construction: segment 1.3 x noise 1.15 = 1.495.
PRICE_BANDS: dict[str, tuple[int, int, float]] = {
    "less than 20000": (300000, 500000, 0.8),
    "20000 to 29000": (450000, 700000, 0.9),
    "30000 to 39000": (650000, 900000, 1.0),
    "40000 to 59000": (850000, 1300000, 1.1),
    "60000 to 69000": (1200000, 1600000, 1.2),
    "more than 69000": (1500000, 2500000, 1.3),
}
# Kaggle BasePolicy to one of the ten synthetic wordings (scripts/datagen/wordings.py).
BASE_POLICY_PRODUCT = {
    "All Perils": ("MOTOR-PKG", "2026.1"),
    "Collision": ("PC-SAOD", "2026.1"),
    "Liability": ("PC-FT", "2026.1"),  # liability, fire and theft: no own damage
}
# Mendeley policy_csl (US split limits) to a product; an umbrella limit adds add-ons.
CSL_PRODUCT = {
    "100/300": ("PC-SAOD", "2026.1"),
    "250/500": ("PC-BUNDLE", "2026.1"),
    "500/1000": ("MOTOR-PKG", "2026.1"),
}
# Mendeley incident_state (US) to an Indian state's main city (identity.URBAN order).
STATE_CITY = {
    "NY": "Mumbai",
    "SC": "Chennai",
    "WV": "Bengaluru",
    "VA": "Hyderabad",
    "NC": "Kochi",
    "PA": "Kolkata",
    "OH": "Ahmedabad",
}
MENDELEY_INCIDENT = {
    "Multi-vehicle Collision": "collision",
    "Single Vehicle Collision": "collision",
    "Parked Car": "collision",
    "Vehicle Theft": "theft",
}
AGE_BANDS = {
    "16 to 17": 17,
    "18 to 20": 19,
    "21 to 25": 23,
    "26 to 30": 28,
    "31 to 35": 33,
    "36 to 40": 38,
    "41 to 50": 45,
    "51 to 65": 58,
    "over 65": 70,
}
DAYS_POLICY_ACCIDENT = {
    "none": (0, 0),
    "1 to 7": (1, 7),
    "8 to 15": (8, 15),
    "15 to 30": (15, 30),
    "more than 30": (31, 360),
}
_MONTH = {name: number for number, name in enumerate(calendar.month_abbr) if name}
_WEEKDAY = {name: number for number, name in enumerate(calendar.day_name)}


@dataclass
class Policy:
    policy_number: str
    product_code: str
    wording_version: str
    period_from: date
    add_ons: list[str]
    idv: int
    vehicle_first_registered: date | None
    source: str
    customer: dict[str, Any] = field(default_factory=dict)

    def schedule(self) -> dict[str, Any]:
        """The body of PUT /policy-schedules."""
        return {
            "policy_number": self.policy_number,
            "product_code": self.product_code,
            "wording_version": self.wording_version,
            "period_from": self.period_from.isoformat(),
            "period_to": (self.period_from + timedelta(days=364)).isoformat(),
            "add_ons": self.add_ons,
            "idv": f"{self.idv}.00",
            "vehicle_first_registered": (
                self.vehicle_first_registered.isoformat() if self.vehicle_first_registered else None
            ),
        }


@dataclass
class Claim:
    claim_id: str
    source: str  # kaggle | mendeley | flood
    source_row: int
    incident_date: date
    reported_date: date
    incident_type: str
    location: str
    city: str
    description: str
    person: identity.Person
    vehicle: identity.Vehicle
    payee: identity.Account
    policy: Policy
    zone: str
    garage_id: str
    items: list[tuple[str, int]]
    gt_fraud: bool | None
    attributes: dict[str, str]
    scenario: str | None = None
    scenario_role: str | None = None
    photos: list[dict[str, str]] = field(default_factory=list)
    documents: list[dict[str, str]] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    payee_change: identity.Account | None = None

    @property
    def total(self) -> int:
        return sum(amount for _, amount in self.items)

    def form(self) -> dict[str, Any]:
        """The body of POST /claims (app.schemas.ClaimForm)."""
        p = self.person
        return {
            "claim_id": self.claim_id,
            "policy_number": self.policy.policy_number,
            "incident_date": self.incident_date.isoformat(),
            "reported_date": self.reported_date.isoformat(),
            "incident_type": self.incident_type,
            "location": self.location,
            "description": self.description,
            "vehicle_reg": self.vehicle.plate,
            "vin": self.vehicle.vin,
            "estimate_amount": f"{self.total}.00",
            "claimant": {
                "name": p.name,
                "phone": p.phone,
                "email": p.email,
                "address": p.address,
                "licence_number": p.licence,
            },
            "payee": _payee(self.payee),
        }

    def estimate(self, garages: dict[str, str]) -> dict[str, Any]:
        """The body of POST /claims/{id}/estimates."""
        return {
            "garage_id": self.garage_id,
            "garage_name": garages[self.garage_id],
            "currency": "INR",
            "items": [{"item": item, "amount": f"{amount}.00"} for item, amount in self.items],
            "total": f"{self.total}.00",
        }


def _payee(a: identity.Account) -> dict[str, str]:
    return {"account_holder": a.holder, "account_number": a.account_number, "ifsc": a.ifsc}


def payee_body(a: identity.Account) -> dict[str, str]:
    return _payee(a)


def weekday_in_week(year: int, month: int, week: int, weekday: str) -> date:
    """The given weekday in the week-th week of the month (Kaggle's WeekOfMonth, 1 to 5);
    a fifth week past the month's end falls back to the last such weekday."""
    first = date(year, month, 1)
    day = 1 + (_WEEKDAY[weekday] - first.weekday()) % 7 + 7 * (week - 1)
    last = calendar.monthrange(year, month)[1]
    while day > last:
        day -= 7
    return date(year, month, day)


def kaggle_dates(row: dict[str, str]) -> tuple[date, date, int]:
    """(incident, reported, lag in days). Kaggle gives month, week of month and weekday for
    both, so the lag is exact only to the week (W160). Dates move into one policy year:
    December rows to 2025, the rest to 2026, one year earlier when the report would fall
    after LATEST_REPORT. The source year stays an attribute."""
    month = _MONTH[row["Month"]]
    year = 2025 if month == 12 else 2026
    incident = weekday_in_week(year, month, int(row["WeekOfMonth"]), row["DayOfWeek"])
    if row["MonthClaimed"] == "0" or row["DayOfWeekClaimed"] == "0":
        lag = 1
    else:
        claimed_month = _MONTH[row["MonthClaimed"]]
        claimed = weekday_in_week(
            year, claimed_month, int(row["WeekOfMonthClaimed"]), row["DayOfWeekClaimed"]
        )
        if claimed < incident:
            claimed = weekday_in_week(
                year + 1, claimed_month, int(row["WeekOfMonthClaimed"]), row["DayOfWeekClaimed"]
            )
        lag = (claimed - incident).days
    if incident + timedelta(days=lag) > LATEST_REPORT:
        incident = incident.replace(year=incident.year - 1)
    return incident, incident + timedelta(days=lag), lag


def estimate_items(
    rng: random.Random, zone: str, factor: float, noise: tuple[float, float] = (0.85, 1.15)
) -> list[tuple[str, int]]:
    """Two to all of the zone's items (labour always), each at its market rate times the
    car's factor and some noise, rounded to Rs 100."""
    items = list(ZONES[zone].items())
    labour = items[-1]
    parts = rng.sample(items[:-1], rng.randint(1, len(items) - 1))
    return [
        (name, max(100, round(rate * factor * rng.uniform(*noise) / 100) * 100))
        for name, rate in [*parts, labour]
    ]


def _description(zone: str, fault: str, locality: str, police: bool, witness: bool) -> str:
    how = {
        "rear": "Hit from behind",
        "front": "Front collision",
        "side": "Side impact",
        "flood": "Vehicle caught in flood water",
    }[zone]
    who = "by another vehicle" if fault == "Third Party" else "while the insured was driving"
    extra = []
    if police:
        extra.append("Police report filed.")
    if witness:
        extra.append("A witness was present.")
    return f"{how} {who} near {locality}; {ZONE_WORDS[zone]} damaged. {' '.join(extra)}".strip()


class Numbers:
    """Unique synthetic policy numbers and garages, from one seeded generator."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self._used: set[str] = set()
        self.garages: dict[str, str] = {}
        self._city_garages: dict[str, list[str]] = {}

    def policy_number(self) -> str:
        while True:
            value = f"POL-MTR-{self.rng.randint(10_000_000, 99_999_999)}"
            if value not in self._used:
                self._used.add(value)
                return value

    def garage(self, city: str) -> str:
        """One of six garages per city or district."""
        pool = self._city_garages.setdefault(city, [])
        if len(pool) < 6:
            garage_id = f"GAR-{1001 + len(self.garages)}"
            self.garages[garage_id] = f"{city.split()[0]} Motor Works {len(pool) + 1}"
            pool.append(garage_id)
            return garage_id
        return self.rng.choice(pool)

    def named_garage(self, garage_id: str, name: str) -> str:
        self.garages[garage_id] = name
        return garage_id


def from_kaggle(index: int, row: dict[str, str], rng: random.Random, n: Numbers) -> Claim:
    incident, reported, lag = kaggle_dates(row)
    age = AGE_BANDS.get(row["AgeOfPolicyHolder"], 35)
    person = identity.person(rng, row["Sex"], row["AccidentArea"], incident.year - age)
    rto = next((u[2] for u in (*identity.URBAN, *identity.RURAL) if u[0] == person.city), "TN 09")
    idv_low, idv_high, factor = PRICE_BANDS[row["VehiclePrice"]]
    low, high = DAYS_POLICY_ACCIDENT[row["Days_Policy_Accident"]]
    product, version = BASE_POLICY_PRODUCT[row["BasePolicy"]]
    add_ons = ["ZD-1"] if row["BasePolicy"] == "All Perils" else []
    vehicle_age = {"new": 0, "2 years": 2, "3 years": 3, "4 years": 4, "5 years": 5}.get(
        row["AgeOfVehicle"], {"6 years": 6, "7 years": 7}.get(row["AgeOfVehicle"], 9)
    )
    policy = Policy(
        policy_number=n.policy_number(),
        product_code=product,
        wording_version=version,
        period_from=incident - timedelta(days=rng.randint(low, high)),
        add_ons=add_ons,
        idv=round(rng.randint(idv_low, idv_high) * (0.95**vehicle_age) / 1000) * 1000,
        vehicle_first_registered=date(incident.year - vehicle_age, rng.randint(1, 12), 1),
        source="kaggle",
    )
    zone = rng.choice(("rear", "front", "side"))
    locality = person.address.split(", ")[1]
    return Claim(
        claim_id=f"CL-{100000 + int(row['PolicyNumber'])}",
        source="kaggle",
        source_row=index,
        incident_date=incident,
        reported_date=reported,
        incident_type="collision",
        location=f"{locality}, {person.city}",
        city=person.city,
        description=_description(
            zone,
            row["Fault"],
            locality,
            row["PoliceReportFiled"] == "Yes",
            row["WitnessPresent"] == "Yes",
        ),
        person=person,
        vehicle=identity.vehicle(rng, rto),
        payee=identity.account(rng, person.name),
        policy=policy,
        zone=zone,
        garage_id=n.garage(person.city),
        items=estimate_items(rng, zone, factor),
        gt_fraud=row["FraudFound_P"] == "1",
        attributes={
            "area": row["AccidentArea"],
            "age_band": row["AgeOfPolicyHolder"],
            "vehicle_category": row["VehicleCategory"],
            "vehicle_price": row["VehiclePrice"],
            "sex": row["Sex"],
            "fault": row["Fault"],
            "base_policy": row["BasePolicy"],
            "police_report": row["PoliceReportFiled"],
            "witness": row["WitnessPresent"],
            "days_policy_accident": row["Days_Policy_Accident"],
            "past_claims": row["PastNumberOfClaims"],
            "address_change": row["AddressChange_Claim"],
            "source_year": row["Year"],
            "report_lag_days": str(lag),
        },
    )


def mendeley_scale(rows: list[dict[str, str]]) -> float:
    """Rupees per Mendeley vehicle_claim dollar, chosen so that the median Mendeley claim
    costs what the median market-rate estimate costs (ratio 1.0 at the median). An
    assumption about level, not an exchange rate (W160)."""
    market = median(sum(z.values()) for name, z in ZONES.items() if name != "flood")
    return market / median(int(r["vehicle_claim"]) for r in rows)


def from_mendeley(
    index: int, row: dict[str, str], rng: random.Random, n: Numbers, scale: float
) -> Claim:
    city = STATE_CITY.get(row["incident_state"], "Chennai")
    entry = next(u for u in identity.URBAN if u[0] == city)
    age = int(row["age"])
    period_from = date(2026, 4, 1) + timedelta(days=rng.randint(0, 200))
    incident = min(period_from + timedelta(days=rng.randint(1, 300)), LATEST_REPORT)
    reported = min(incident + timedelta(days=rng.choice((0, 0, 1, 1, 2, 3, 5))), LATEST_REPORT)
    person = identity.person(rng, row["insured_sex"], "Urban", incident.year - age)
    product, version = CSL_PRODUCT[row["policy_csl"]]
    add_ons = ["ZD-1", "EP-1", "CON-1"] if int(row["umbrella_limit"]) > 0 else []
    if row["policy_deductable"] == "500" and "ZD-1" not in add_ons:
        add_ons.append("ZD-1")
    incident_type = MENDELEY_INCIDENT[row["incident_type"]]
    zone = {"Rear Collision": "rear", "Front Collision": "front", "Side Collision": "side"}.get(
        row["collision_type"], rng.choice(("rear", "front", "side"))
    )
    target = int(row["vehicle_claim"]) * scale
    base = estimate_items(rng, zone, 1.0, (1.0, 1.0))
    ratio = target / sum(a for _, a in base)
    items = [(name, max(100, round(amount * ratio / 100) * 100)) for name, amount in base]
    policy = Policy(
        policy_number=n.policy_number(),
        product_code=product,
        wording_version=version,
        period_from=period_from,
        add_ons=add_ons,
        idv=max(300000, round(int(row["vehicle_claim"]) * scale * 4 / 1000) * 1000),
        vehicle_first_registered=date(int(row["auto_year"]) + 11, 6, 1),
        source="mendeley",
        customer={
            "age": row["age"],
            "sex": row["insured_sex"],
            "education": row["insured_education_level"],
            "occupation": row["insured_occupation"],
            "relationship": row["insured_relationship"],
            "months_as_customer": row["months_as_customer"],
            "annual_premium_inr": round(float(row["policy_annual_premium"]) * 20),
            "deductible_inr": int(row["policy_deductable"]) * 5,
        },
    )
    locality = rng.choice(entry[4])
    return Claim(
        claim_id=f"CL-{200001 + index}",
        source="mendeley",
        source_row=index,
        incident_date=incident,
        reported_date=reported,
        incident_type=incident_type,
        location=f"{locality}, {city}",
        city=city,
        description=(
            f"{row['incident_type']} ({row['incident_severity'].lower()}) near {locality}."
            if incident_type == "theft"
            else _description(
                zone,
                "Third Party" if row["incident_type"] == "Multi-vehicle Collision" else "",
                locality,
                row["police_report_available"] == "YES",
                int(row["witnesses"]) > 0,
            )
        ),
        person=person,
        vehicle=identity.vehicle(rng, entry[2]),
        payee=identity.account(rng, person.name),
        policy=policy,
        zone=zone,
        garage_id=n.garage(city),
        items=items,
        gt_fraud=row["fraud_reported"] == "Y",
        attributes={
            "area": "Urban",
            "age_band": next(
                (band for band, mid in AGE_BANDS.items() if abs(mid - age) <= 4), "over 65"
            ),
            "vehicle_category": "Sedan",
            "sex": row["insured_sex"].title(),
            "severity": row["incident_severity"],
            "incident_type": row["incident_type"],
            "police_report": row["police_report_available"],
            "bodily_injuries": row["bodily_injuries"],
            "report_lag_days": str((reported - incident).days),
        },
    )
