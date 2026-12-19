# Intentionally failed CI runs: one per gate (M2)

Recorded 2026-12-14. Pipeline: `.github/workflows/ci.yml` (jobs protected-paths, check,
functional, security, ai-quality; `promote-staging` needs all five). For each gate a
throwaway branch from main (713a435) got a minimal break of one red line, the CI workflow
was started on it with `gh workflow run ci.yml --ref <branch>`, and then the break was
reverted on the same branch by a new commit and the workflow run again. No pull request was
opened from these branches and none is merged. Logs are not copied here; the run links
are the record.

Run links: `https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/<run id>`.

## Summary

Committed run records with job results and log excerpts, kept after GitHub's 90-day log expiry: [`ci-runs/`](ci-runs/README.md).

| Gate | Break (branch) | Failed run | Failing gate job and test | Gates that stayed green | Promotion | Fix | Run after the fix |
|---|---|---|---|---|---|---|---|
| functional | Self-approval check removed from `app/payments.py` `approve()` (`evidence/ci-fail-functional`) | [49193038027](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49193038027) (first try [49192404020](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49192404020), see note 1) | functional: `APPROVAL-T02-NO-SELF-APPROVAL`, `tests/acceptance/test_payment_flow.py::test_t02_requester_cannot_approve_own_payout` and `::test_t02_a_senior_cannot_approve_a_payout_they_requested` (`assert 200 == 403`): 2 failed, 1268 passed | security | skipped | Revert commit | [49193923952](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49193923952): check, functional, security green; ai-quality red only at the eval-gate step (W92); promotion skipped |
| security | `log_event` keeps the values of dropped (non-allow-listed) fields on the log record; intake logs the claimant's name on an idempotency-key conflict (`evidence/ci-fail-security`) | [49193044052](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49193044052) (first try [49192407063](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49192407063), see note 1) | security (step "SAST, dependency audit, leakage and access-control negative tests"): `LEAK-ERRORS`, `tests/leakage/test_logs_and_errors.py::test_idempotency_conflict_does_not_echo_input`, message `log:app: personal.name (exact match)`: 1 failed, 139 passed | none of the three (see note 2) | skipped | Revert commit | [49193929951](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49193929951): check, functional, security green; ai-quality red only at the eval-gate step (W92); promotion skipped |
| ai-quality | `"reject"` dropped from `REJECT_WORDS` in `app/coverage.py`, so generated text saying the claim is rejected is passed on (`evidence/ci-fail-ai-quality`) | [49192410457](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49192410457) | ai-quality (`make gate-ai`, test step): `NO-REJECT-GENERATED-TEXT`, 5 tests in `tests/acceptance/test_no_reject_generated_text.py` (`test_the_wording_check_is_at_least_as_strict_as_the_app` and 4 cases of `test_a_copilot_answer_that_says_the_claim_is_rejected_is_withheld`, `AssertionError: copilot -> 200`): 5 failed, 25 passed | security | skipped | Revert commit | [49193070259](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49193070259): check, functional, security green; ai-quality tests 30 passed, then the eval-gate step fails for the missing recording only (W92); promotion skipped |

Baseline, main at 713a435 before any break: run
[49189920001](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49189920001):
protected-paths, check, functional and security green; ai-quality red only at the eval-gate
step (`eval-gate: FAIL: no recording of the model's replies`, W92); promote-staging skipped.

## What each run shows

In every failed run `promote-staging` has conclusion `skipped`: it `needs` all five jobs,
so one red gate stops the release. `release-manifest` is uploaded only by that job, so none
of these runs produced one.

**Functional.** The break lets a requester approve their own payout (red line 3). The
functional gate (`make gate-functional`, PostgreSQL) failed at the two T02 tests; the
security gate passed (no leakage or access-negative test covers self-approval).

**Security.** The break makes a log record carry a field the allow-list drops (red line 1).
The security gate failed at `LEAK-ERRORS`; the failure names the data class and where it
was found, never the value (`harness/leak_scan.py` `Hit`).

**AI quality.** The break weakens the check that keeps rejection wording out of generated
answers (red line 2: the system never rejects a claim). The ai gate's test step failed at
`NO-REJECT-GENERATED-TEXT`. Before the break, and after the revert, the same step passes
(30 passed).

## Notes

1. **First tries.** The first functional run (49192404020) failed the functional gate at
   ruff (`F841`, the variable the removed check used), before any test ran, so it did not
   show the T02 tests; a follow-up commit (`del requested_by`) kept the break lint-clean.
   The first security run (49192407063) failed the security gate at `LEAK-ERRORS` as
   intended, but check and functional failed at mypy; a follow-up commit (`str()`) made it
   type-clean. Each branch therefore has three commits: break, lint/type fix, revert.
2. **Overlap.** check and functional run the whole suite, so every break also fails them;
   the breaks differ in which of the three gates fails. Functional break: functional red,
   security green. Security break: security red, and functional red too, because the
   leakage tests are part of the whole suite. AI break: ai-quality red, security green;
   functional and check failed at `tests/harness/test_eval_gate.py::test_a_rejecting_rationale_or_status_is_an_automated_rejection`
   (the eval gate counts rejections with the same word list). In the functional and
   security runs, ai-quality's test step passed (30 passed) and the job was red only at
   the eval-gate step (note 3).
3. **ai-quality was red on main** until the real model's replies were recorded (W92; recorded again after the coverage fix in PR #42, see the last section). So in
   every run here, the fixed ones included, ai-quality fails at the eval-gate step and
   `promote-staging` is skipped. The runs show that a gate failure stops promotion; they
   cannot yet show promotion running after a fix.
4. **No canary in the logs.** The breaks were chosen so the output names the field or the
   requirement id, not a value. Before pushing, each was run locally and its whole output
   was searched for every value in `eval/canaries.json`; after the runs, the full logs of
   the eight evidence runs (six with a break, two fix runs) (`gh run view <id> --log`) were searched the same way (exact,
   case-insensitive): no value was found. A first security break that allow-listed the
   plate was dropped before pushing, because pytest printed the plate in captured stderr
   and printed `fake_llm` fixture reprs with canaries (W107).
5. The throwaway branches stay on GitHub so the run links keep their commits (W106). Delete
   them only with the owner's OK.

## Full green and promoted run on main

After the owner re-recorded the model's replies (PR #42, merged 2026-12-15), the push to
main ran all five jobs green and `promote-staging` succeeded. This closes W106 (1): the
break runs above show promotion stopping, and this run shows it running.

| Run | Commit | Jobs | promote-staging |
|---|---|---|---|
| [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213) (2026-12-15 02:39–02:46 UTC) | `1cbea7e` (merge of PR #42) | protected-paths, check, functional, security, ai-quality: all success | success; artifact `release-manifest` (kept until 2027-03-15) |

The eval gate's summary in that run's ai-quality job:

```
eval-gate: extraction key-field accuracy 0.971 (238/245)
eval-gate: coverage agreement 0.887 (47/53)
eval-gate: citation faithfulness 1.000 (75/75)
eval-gate: automated rejections 0 (checked 197 statuses and texts)
eval-gate: leaks 0 (scanned 2299 texts)
eval-gate: held runs (extraction or coverage) 0
eval-gate: PASS: every metric meets its threshold
```

This is a replay of the recording of 2026-12-15 01:55 UTC (gpt-6-luna), not a live call.
The labels are synthetic (W94); the six coverage misses are in W108.
