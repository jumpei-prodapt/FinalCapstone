# Data generator v2: public rows at the assignment's volume (W142)

Generator v1 (`scripts/datagen`) writes the small committed set the tests, eval gate and
demo use. v2 starts from the two public CSVs and the Roboflow photos and writes the
volume set into `data/synthetic_v2/` (git-ignored, about 200 MB). Nothing in `app/` reads
it; it is loaded through the API by `load.py`.

```bash
uv run python -m scripts.datagen.v2 --sample evidence/datagen-v2/sample   # about 35 s
uv run python -m scripts.datagen.v2.load       # into data/volume_v2/, fake model, ~30 min
uv run python -m scripts.datagen.v2.measure    # evidence/datagen-v2/metrics.{json,md}
```

Needs the three public datasets in `data/` (README, "Public datasets"); the CSVs are
refused if their SHA-256 differs from the README's. `--seed` (default 20261215) makes
the run reproducible: two runs with the same seed and inputs write byte-identical files
(`files.sha256` in the output lists every file). No model is called: documents and emails
come from templates (W162).

## What it writes

| File | Content |
|---|---|
| `claims.jsonl` | one line per claim, in reporting order: the claim form, the garage estimate, its photos, documents, emails and any payee change. What the loader sends; no label |
| `policies.jsonl` | one policy schedule per claim (`PUT /policy-schedules`) |
| `customers.jsonl` | the 1,000 detailed customers of the Mendeley policies |
| `photos/`, `documents/`, `emails/` | 1,500 JPG, 1,000 PDF (40% image-only scans), 2,000 EML |
| `reference/` | market rates for the v2 repair items, garage names |
| `labels/` | ground truth only, never given to the app: public fraud label, scenario and role, attributes for the fairness check (`gt_claims.jsonl`), expected alerts per scenario (`gt_scenarios.json`), every generated personal value (`known_values.txt`, for the leak scan) |
| `manifest.json`, `files.sha256` | counts, inputs with their digests, a digest per folder; every file's SHA-256 |

The committed sample in `evidence/datagen-v2/sample/` holds the twelve claims that carry
the canary identity of `eval/canaries.json` (two per scenario, two plain), with their
files, so no other personal value is committed.

## Mapping: Kaggle `fraud_oracle.csv` row to one claim and its policy

| Our field | From | How |
|---|---|---|
| `claim_id` | `PolicyNumber` | `CL-1` + the number (CL-100001 to CL-115420) |
| `policy_number` | (none) | synthetic `POL-MTR-` + 8 digits, unique |
| `incident_date` | `Month`, `WeekOfMonth`, `DayOfWeek` | that weekday in that week; December rows in 2025, others in 2026; a year earlier if the report would fall after 2026-12-13. The source `Year` (1994-96) is kept as an attribute |
| `reported_date` | `MonthClaimed`, `WeekOfMonthClaimed`, `DayOfWeekClaimed` | the same way, the next occurrence on or after the incident; the lag is exact only to the week (W160) |
| `incident_type` | (all rows are accidents) | `collision` |
| `location` | `AccidentArea` | an Indian city (Urban) or district (Rural) and a locality |
| `description` | `Fault`, `PoliceReportFiled`, `WitnessPresent` | template; damaged zone (rear, front, side) drawn at random |
| claimant | `Sex`, `AgeOfPolicyHolder` | synthetic Indian name of that sex; licence year from the age band; phone, email, address, PAN synthetic |
| `vehicle_reg`, `vin` | (none) | synthetic plate of the claimant's RTO, synthetic VIN |
| payee | (none) | the claimant's synthetic account at one of seven banks |
| estimate | `VehiclePrice` | two to five items of the damaged zone at market rate x segment factor (0.8 to 1.3) x noise (0.85 to 1.15), so normal estimates stay under the inflation ratio 1.5 by construction |
| garage | city | one of six synthetic garages per city |
| schedule: product | `BasePolicy` | All Perils: `MOTOR-PKG` + ZD-1; Collision: `PC-SAOD`; Liability: `PC-FT` (no own damage) |
| schedule: period | `Days_Policy_Accident` | starts that many days before the incident (31 to 360 for "more than 30") |
| schedule: IDV, first registration | `VehiclePrice`, `AgeOfVehicle` | IDV band in rupees, less 5% a year of age |
| `gt_fraud` (label) | `FraudFound_P` | kept as ground truth in `labels/` |
| attributes (label) | `AccidentArea`, `AgeOfPolicyHolder`, `VehicleCategory`, `VehiclePrice`, `Sex`, `Fault`, `BasePolicy`, `PoliceReportFiled`, `WitnessPresent`, `Days_Policy_Accident`, `PastNumberOfClaims`, `AddressChange_Claim`, `Year`, report lag | for the fairness check and baselines |
| not used | `Make`, `MaritalStatus`, `Age` (320 zeros; the band is used), `RepNumber`, `Deductible`, `DriverRating`, `Days_Policy_Claim`, `AgeOfVehicle` beyond IDV, `AgentType`, `NumberOfSuppliments`, `NumberOfCars`, `PolicyType` (= `VehicleCategory` + `BasePolicy`) | |

## Mapping: Mendeley `insurance_claims.csv` row to a detailed policy, customer and claim

| Our field | From | How |
|---|---|---|
| `claim_id` | row index | `CL-2` + 5 digits (CL-200001 to CL-201000) |
| `policy_number` | `policy_number` | replaced by a synthetic `POL-MTR-` number (the source number is not kept) |
| schedule: product | `policy_csl` | 100/300: `PC-SAOD`; 250/500: `PC-BUNDLE`; 500/1000: `MOTOR-PKG` |
| schedule: add-ons | `umbrella_limit`, `policy_deductable` | an umbrella limit gives ZD-1, EP-1 and CON-1; deductible 500 gives ZD-1 |
| schedule: period | (dates are 1990-2015) | starts between 2026-04-01 and 2026-10-18; the source bind date is not kept |
| customer | `age`, `insured_sex`, `insured_education_level`, `insured_occupation`, `insured_relationship`, `months_as_customer`, `policy_annual_premium`, `policy_deductable` | kept as customer attributes (premium x 20 and deductible x 5 in rupees); name, contact and address synthetic |
| `incident_type` | `incident_type` | collisions and parked car: `collision`; vehicle theft: `theft` |
| `location` | `incident_state` | NY Mumbai, SC Chennai, WV Bengaluru, VA Hyderabad, NC Kochi, PA Kolkata, OH Ahmedabad |
| `description` | `incident_type`, `incident_severity`, `collision_type`, `police_report_available`, `witnesses` | template |
| estimate | `vehicle_claim`, `collision_type` | the zone's items scaled to `vehicle_claim` x 4.276 rupees a dollar, the factor that puts the median Mendeley claim at the median market-rate estimate (an assumption about level, W160) |
| `gt_fraud` (label) | `fraud_reported` | kept as ground truth |
| not used | `capital-gains`, `capital-loss`, `insured_hobbies`, `insured_zip`, `incident_city`, `incident_location`, `incident_hour_of_the_day`, `number_of_vehicles_involved`, `property_damage`, `injury_claim`, `property_claim`, `total_claim_amount`, `auto_make`, `auto_model` | |

`bodily_injuries` chooses which claims get a hospital bill; `police_report_available` which
get a police report.

## Photos

The 814 Roboflow source images, one copy each (train holds augmented copies that the
perceptual hash would match). 1,500 JPG files on 1,004 claims: 190 are deliberate reuses
(the photo-reuse ring and the flood surge; same file, resized and recompressed, or
re-encoded), 496 are close-up crops of the claim's own picture, the rest originals. No
number plate is painted on them (v1's plate photos stay the redaction test set).

## Documents and emails

1,000 documents: 350 repair estimates, 250 repair invoices, 250 police reports (claims
whose row says a report was filed), 150 hospital bills (Mendeley claims with bodily
injuries; uploaded as `medical_report`). 40% are rendered as image-only scans read by
OCR, the rest as text PDFs. 2,000 emails: 135 payee-change requests, 600 flood
notifications, 827 first notices, 438 follow-ups. The assignment suggests an LLM for the
documents; templates were used because the owner holds the only key, a model would add
cost and non-reproducible output, and nothing measured here depends on varied prose (W162).

## The five scenarios (`scenarios.py`)

Scenario claims are drawn with the seeded generator, never by the public fraud label, so
the measurement against that label stays independent. "Expected alerts" are the claims a
reviewer should be alerted on.

| Scenario | Claims | Expected alerts | What is injected |
|---|---:|---:|---|
| Photo-reuse ring | 160 | 120 | 40 pictures, each on 4 claims; the first holder is not an alert |
| Garage inflation | 190 | 130 | 4 garages; 130 collision estimates at 1.6 to 2.5 times the market rates, 60 honest estimates at the same garages |
| Payee change | 110 | 110 | payout proposed and approved, then the account changed |
| Chennai flood surge | 2,600 (170 tagged) | 140 | 2,600 claims on 2026-12-14 (88% water damage); 70 reuse a picture of an earlier claim, 45 inflated collision estimates at 3 garages, 25 payee changes; 30 more share 6 bank accounts (labelled, no rule looks for it: W161) |
| Staged accident | 120 | 120 | 30 rings of 4: one phone and one garage per ring, reported 21 to 45 days late, no police report or witness, policy 2 to 14 days old |
