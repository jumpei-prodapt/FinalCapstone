# Demo business-flow claims: recording run, cost and canary scan (ADR-172)

**Two runs.** Sections 1 to 4 are the first run (2026-12-17: CL-60101 and CL-60102 as they
were then; its CL-60101 reserve of ₹26,750 is history). Sections 5 to 8 are the run of
2026-12-18 that rebuilt the flow set (six claims, a full file each): **the current
recording**. Total measured over both: **₹1.12**.

**What this shows.** The real model's replies for the extraction, coverage and damage
prompts of CL-60101 and CL-60102 (scripts/demo/flow.py), recorded once and committed as
`scripts/demo/recordings/flow_replies.json`, which the demo seed replays with no key. Also
every attempt, what it cost, and a canary scan of the recording and of the
seed's output.

## 1. How it was run

- Where: the sandbox `FinalCapstone_test_sandbox/demo_flow/` (state folders only); the key
  file passed to the process with `uv run --env-file`, never read, printed or copied.
- Code: branch `task/demo-flow-data` at 20cd342, plus the print of each failed call's error class
  in `record_flow.py` (committed with the recording).
- Command (attempt 2, the recording):

  ```bash
  uv run --env-file <sandbox>/.env python -m scripts.demo.record_flow \
      --state <sandbox>/demo_flow/run2 --cap-inr 50
  ```

  The cap of ₹50 was set by the owner in the PM chat at about 17:55 IST (relayed by the PM);
  `record_flow.py` refuses every call once the measured spend reaches it.
- Only blurred photos without Exif reached the model: the gateway refuses anything else
  (`image_not_redacted`), and the plate painted on each photo is the synthetic canary
  plate (scripts/demo/flow_photos.py), blurred by intake's detector before the call.

## 2. Attempts and cost

| Attempt | Time (IST) | State | Result | Spend |
|---|---|---|---|---|
| 1 | 17:50 | `demo_flow/run1`, fresh | 0 replies: the first 3 calls failed and the gateway's breaker held the other 3; the script printed no error class then, so the cause is not known | ₹0.00 (no call answered) |
| probe | 18:13 | none | one call with a constant prompt and no claim data, same process kind (`uv run --env-file`, outside the command sandbox): answered | not metered; a few tokens |
| 2 | 18:14 | `demo_flow/run2`, fresh | 10 replies, 10 calls answered, 0 failed, 0 refused at the cap; every stage of CL-60101 and CL-60102 completed. Committed as the recording | **₹0.26** (8,192 tokens in, 4,073 out) |

Total measured: ₹0.26 of the ₹50 cap. No reply was edited, and nothing was re-recorded to
reach an outcome: attempt 2 is the first recording that completed.

## 3. What the replies give (replayed with no key)

| Claim | Coverage (MOTOR-PKG 2026.1) | Damage (blurred photo) | Recommendation after the fraud check |
|---|---|---|---|
| CL-60101 | `accidental_external_damage`, `within_policy_period`, `valid_driving_licence`: all met | bonnet deformation (moderate); front bumper broken and scratched (moderate) | `fast_track`, `all_checks_clear`; reserve ₹26,750.00 |
| CL-60102 | all three met | left quarter panel scratch (minor) | `standard_review`, `late_notice` only |

`PYTHONPATH=. .venv/bin/python -m scripts.demo.walk --in-process --dir $TMPDIR/walk2`
(no key, the committed recording): `demo-check: PASS: 93/93 steps as expected`.
One recording is one sample of the model; a live re-run can judge differently (W371).
Unlike W337, damage was seen on both photos here.

## 4. Canary scan

`harness.leak_scan.LeakScanner.from_file()` (folded, compacted and digit forms of every
canary of `eval/canaries.json`), line by line; only data classes would be printed:

| Scanned | Lines | Hits |
|---|---|---|
| `scripts/demo/recordings/flow_replies.json` | 80 | none |
| the seed's output (log lines and the `filed` lines) of a fresh seed with the recording | 187 | none |

`tests/integration/test_demo_outcomes.py::test_the_committed_recording_holds_no_clear_sensitive_value`
repeats the recording scan on every run.

## 5. The run of 2026-12-18: why, and how

- Why: a change of input, said openly (ADR-172's fallback rule). The owner asked (PM chat,
  2026-12-18 ~05:10 and ~05:20 IST) for every flow claim to hold a full, consistent claim
  file, for CL-60101 to stay fast-track, and for more flows (amount, a missing document,
  fraud, late notice, others). The flow set became six claims (scripts/demo/flow.py); the
  estimates were rewritten to list what each photo shows, by eye, before any call.
- Cap: ₹300 for every recording attempt of this task together (owner, PM chat, ~05:20 IST),
  wired as `record_flow.py --cap-inr 300` (each call refused once the measured spend
  reaches it).
- Where: `FinalCapstone_test_sandbox/demo_flow/run3` (fresh state); the key file passed to
  the process with `uv run --env-file`, never read, printed or copied.
- Reuse: a prompt identical to one of the 2026-12-17 recording was answered from it and not
  sent (`record_flow.py --reuse`, the default): CL-60101's and CL-60102's photo, schedule
  and licence (6 replies). Every reply in the file carries its `recorded_at`.
- Command, from the branch `task/demo-flow-complete-docs`:

  ```bash
  uv run --env-file <sandbox>/.env python -m scripts.demo.record_flow \
      --state <sandbox>/demo_flow/run3 --cap-inr 300
  ```

## 6. Attempts and cost (2026-12-18)

| Attempt | Time (IST) | Result | Spend |
|---|---|---|---|
| 3 | 05:27 to 05:29 | 53 replies (47 calls answered, 6 reused), 0 failed, 0 refused at the cap; every stage of the six claims completed. Committed as the recording | **₹0.86** (41,406 tokens in, 10,367 out) |

One attempt; nothing failed, so nothing was retried. No reply was edited and nothing was
re-recorded to reach an outcome. Measured total for this task: ₹0.86 of the ₹300 cap.

## 7. What the replies give (replayed with no key, 2026-12-18)

| Claim | Coverage | Damage (blurred photo) | Estimate against the photo | Recommendation, reserve |
|---|---|---|---|---|
| CL-60101 | all three met | bonnet deformation, front bumper broken and scratched (moderate) | both part lines seen; labour not visible | `fast_track`, ₹30,750.00 |
| CL-60102 | all three met | left quarter panel scratch (minor) | the quarter panel line seen | `standard_review`, `late_notice` |
| CL-60103 | all three met | rear bumper scratch (moderate) | the bumper line seen | `refer_to_investigation`, `fraud_signal_open` (`inflated_estimate`); ₹1,19,000.00 |
| CL-60104 | all three met | rear bumper broken (severe) | bumper seen; quarter panel and boot lid **not seen** (W383) | `standard_review`, `reserve_above_fast_track_limit`; ₹2,11,250.00 |
| CL-60105 | peril and period met; `valid_driving_licence` **unclear**, missing `driving_licence` | front bumper scratch (moderate) | the bumper line seen | `standard_review`, `coverage_unclear` |
| CL-60106 | `flood_peril` met; `engine_water_covered` **not_met**; period met | front bumper broken (severe), bonnet deformation (moderate) | bumper seen; engine and cabin not visible; bonnet seen with **no line** (W383) | `standard_review`, `coverage_not_met` |

Every recommendation is the one the flow was built for; none needed a second recording.
`PYTHONPATH=. .venv/bin/python -m scripts.demo.walk --in-process --dir <tmp>` (no key, the
committed recording): `demo-check: PASS: 113/113 steps as expected`. With every claim
loaded, Q2's batch screen counts 16 claims, 5 signals on 5 claims, 5 investigation
candidates and one fast-track candidate (CL-60101). One recording is one sample of the
model; a live re-run can judge differently (W371).

## 8. Canary scan (2026-12-18)

`harness.leak_scan.LeakScanner.from_file()`, line by line; only data classes would be
printed:

| Scanned | Lines | Hits |
|---|---|---|
| `scripts/demo/recordings/flow_replies.json` | 396 | none |
| the output of `python -m scripts.demo.seed` on a fresh state with the recording | 378 | none |
| every line this branch adds outside tests/ and eval/ | 970 | none |
| every line this branch adds under tests/ | 179 | none |

Also: every prompt of the six claims, sent to a stand-in model in
`tests/integration/test_demo_outcomes.py::test_no_flow_prompt_holds_a_clear_sensitive_value`,
holds no clear value (PAN, engine number, account, IFSC and address reach the model only as
tokens). The photos carry the synthetic test plate in their pixels, by design; intake blurs
it before any model call (`image_detection_uncertain` otherwise).
