# Synthetic data generator (v1)

The volume set built from the public CSVs is generator v2: [v2/README.md](v2/README.md).
The near-real sample (realistic synthetic values, degraded scans, dense wording, varied
emails; 160 claims) is `nearreal/`: see [evidence/near-real-data.md](../../evidence/near-real-data.md).


Needs the Roboflow dataset (see the top-level README). Everything is synthetic except the photos.

```bash
uv run python -m scripts.datagen                                # into data/synthetic/
uv run python -m scripts.datagen --out tests/fixtures/synthetic # refresh the committed fixtures
```

`--photos-source DIR` points at the dataset folder when it is not under `data/`.
Ground truth is in `labels/` only: never feed it to the application, prompts or retrieval.
`manifest.json` lists the SHA-256 of every file.

## The ten wordings (ADR-104, ADR-112, ADR-113)

- `policy/`: MOTOR-PKG 2026.1 (`policy.py`, unchanged) and nine more (`wordings.py`), each as
  JSON (clauses with pages) and PDF; `reference/wordings.json` lists all ten.
- `contracts.json`: the v1 policy first, then twelve policies on the new wordings whose
  numbers are `{{policy.number#N}}` (N = 2 to 13), the N-th `policy.number` canary.
- `wording_claims/<id>/`: 18 claims on those policies (form, estimate, policy schedule page,
  police report where filed); labels in `labels/gt_coverage_wordings.json`. They are kept
  apart from `claims/`, which the v1 eval cases and fraud tests read.
- `claims/CL-30704/schedule.json`: the v1 policy's schedule page (ZD-1, no EP-1).
