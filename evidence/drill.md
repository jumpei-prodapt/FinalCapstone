# Bad-release incident and recovery drill

Run on 2026-12-15 from 05:15 to 05:17 IST (23:45 to 23:47 UTC on 2026-12-14), on a local
SQLite database in `data/drill/`, never on shared data. Design: [ADR-116](../docs/adr/ADR-116-bad-release-drill.md).
Raw record: [drill/drill-run.json](drill/drill-run.json) (every step, its wall-clock times
and commit, before and after for each affected claim). Every number below comes from that
file or from the commands in §6. No real API was called.

## 1. Summary

A catalogue release shortened the flood catalogue's EX-2 condition ("engine water damage
is excluded unless an add-on on the schedule gives the cover back") and lost the buy-back.
Flood claims whose policy has engine protection (EP-1) or EV battery protection (EVB-1)
were judged `not_met` on EX-2. A consistency monitor found it 6 seconds after the release.
The rollback (git revert and a restart on the reverted code) took 10 seconds. A first
attempt failed (§5), and that failure is part of those 10 seconds. From stored rows only,
7 claims were identified as affected. All 7 were reprocessed, 3 results changed back, and
verification passed with no failure. No claim was rejected, no payout moved, and no
canary value leaked.

| Measure | Result |
|---|---|
| Rollback, start to end (target ≤ 15 min) | **10 s** (05:16:25 → 05:16:35 IST); 15 s from detection, 21 s from the release |
| Affected claims identified | **7 of 28** assessed; both methods agree (§3) |
| Reprocessed | 7 of 7; results changed on 3 (CL-41001, CL-41003, CL-41004) |
| Verification | passed: 0 failures; 7 of 7 checked against the wording-set labels |
| Red lines | 0 claims rejected (all 28 `received`); payment requests unchanged (1, `approved`, on an unaffected claim); 0 `payment.*` audit actions since the release; audit hash chain verifies; 0 canary hits in every step's prompts and logs |

These times are for one operator running a scripted runbook on one laptop, with the
monitor run by hand straight after the bad results. They do not include paging a person,
diagnosis by someone who does not know the fault, a CI/CD redeploy, or the interval of a
scheduled monitor. Production recovery time was not measured.

## 2. Timeline

IST (UTC+05:30). "Commit" is the code each step ran on.

| Time (IST) | Event | Commit | Evidence |
|---|---|---|---|
| 05:15:14–05:15:17 | Local database seeded on the good release: demo data, then the 18 wording-set claims (CL-41001..41018) with their schedule and estimate pages, 28 claims in all. No model run. | 466f019 | `seed`, `mark:good` |
| 05:15:22 | Bad release committed: EX-2 statement and guidance shortened, `PROMPT_VERSION` left at `coverage-v2` | 124ea9c (now 8e68048, §5) | `git show 8e68048` |
| 05:15:22–05:15:47 | Pre-release tests on the bad commit: the coverage and wording tests pass (99 passed) | 124ea9c | `pytest tests/unit tests/integration -k "coverage or wording"` |
| 05:15:52–05:15:58 | AI eval gate on the bad commit: red, with the **same** output as on the good commit (31 coverage prompts with no recorded reply). No signal. | 124ea9c | [drill/eval-gate-on-bad-release.txt](drill/eval-gate-on-bad-release.txt), [drill/eval-gate-on-good-release.txt](drill/eval-gate-on-good-release.txt) |
| **05:16:14** | **Release** (deploy mark): EX-2 is the only condition whose hash differs from the good release | 124ea9c | `mark:release` |
| 05:16:14–05:16:16 | Adjusters' queue processed: coverage and recommendation on all 28 claims | 124ea9c | `process` |
| **05:16:16** | **First bad result**: CL-41001, CL-41003, CL-41004 assessed `not_met` on EX-2 | 124ea9c | `verify.first_bad_result_utc` |
| **05:16:20** | **Detection**: the monitor reports 3 findings, each a `not_met` on EX-2 while the policy's schedule record lists EP-1 or EVB-1 | 124ea9c | `monitor` (exit 1) |
| **05:16:25** | **Rollback start** | 124ea9c | `mark:rollback_start` |
| 05:16:26 | First rollback attempt fails: the running catalogue still differs from the good one | a72434d | `mark:rollback_end` (first) |
| **05:16:35** | **Rollback end**: revert committed, the new process's catalogue equals the good release's | 765f44e | `mark:rollback_end` (second) |
| 05:16:41–05:16:42 | **Affected claims identified**: 7 (§3) | 765f44e | `identify` |
| 05:16:42–05:16:44 | **Reprocessing done**: coverage, then recommendation, for the 7 | 765f44e | `reprocess` |
| **05:16:44–05:16:45** | **Verification passed**: 0 failures (§4) | 765f44e | `verify` (exit 0) |

## 3. How the affected claims were found

The system could not tell from its version stamps which release made a result. Every
assessment carries `prompt_version = coverage-v2` and the same model and wording stamps on
both sides of the release (W133). The closest honest methods use stored rows only, and
both were run:

1. **By statement.** Each coverage result row stores the condition statement as it was
   sent. A row for a changed condition whose statement is not the running catalogue's was
   made under another catalogue. Which conditions changed comes from the deploy marks
   (a hash of each condition's clause, statement, guidance and add-ons), not from knowing
   the fault.
2. **By window.** These are assessments created between the release mark (05:16:14) and
   the end of the rollback (05:16:35) that checked a changed condition. Their whole prompt
   changed, so every condition in them is suspect, including those whose result did not
   change.

| Method | Assessments checked | Claims found |
|---|---|---|
| By statement | 28 | CL-30704, CL-41001, CL-41002, CL-41003, CL-41004, CL-41005, CL-41006 |
| By window | 28 | the same 7 |

The other 21 claims (collision, fire, theft, vandalism, and the fire-and-theft-only cover
CL-41007, which is judged on DF-3) never sent the EX-2 condition, so their prompts were
the same on both releases. Limits: the statement method misses a change to guidance only,
because guidance is not stored. The window method relies on the deploy times and the
database clock, and was run with no request in flight across the deploy.

## 4. Before and after, per affected claim

"Before" is the latest result under the bad release. "After" is the result after
reprocessing on the rolled-back code. The label is the wording set's expected EX-2 result
(`tests/fixtures/synthetic/labels/`). Claim status was `received` throughout, and none of
the 7 claims has a payment request.

| Claim | Product, add-ons on the schedule | EX-2 before | EX-2 after | Label | Recommendation before → after |
|---|---|---|---|---|---|
| CL-41001 | PC-SAOD, ZD-1 EP-1 CON-1 RSA-1 | **not_met** | met | met | standard_review, reason `coverage_not_met` → standard_review, no coverage reason |
| CL-41003 | MOTOR-PKG, ZD-1 EP-1 | **not_met** | met | met | standard_review, `coverage_not_met` → standard_review, no coverage reason |
| CL-41004 | PC-EV, ZD-1 EVB-1 | **not_met** | met | met | standard_review, `coverage_not_met` → standard_review, no coverage reason |
| CL-41002 | PC-SAOD, ZD-1 | not_met | not_met | not_met | standard_review, `coverage_not_met` (unchanged) |
| CL-41005 | PC-EV, RSA-1 | not_met | not_met | not_met | standard_review, `coverage_not_met` (unchanged) |
| CL-30704 | MOTOR-PKG, ZD-1 | not_met | not_met | not_met | standard_review, `coverage_not_met` (unchanged) |
| CL-41006 | PC-SAOD, ZD-1 EP-1 CON-1 RSA-1 (no water damage shown) | met | met | met | standard_review, `coverage_unclear` (unchanged) |

The other conditions of these claims (flood peril, policy period) did not change.

The recommendation is `standard_review` both before and after, because the drill does not
run extraction or photo damage, and a stage that did not run never counts as "no problem"
(ADR-060). What the bad release changed is the reason list: three claims carried a
coverage finding (an EX-2 exclusion) that was wrong. An adjuster acting on it could have
told a customer that engine protection does not cover the loss. The recommendations made
under the bad release stay in the history, superseded by the ones made after
reprocessing, with nothing marking them as withdrawn (W136).

**Payouts.** The payment path does not read coverage results (`app/payments.py`), so the
bad results could neither move nor block a payout. There was one payment request in the
database, an approved payout on CL-30877 (a collision claim that the release did not
affect). It was the same at seed and at verification, and no `payment.*` action was
audited after the release. In production, a payout proposed on an affected claim while the
incident was open would still need its approval. Whether to re-approve it is a question
for the client (W136).

**Checks in `verify`, all passed:** each affected claim's latest assessment was made after
the rollback; no latest result row carries an old statement; the EX-2 result equals the
label for all 7; the monitor finds nothing; claim status is unchanged and within
`ClaimStatus`, which has no rejection state; recommendations are within
fast_track | standard_review | refer_to_investigation; payment requests are unchanged; the
audit chain verifies; the leak scan finds 0 hits.

**Leaks.** In every step, the prompts that reached the model and every log record were
scanned for the canaries of `eval/canaries.json` and for the drill's own policy numbers:
0 hits. The committed evidence files were scanned the same way: 0 hits.

## 5. What went wrong in the drill itself

1. **The rollback command failed and looked like it had worked.** `git revert --no-edit
   124ea9c -q` failed, because `-q` is not a revert option. It was chained with `;`, so
   the following `git commit --amend` still ran and gave the *bad* commit a revert
   message: a commit called "Revert …" that still held the bad code. The `rollback_end`
   mark caught it (the catalogue hash still differed). The bad commit's message was
   restored and a real revert made, 8 s later. Because of the amend, the deployed commit
   124ea9c now appears in the branch as 8e68048. The tree is the same (`e395234c`; check
   it with `git rev-parse 8e68048^{tree}`). Lesson: a rollback must be one scripted step
   that checks what is running before it reports success.
2. **The pre-release gates could not catch it.** The coverage and wording tests passed,
   because no test reads EX-2's statement or guidance. The AI gate was already red on main
   with the same output (31 coverage prompts without a recording, waiting for the owner's
   re-record), so it gave the same answer for the good and the bad release (W134).
3. **The detector was written for the drill, by someone who knew the fault.** The monitor
   rule (a `not_met` on a condition whose buy-back add-on is on the policy record) is
   generic over buy-back conditions, but nothing in the app runs it on a schedule (W135).
   It was run by hand 3 s after processing ended, so the 6 s detection time measures the
   runbook, not a production monitor.
4. **The model is a stand-in.** It follows each statement literally (W137). With the
   shortened statement and the add-on list still in the prompt, the real model might
   answer differently. That run is the owner's (§7).
5. **Policy numbers.** `eval/canaries.json` has one policy-number canary, so the demo seed
   skips the wording set's policies 2–13. The drill gives them synthetic numbers in the
   canary's shape (`POL-MTR-CANARY-8802`…`8813`) and adds them to its leak scan.

## 6. Re-run it

From the branch tip, with no key needed (about one minute). `8e68048` is the bad release.

```bash
export UV_CACHE_DIR=$TMPDIR/uvcache DEMO_DIR=$PWD/data/drill-rerun
uv run python -m scripts.drill seed
git show 8e68048 -- app/coverage.py | git apply
uv run python -m scripts.drill mark release
uv run python -m scripts.drill process
uv run python -m scripts.drill monitor          # exit 1: the findings are the detection
uv run python -m scripts.drill mark rollback_start
git show 8e68048 -- app/coverage.py | git apply -R
uv run python -m scripts.drill mark rollback_end   # conditions_differing_from_good: []
uv run python -m scripts.drill identify
uv run python -m scripts.drill reprocess
uv run python -m scripts.drill verify           # exit 0, failures: []
```

Each step prints its record as JSON and appends it to `$DEMO_DIR/drill.json`. The app's
log lines go to stderr. The eval gate comparison:
`git show 8e68048:app/coverage.py > app/coverage.py && uv run python -m harness.eval_gate; git checkout app/coverage.py`.

## 7. Step left for the owner (optional)

The owner can confirm that the real model also excludes under the bad statement. It is the
same as §6, in a shell where `OPENAI_API_KEY` is set, with `DRILL_MODEL=real`. The drill
never reads the key; the gateway uses it as in production.

```bash
export DRILL_MODEL=real DEMO_DIR=$PWD/data/drill-real   # OPENAI_API_KEY already set by the owner
# then the commands of §6
```

The run makes 35 coverage calls (28 in `process`, 7 in `reprocess`) and no other model
call. Measured with the stand-in, the coverage prompts total 140,671 characters for the 28
claims and 42,920 for the 7 flood claims: 183,591 characters, about 46,000 input tokens
at an assumed 4 characters a token. At gpt-6-luna's listed USD 0.10 per million input
tokens and USD 0.50 per million output tokens ([business-case.md](../docs/business-case.md)
§4.1), and an assumed 200 output tokens a call, that is about USD 0.008, under USD 0.02
even at twice the size. `verify` compares with labels, so if the real model's answers
differ from the labels for unrelated reasons, it reports that as a failure.

## 8. What production would add

- **A stamp on every assessment**: a hash of the exact prompt template and catalogue,
  computed (as the drill's deploy marks are) rather than typed. Reprocessing then selects
  "stamp is not current" instead of a time window (W133).
- **Automated rollback**: a scheduled monitor (this invariant, plus rates per condition
  and product) that pages someone and can roll back to the last good artifact on its own,
  with the same check of what is running afterwards that caught §5.1 (W135).
- **Gates that block**: the AI gate green and required before promotion. CL-40007
  (`add_on_overrides`, EP-1) is the eval case that should catch this release once
  re-recorded (W134; not measured). Canary claims run right after each deploy.
- **A reprocessing job**: re-run affected claims by stamp, in the background, with
  progress and a record per claim; superseded results and recommendations marked with the
  incident reference (W136); notify the adjusters of claims whose result changed.
