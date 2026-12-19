# Demo business-flow claims: recording run, cost and canary scan (ADR-172)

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

## 5. 2026-12-19: the batch, Q1 and Q4 (ADR-179)

**Why.** Pattern B (no key, the graders' Docker demo) showed Q1, Q2 and Q4 as held. The
owner approved ADR-179 (A1 + B1, the summary flag as a body field) in the recorded-six
session and set a cap of **₹50** in the PM chat at 08:10 IST.

**How it was run.** Once, on branch `task/recorded-six` at `de0164e` (code and offline tests
committed first), from the worktree, outside the command sandbox, with the key passed to
the process only:

```
uv run --no-sync --env-file <sandbox>/.env python -m scripts.demo.record_flow \
    --state <sandbox>/demo_flow/run4-batch --cap-inr 50
```

The recorder answered every prompt the committed file already held from that file and sent
only the new ones (ADR-172's fallback rule: nothing re-recorded). Synthetic data only;
photos blurred by the gateway's redactor before sending; the one medical document sent is
the synthetic 30-page injury report of the acceptance tests (no plan-B document).

| Attempt | Time (UTC) | State | Result | Cost (measured) |
|---|---|---|---|---|
| 1 | 03:15 | `demo_flow/run4-batch`, fresh | 23 new replies, 19 reused from the committed file (not sent), 23 calls answered, 0 failed, 0 refused at the cap; every stage of the 9 batch claims completed (damage `no_photos` on CL-30704 and CL-30877) and Q4's summary completed. Committed as `batch_recording` beside the earlier replies, which are byte-for-byte unchanged | **₹0.81** (27,164 tokens in, 12,109 out) |

Total measured for this run: ₹0.81 of the ₹50 cap. One attempt; no reply edited; no prompt
or photo changed to reach an outcome.

**What the replies give (replayed with no key).**

| Scene | Recorded result |
|---|---|
| Q1 CL-30418 coverage (MOTOR-PKG 2026.1) | `accidental_external_damage` met (OD-2.1); `within_policy_period` unclear (DF-2, missing `policy_schedule`); `valid_driving_licence` unclear (EX-3, missing `driving_licence`). Same as the three live runs of 2026-12-17 |
| Q1 CL-30418 damage (3 blurred photos) | damage seen on all three (rear bumper, boot lid); estimate lines 1 and 2 `seen_in_photos`, line 3 (tail lamp) `not_seen_in_photos`, line 4 `no_visible_part`. **Unlike the three live runs of 2026-12-17, which saw no damage (W337)**; not tuned, cause not measured |
| Q2, 14 claims on the batch screen | 9 Chennai claims: every one `coverage_unclear` (schedule and licence missing; estimate too on 7); fast-track candidate **CL-60101**; 5 investigation candidates before Q3 (CL-30502, CL-30611, CL-30612, CL-30613, CL-60103), 6 after it (CL-30877) |
| Q4 CL-29915 summary (injury_handler) | 3 points, each citing pages read, none citing 7, 8 or 19; 0 dropped; `recorded_reply: true` |
| Batch damage | damage returned on 8 of the 9 batch photos (none on CL-30612) |

`make demo-check` (no key, over HTTP, its own state and port):
`demo-check: PASS: 103/103 steps as expected` (in process: 103/103 too).

**Canary scan.** `harness.leak_scan.LeakScanner.from_file()`, line by line, data classes
only:

| Scanned | Lines | Hits |
|---|---|---|
| `scripts/demo/recordings/flow_replies.json` | 326 | none |
| the walk's app log: a fresh seed with the recording, then the keyless API under `make demo-check` | 517 | none |
| the `make demo-check` report | 106 | none |
| the seed's `recorded_refs.json` (document ids and stable references) | 72 | none |
