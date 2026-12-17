"""The two documents CL-30418 lacks, as PDFs to add from the claim screen (ADR-175).

    PYTHONPATH=. .venv/bin/python -m scripts.demo.upload_samples --out <folder>

Writes `driving_licence.pdf` and `policy_schedule.pdf` with the synthetic values of the
claim's form (tests/fixtures/synthetic/claims/CL-30418/form.json, the form the demo seed
files), so the model can match them to the claim. The files hold the synthetic sensitive
values in clear, as an uploaded scan would, so the folder must be outside the repository
or under its git-ignored `data/` (for example `data/demo/uploads`). Only the paths are
printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from harness.eval_run import pdf_with_text

ROOT = Path(__file__).resolve().parents[2]
FORM = ROOT / "tests" / "fixtures" / "synthetic" / "claims" / "CL-30418" / "form.json"


def documents(form: dict[str, object]) -> dict[str, list[str]]:
    claimant = form["claimant"]
    if not isinstance(claimant, dict):
        raise SystemExit("the fixture form has no claimant")
    return {
        "driving_licence.pdf": [
            "DRIVING LICENCE (copy, synthetic)",
            f"Claim reference: {form['claim_id']}",
            f"Name: {claimant['name']}",
            f"Licence number: {claimant['licence_number']}",
            "Class of vehicle: LMV (light motor vehicle)",
            "Valid from: 2019-03-01",
            "Valid till: 2039-02-28",
            "Endorsements: none",
        ],
        "policy_schedule.pdf": [
            "POLICY SCHEDULE - PRIVATE CAR PACKAGE POLICY (synthetic)",
            f"Claim reference: {form['claim_id']}",
            f"Policy number: {form['policy_number']}",
            f"Insured: {claimant['name']}",
            f"Registration: {form['vehicle_reg']}",
            "Product: MOTOR-PKG, wording version 2026.1",
            "Period of insurance: from 2026-04-01 to 2027-03-31, both days inclusive",
            "Compulsory deductible: INR 1,000",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="outside the repo, or under data/")
    out: Path = parser.parse_args(argv).out.resolve()
    inside = out == ROOT or ROOT in out.parents
    if inside and ROOT / "data" not in (out, *out.parents):
        parser.error("--out must be outside the repository or under its data/ folder")
    out.mkdir(parents=True, exist_ok=True)
    form = json.loads(FORM.read_text("utf-8"))
    for name, lines in documents(form).items():
        (out / name).write_bytes(pdf_with_text(lines))
        sys.stdout.write(f"{out / name}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
