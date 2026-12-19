# Claims operations report: the demo seed and 2,000 volume claims (E39, ADR-179)

Run on 2026-12-19 on the owner's Mac by an agent, branch `task/ops-dashboard`, application
code as in commit 92192e5. No model key; no model call left the machine. Re-runnable:

```bash
uv run python -m scripts.monitoring.claims_run demo                 # own state: data/claims-monitoring-demo/
uv run python -m scripts.datagen.v2                                 # the v2 set (needs the public datasets, README)
uv run python -m scripts.monitoring.claims_run volume --claims 2000  # temporary SQLite file
```

`GET /monitoring/claims` read as the claims manager with the default 24-hour window. The
demo run used its own state folder, never `data/demo/` of `make demo`, and started no
server (the owner's demo on port 8001 was not touched).

Full API output: [demo-seed.json](claims-monitoring/demo-seed.json),
[demo-after-walk.json](claims-monitoring/demo-after-walk.json),
[volume.json](claims-monitoring/volume.json); run summaries
[run-demo.json](claims-monitoring/run-demo.json),
[run-volume.json](claims-monitoring/run-volume.json).

## 1. The demo seed, then the demo walk

`scripts.demo.seed` into the run's own folder, a read, then the 97 steps of the demo walk
(`make demo-check`'s scenes, in process; 0 failed), then a second read.

| Metric | Seed | After the walk |
|---|---|---|
| Claims (open, by the app's status) | 14 (14 `received`) | 14 (12 `received`, 1 `in_review`, 1 `investigation`) |
| Coverage / extraction / damage / fraud completed, open claims | 4 / 4 / 4 / 0 | 4 / 4 / 4 / 14 |
| Held items | 0 | 3: coverage `llm_unavailable` 1, damage `llm_unavailable` 1, payment `open_investigation` 1 (CL-30502, CL-30418) |
| Recommendations (latest per claim) | 1 claim: `standard_review` 1 | 14 claims: `fast_track` 1, `standard_review` 7, `refer_to_investigation` 6; fast-track rate 7.14% |
| Intake → recommendation | 1 of 14 reached | 14 of 14 reached |
| Intake → payout executed | 0 of 14 | 2 of 14 |
| Payout requests in the window | 1 (adjuster level) | 5: adjuster 4, senior adjuster 1 (1 above the adjuster's authority, 20%); 2 paid |
| Approvals waiting | 0 | 2 (adjuster 1, senior adjuster 1; CL-30418, CL-30877) |
| Approvals beyond authority / by the requester | 0 / 0 (1 approval) | 0 / 0 (4 approvals) |
| Payee changes waiting | 0 | 0 |
| Open investigations | 0 | 1 (`photo_reuse`, CL-30502) |
| Summary status | green | green |
| Read time (one request, in process) | 0.020 s | 0.013 s |

The cycle times are 0.0 h in both reads: the seed and the walk run in seconds, so the
durations show the computation working, not handling time. The held items' ages are also
0.0 h for the same reason, so no age check is amber.

**Finding (W383):** the app never moves a claim to `approved`, `paid` or `closed`: two
payouts were executed in the walk and all 14 claims are still open by status. The report
counts what the app records; "open claims" therefore includes claims already paid.

## 2. Volume: 2,000 claims of the generator v2 set

2,000 claims drawn (seed 7) from the 19,020 claims of the v2 set (public-dataset claims and
the Chennai flood surge), each with its policy schedule, filed through the API on a
temporary SQLite file (2,000 of 2,000 accepted, 38.0 s), then each claim's recommendation
computed as an adjuster (2,000 × HTTP 200, 15.7 s). No model stage ran.

| Metric | Value |
|---|---|
| Claims (open) | 2,000 (2,000 `received`) |
| Stage states | not run on all four stages for all 2,000 |
| Recommendations | 2,000 claims: `standard_review` 2,000, fast-track rate 0% (expected: no stage ran, so nothing can be fast-tracked) |
| Intake → recommendation | 2,000 reached, P50 0.01 h, P95 0.01 h (filed and recommended in one run) |
| Held, approvals, payee changes, investigations | 0 each |
| Summary status | green |
| Report read time, 3 reads | 1.06 s, 1.076 s, 1.095 s |

The read time is the number this run measures: about 1.1 s for 2,000 open claims on
SQLite on this laptop, because the stage state is computed claim by claim with the
recommendation's own rule (W384). Longer windows or more claims were not measured.

## 3. No clear value

Every log record of each run and every report it read were scanned with the harness's
canary scanner (`eval/canaries.json`, data classes only): demo run 415 texts, volume run
18,010 texts, **0 hits** in each. The reports hold counts, rates, hours, role names, reason
codes and claim ids; `tests/integration/test_claims_monitoring.py` checks the same on a
claim filed with the canary form, and that the report holds no token.

## 4. What this does not show

- Real handling times: every duration above comes from runs that finish in seconds.
- A live mix: the demo's mix is its scripted scenes; the volume mix is the rules without
  model stages.
- Who reads it in practice, or whether the thresholds fit real traffic (own assumptions,
  ADR-179); no check runs on a schedule and nobody is alerted (W169).
- PostgreSQL: both runs used SQLite.
