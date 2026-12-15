"""The two public CSVs: read, checked against the README's SHA-256, never modified."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

from scripts.datagen.common import ROOT

DATA = ROOT / "data"
KAGGLE_CSV = DATA / "fraud_oracle.csv"
MENDELEY_CSV = DATA / "insurance_claims" / "insurance_claims.csv"
PHOTOS_DIR = DATA / "Car Damages Kaggle.v1i.coco-segmentation"

# The digests the README lists (section "Public datasets"). A different file is refused, so
# a run's counts and metrics always describe the same public rows.
KAGGLE_SHA256 = "8b6aa59764ef4f8b058598d3e8f325ef3623f52f4b1cd4ef946baebb5ccfa9a6"
MENDELEY_SHA256 = "be11b9370c0cda353a4519832803d07bb90a494e91dfd9d56a85aa4093ba5378"

KAGGLE_COLUMNS = (
    "Month WeekOfMonth DayOfWeek Make AccidentArea DayOfWeekClaimed MonthClaimed "
    "WeekOfMonthClaimed Sex MaritalStatus Age Fault PolicyType VehicleCategory VehiclePrice "
    "FraudFound_P PolicyNumber RepNumber Deductible DriverRating Days_Policy_Accident "
    "Days_Policy_Claim PastNumberOfClaims AgeOfVehicle AgeOfPolicyHolder PoliceReportFiled "
    "WitnessPresent AgentType NumberOfSuppliments AddressChange_Claim NumberOfCars Year "
    "BasePolicy"
).split()
MENDELEY_COLUMNS = (
    "months_as_customer age policy_number policy_bind_date policy_state policy_csl "
    "policy_deductable policy_annual_premium umbrella_limit insured_zip insured_sex "
    "insured_education_level insured_occupation insured_hobbies insured_relationship "
    "capital-gains capital-loss incident_date incident_type collision_type incident_severity "
    "authorities_contacted incident_state incident_city incident_location "
    "incident_hour_of_the_day number_of_vehicles_involved property_damage bodily_injuries "
    "witnesses police_report_available total_claim_amount injury_claim property_claim "
    "vehicle_claim auto_make auto_model auto_year fraud_reported"
).split()


class SourceError(RuntimeError):
    """A public file is missing, changed or has other columns. Names the file only."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read(path: Path, digest: str | None, columns: list[str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise SourceError(f"missing {path.name}: see the README, section Public datasets")
    if digest is not None and sha256(path) != digest:
        raise SourceError(f"{path.name} differs from the README's SHA-256")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    missing = [c for c in columns if rows and c not in rows[0]]
    if missing:
        raise SourceError(f"{path.name} lacks columns {missing}")
    return rows


def kaggle(path: Path = KAGGLE_CSV, digest: str | None = KAGGLE_SHA256) -> list[dict[str, str]]:
    return _read(path, digest, KAGGLE_COLUMNS)


def mendeley(
    path: Path = MENDELEY_CSV, digest: str | None = MENDELEY_SHA256
) -> list[dict[str, str]]:
    return _read(path, digest, MENDELEY_COLUMNS)
