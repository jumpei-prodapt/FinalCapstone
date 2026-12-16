# Generator v2 at the assignment's volume (W142, W159-W162; ADR-123, ADR-124)

Run on 2026-12-15 on the owner's Mac, branch `task/datagen-v2` (based on main at f40245f).
Everything below is re-runnable from the public datasets and the seed:

```bash
uv run python -m scripts.datagen.v2 --sample evidence/datagen-v2/sample   # 35 s
uv run python -m scripts.datagen.v2.load                                   # 17 min
uv run python -m scripts.datagen.v2.measure
```

| File | What it is |
|---|---|
| [manifest.json](manifest.json) | the generator's counts, the input digests, a SHA-256 per output folder, the canary claims; the full per-file list (`files.sha256`) stays with the git-ignored output |
| [load-results.json](load-results.json) | what the app holds after the offline run: claims, documents by format, warnings, signals by code, HTTP statuses, timings, leak scan |
| [metrics.md](metrics.md), [metrics.json](metrics.json) | the fraud signals per scenario, against the public labels with baselines, and by group |
| [sample/](sample/) | the 12 claims that carry the canary identity, with their photos, documents, emails and labels |

Reproducibility: two runs with seed 20261215 wrote byte-identical files (`cmp` of the two
`files.sha256`, 4,509 files).

## 1. Counts against the assignment's table

| Row | Asked | Generated | In the app after the run |
|---|---|---|---|
| Claims, public dataset 1 | about 15,000 with fraud labels | 15,420 Kaggle claims (923 labelled fraud) + 1,000 Mendeley claims (247) + 2,600 Chennai flood claims = 19,020 | 19,020 claims (`claim:201` 19,020; none landed on another claim), 19,020 estimates |
| Policies and customers, public dataset 2 | about 1,000 detailed | 1,000 detailed policies with customers; 18,020 claim-level schedules | 19,020 schedules loaded; customers stay in the generated set |
| Damage photos, public dataset 3 | about 1,500, some reused | 1,500 JPG on 1,004 claims from 814 source pictures, 190 reused across claims | 1,500 stored; 310 reuse warnings on 190 claims, none outside the deliberate reuses |
| Scenarios | 5 with 100+ alerts | expected alerts 120, 130, 110, 140, 120 | see section 2 |
| Documents | about 1,000 | 1,000 PDF (432 image-only scans) | 1,000 stored, all read (`done`) |
| Policy wordings | 10 | 10 (generator v1) | 10 loaded |
| Emails | 2,000 | 2,000 EML | 2,000 stored |

Total: 62,560 top-level records (claims, policies, customers, estimates, photos, documents,
emails), 106,232 counting the 62,692 estimate lines instead of the estimates.

Run: reference data 123 s, intake of 19,020 claims with their files 706 s (27 claims a
second, one process, SQLite, OCR on 432 scans), 135 payouts approved and payee changes 4.5 s,
19,020 fraud checks 191 s. Fake model and embedder: no model call, so extraction, coverage,
damage and the copilot were not run (W162). These are not performance results (compare the
load test, E8).

Leak scan: the run's log (every app event) and the SQLite file were searched for the
211,245 generated personal values (names, phones, emails, addresses, licences, PAN, plates,
VINs, engine numbers, accounts, IFSC, policy numbers): 0 hits in each. The same scan over the
generated `claims.jsonl` finds 200,653, so the scan sees what it looks for.

## 2. Fraud signals (details in [metrics.md](metrics.md))

| Scenario | Expected alerts | Raised by the app on them | Notes |
|---|---:|---:|---|
| Photo-reuse ring | 120 | 120 | first holders not alerted, as designed |
| Garage inflation | 130 | 130 | the 60 honest estimates at the same garages: 0 |
| Payee change | 110 | 110 | |
| Chennai flood surge (2,600 claims) | 140 | 140 (photo reuse 70, inflation 45, payee change 25) | no other flood claim alerted; the 30 claims sharing 6 bank accounts: 0 (no rule then). Since ADR-145 they are flagged `shared_bank_account` ([shared-accounts.md](../shared-accounts.md)) |
| Staged accident | 120 | **0** | no rule on reporting delay, shared phones or young policies (ADR-123: the delay is shown, no signal). Since ADR-145, 118 of 120 are flagged `shared_phone` ([shared-accounts.md](../shared-accounts.md)) |

Recall on the injected scenarios is by construction: the generator wrote what the rules
look for. It shows the rules and the workflow at volume, not detection power.

Against the public labels (the injection ignores them):

| Kaggle, 15,420 claims, base rate 6.0% | Alert rate | Precision | Recall | Lift |
|---|---:|---:|---:|---:|
| App, any signal | 2.3% | 5.6% | 2.2% | 0.93 |
| Baseline: fault is the policy holder | 72.8% | 7.9% | 96.0% | 1.32 |
| Baseline: policy not liability-only | 67.5% | 8.5% | 96.1% | 1.42 |
| Candidate (ADR-123): late > 14 days and policy under 31 days old | 0.4% | 14.3% | 1.0% | 2.37 |

The rules do worse than every naive baseline here: they read photos, estimates and payee
history, which the public rows do not have. On the 1,000 Mendeley claims (base rate 24.7%) the
inflation rule fires on 44.7% at 27.7% precision (lift 1.12), an artefact of scaling the
source amounts against randomly drawn items (W161); incident severity alone gives lift 2.45.

Fairness (Kaggle, by area, age band and vehicle category, staged claims left out): the app's
alert rate varies from 1.6% to 2.9% across groups (max/min 1.08 by area, 1.79 by age band,
1.61 by vehicle category), with groups under 120 claims carrying a handful of alerts; the
alerts are scenario injections drawn at random, so these differences are sampling noise, not
model behaviour. Precision differs more (Sport 0.9%, Sedan 8.0%) because the base rates
differ (Sport 1.6%, Sedan 8.2% labelled fraud). The late-reporting candidate alerts Utility
vehicles at 39% and Sport at 25% (ratio 1.6). Groups are US categories (W159).

## 3. Not done

- The model stages on the volume set (needs the owner's key; W162).
- A staged-accident signal on reporting delay (shared accounts and phones are a rule since ADR-145, 2026-12-16): ADR-123 chose to show the days to report and the policy age on the claim (`tests/integration/test_claim_timing.py`) and raise no signal, so the staged claims alert only through their shared phone.
- Seeding the demo from the v2 set: the demo and tests still use the committed v1 set (W103).
- PostgreSQL: the run used SQLite.
