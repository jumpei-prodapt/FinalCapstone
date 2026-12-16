"""Generator v2 (scripts/datagen/v2): the mapping makes bodies the API accepts, the
scenarios ignore the public label, and the committed sample and manifest hold what the
evidence says. The public CSVs are not in git, so the rows here are made up."""

from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path

import pytest

from app.fraud.schemas import EstimateIn
from app.recommendation_schemas import PolicyScheduleIn
from app.schemas import ClaimForm
from scripts.datagen.common import load_canaries
from scripts.datagen.v2 import records, scenarios, sources

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "evidence" / "datagen-v2"


def kaggle_row(number: int, fraud: bool, rng: random.Random) -> dict[str, str]:
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    row = dict.fromkeys(sources.KAGGLE_COLUMNS, "none")
    row.update(
        Month=rng.choice(months),
        WeekOfMonth=str(rng.randint(1, 5)),
        DayOfWeek=rng.choice(days),
        MonthClaimed=rng.choice(months),
        WeekOfMonthClaimed=str(rng.randint(1, 5)),
        DayOfWeekClaimed=rng.choice(days),
        AccidentArea=rng.choice(["Urban", "Rural"]),
        Sex=rng.choice(["Male", "Female"]),
        Fault=rng.choice(["Policy Holder", "Third Party"]),
        VehicleCategory=rng.choice(["Sedan", "Sport", "Utility"]),
        VehiclePrice=rng.choice(list(records.PRICE_BANDS)),
        FraudFound_P="1" if fraud else "0",
        PolicyNumber=str(number),
        Days_Policy_Accident=rng.choice(list(records.DAYS_POLICY_ACCIDENT)),
        AgeOfVehicle=rng.choice(["new", "3 years", "7 years", "more than 7"]),
        AgeOfPolicyHolder=rng.choice(list(records.AGE_BANDS)),
        PoliceReportFiled=rng.choice(["Yes", "No"]),
        WitnessPresent="No",
        Year=rng.choice(["1994", "1995", "1996"]),
        BasePolicy=rng.choice(list(records.BASE_POLICY_PRODUCT)),
    )
    return row


def mendeley_row(rng: random.Random) -> dict[str, str]:
    row = dict.fromkeys(sources.MENDELEY_COLUMNS, "?")
    row.update(
        age=str(rng.randint(20, 64)),
        policy_csl=rng.choice(list(records.CSL_PRODUCT)),
        policy_deductable=rng.choice(["500", "1000", "2000"]),
        policy_annual_premium="1200.50",
        umbrella_limit=rng.choice(["0", "5000000"]),
        insured_sex=rng.choice(["MALE", "FEMALE"]),
        incident_type=rng.choice(list(records.MENDELEY_INCIDENT)),
        collision_type=rng.choice(["Rear Collision", "Side Collision", "?"]),
        incident_severity="Minor Damage",
        incident_state=rng.choice(list(records.STATE_CITY)),
        police_report_available="NO",
        witnesses="0",
        vehicle_claim=str(rng.randint(5000, 80000)),
        auto_year=str(rng.randint(1995, 2015)),
        fraud_reported=rng.choice(["Y", "N"]),
        bodily_injuries="1",
    )
    return row


def test_kaggle_week_of_month_dates() -> None:
    # The second Wednesday of March 2026 and a fifth Monday that does not exist (Feb).
    assert records.weekday_in_week(2026, 3, 2, "Wednesday") == date(2026, 3, 11)
    assert records.weekday_in_week(2026, 2, 5, "Monday") == date(2026, 2, 23)
    incident, reported, lag = records.kaggle_dates(
        {
            "Month": "Dec",
            "WeekOfMonth": "5",
            "DayOfWeek": "Wednesday",
            "MonthClaimed": "Jan",
            "WeekOfMonthClaimed": "1",
            "DayOfWeekClaimed": "Monday",
        }
    )
    assert incident.year == 2025 and reported.year == 2026
    assert (reported - incident).days == lag >= 0


def test_public_rows_map_to_bodies_the_api_accepts() -> None:
    rng = random.Random(1)  # noqa: S311 - reproducible test data
    numbers = records.Numbers(rng)
    claims = [
        records.from_kaggle(i, kaggle_row(i + 1, i % 9 == 0, rng), rng, numbers) for i in range(300)
    ]
    mrows = [mendeley_row(rng) for _ in range(100)]
    scale = records.mendeley_scale(mrows)
    claims += [records.from_mendeley(i, r, rng, numbers, scale) for i, r in enumerate(mrows)]
    claims += scenarios.flood_claims(rng, numbers, count=100)
    for claim in claims:
        form = ClaimForm.model_validate(claim.form())
        assert form.reported_date <= records.LATEST_REPORT or claim.source == "flood"
        EstimateIn.model_validate(claim.estimate(numbers.garages))
        PolicyScheduleIn.model_validate(claim.policy.schedule())
    assert len({c.claim_id for c in claims}) == len(claims)
    assert len({c.policy.policy_number for c in claims}) == len(claims)
    # Normal estimates stay under the inflation ratio (1.5) by construction.
    for claim in claims[:300]:
        market = sum(records.MARKET_RATES[name] for name, _ in claim.items)
        assert claim.total < 1.5 * market


def test_scenarios_reach_100_alerts_and_ignore_the_public_label() -> None:
    rng = random.Random(2)  # noqa: S311 - reproducible test data
    numbers = records.Numbers(rng)
    rows = [kaggle_row(i + 1, i < 600, rng) for i in range(3000)]  # 20% labelled fraud
    claims = [records.from_kaggle(i, row, rng, numbers) for i, row in enumerate(rows)]
    flood = scenarios.flood_claims(rng, numbers, count=600)
    expected = scenarios.inject(rng, claims, flood, numbers, load_canaries())
    assert set(expected) == {
        "photo_reuse_ring",
        "garage_inflation",
        "payee_change",
        "staged_accident",
        "flood_surge",
    }
    assert all(len(ids) >= 100 for ids in expected.values()), expected
    assert len(expected["flood_surge"]) == 140
    tagged = [c for c in claims if c.scenario]
    share = sum(bool(c.gt_fraud) for c in tagged) / len(tagged)
    assert 0.12 < share < 0.28  # about the 20% of the pool: not picked by the label
    for claim in claims:
        if claim.scenario == "staged_accident":
            assert (claim.reported_date - claim.incident_date).days >= 21
        if claim.scenario_role == "inflated":
            market = sum(records.MARKET_RATES[name] for name, _ in claim.items)
            assert claim.total >= 1.5 * market


def test_committed_manifest_meets_the_volume_it_claims() -> None:
    manifest = json.loads((EVIDENCE / "manifest.json").read_text("utf-8"))
    counts = manifest["counts"]
    assert counts["claims"]["kaggle"] == 15420
    assert counts["policies"]["detailed_with_customer"] == 1000
    assert counts["photos"]["files"] == 1500
    assert counts["documents"]["files"] == 1000
    assert counts["emails"]["files"] == 2000
    assert {name: s["expected_alerts"] >= 100 for name, s in counts["scenarios"].items()} == {
        name: True for name in counts["scenarios"]
    }
    assert counts["scenarios"]["flood_surge"]["expected_alerts"] == 140
    assert manifest["inputs"]["fraud_oracle.csv"]["sha256"] == sources.KAGGLE_SHA256


@pytest.fixture(scope="module")
def sample() -> list[dict[str, object]]:
    lines = (EVIDENCE / "sample" / "claims.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_sample_claims_are_valid_and_carry_only_canary_personal_values(
    sample: list[dict[str, object]],
) -> None:
    canaries = load_canaries()
    allowed = {value for values in canaries.values() for value in values}
    assert len(sample) == 12
    for record in sample:
        form = ClaimForm.model_validate(record["form"])
        EstimateIn.model_validate(record["estimate"])
        personal = [
            form.policy_number,
            form.vehicle_reg,
            form.vin,
            form.claimant.name,
            form.claimant.phone,
            str(form.claimant.email),
            form.claimant.address,
            form.payee.account_number,
            form.payee.ifsc,
        ]
        assert set(personal) <= allowed, record["claim_id"]
        change = record["payee_change"]
        if change is not None:
            assert isinstance(change, dict)
            assert change["account_number"] in allowed


def test_sample_files_are_listed_with_their_claims(sample: list[dict[str, object]]) -> None:
    listed = {
        str(item["file"]) if isinstance(item, dict) else str(item)
        for record in sample
        for key in ("photos", "documents", "emails")
        for item in record[key]  # type: ignore[attr-defined]
    }
    on_disk = {
        p.relative_to(EVIDENCE / "sample").as_posix()
        for folder in ("photos", "documents", "emails")
        for p in (EVIDENCE / "sample" / folder).glob("*")
    }
    assert listed == on_disk
