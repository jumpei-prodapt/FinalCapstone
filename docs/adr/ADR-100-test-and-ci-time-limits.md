---
id: ADR-100
title: Each test has a 120 s limit (pytest-timeout, thread method) and each CI job a timeout-minutes of about three times its longest measured run
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the ci-evidence-timeouts session on 2026-12-14, choosing "承認する (Recommended)" for the values below; the revision of 2026-12-19 (check 50, functional 55) by the owner in chat in the recorded-six / ci-test-time session on 2026-12-19, choosing "check 50 分で承認（推奨）"
date: 2026-12-14
sources:
  - docs/weaknesses.md W97 (the one-off local hang this answers)
  - "command: uv run pytest -m 'not postgres' --durations=8 (2026-12-14, macOS: slowest test 19.29 s, tests/leakage/test_image_blur.py::test_photos_reach_the_model_blurred_and_without_exif; 1270 passed in 134.59 s)"
  - "command: gh run view <id> --json jobs for runs 49134041323, 49143645967, 49153731698, 49180571035, 49181374436, 49182823978, 49186061026 (2026-12-13/14: longest check 330 s, functional 404 s, security 108 s, ai-quality 26 s, protected-paths 14 s)"
  - "command: gh run view <id> -R jumpei-prodapt/FinalCapstone --json jobs for the 25 ci runs 50390553877 to 50478639084 (2026-12-18/19, main and pull requests; checked 2026-12-19): longest check 914 s (run 50473847936 on main 5406b9c, cancelled at its 15-minute limit after pytest finished 3,007 passed in 868.24 s), longest completed check 880 s (50390553877), longest functional 1,057 s (50459132254 on 39fe304), security 187 s, ai-quality 76 s, promote-staging 7 s"
  - "command: gh api repos/jumpei-prodapt/FinalCapstone/actions/jobs/<id>/logs for the cancelled jobs (checked 2026-12-19): check cancelled at the limit on 97c01bc (50423880817, 906 s), 568da90 (50424415916, 902 s) and 5406b9c; functional on c92b9bd (50438899737, 1,206 s, pytest 2,973 passed in 1,112.93 s before the cancel); protected-paths on 97c01bc (302 s) during the setup-uv step"
  - https://github.com/pytest-dev/pytest-timeout (thread method prints every thread's stack and ends the process with os._exit(1); checked 2026-12-14)
  - "command: a test file with time.sleep(30) run under this repo's pytest config with -o timeout=3 (2026-12-14: stack printed, exit code 1, the tests after it did not run)"
revisit_when: A test legitimately needs more than 120 s, a job's longest measured run passes half of its limit (check 25 min, functional 27.5 min; the others at half of theirs), or ai-quality starts calling the real model in CI
---

## Context

A local `make check` hung once for 19 minutes with no output (W97). Neither pytest nor any
CI job had a time limit, so a hang in CI would hold the runner until GitHub's 6-hour default
and print nothing that names the hung test.

## Options

1. **No limits** (status quo): nothing to tune; a hang costs up to 6 hours and gives no stack.
2. **Job limits only** (`timeout-minutes`): CI stops in minutes, but the log still does not
   name the test, and the local loop still stalls silently.
3. **Per-test limit plus job limits**: pytest-timeout with `timeout_method = "thread"` prints
   the stack of every thread and exits with code 1; `timeout-minutes` backs it up for hangs
   outside pytest (apt, uv sync, gitleaks). Costs one dev dependency and values to keep up
   to date.
4. Per-test limit with `timeout_method = "signal"`: fails only the hung test and runs the
   rest, but a hang inside C code (OpenCV, the suspected path in W97) may never see the
   signal.

## Decision

Option 3: `timeout = 120` per test and `timeout-minutes` per job: protected-paths 5,
check 15, functional 20, security 10, ai-quality 15, promote-staging 5. The per-test limit is
about six times the slowest measured test, to allow slower CI runners; the job limits are
about three times the longest measured run, rounded up. ai-quality gets 15 rather than 2
because the eval gate will run the recorded model replies (W92). The thread method was
chosen because it still fires when the hung thread is in native code.

## Consequences

A hang fails fast and, inside pytest, names the test with its stack. The thread method ends
the whole pytest process, so the tests after the hung one do not run and the harness
plugin's end-of-session summary is not printed; the run still fails (exit code 1), so the
gate stays fail-closed. The values are measured on 2026-12-13/14 and go stale as the suite
grows (W105).

## Revision of 2026-12-19: check 50, functional 55

**Why.** The suite grew from 1,270 tests to 3,007, and since ADR-179 the demo tests seed a
batch with photo redaction. On main 5406b9c (run 50473847936) every test of `check` passed
(3,007 in 868.24 s) and the job was then cancelled at its 15-minute limit: only time ran out,
nothing failed. In the 25 runs of 2026-12-18/19 the limits cancelled `check` three times
(97c01bc, 568da90, 5406b9c) and `functional` once (c92b9bd). The same code took 617 s and
870 s on PostgreSQL on different runners. Making the tests faster without touching protected
files saved about 2 % (W385), not enough for a margin.

**Options put to the owner.** Revise these limits by this ADR's own rule (chosen); a
Spec-Change to the protected `app` fixture, which builds an app and schema for each of about
1,000 tests (about 0.1 s each, about 100 s of a local run); or pytest in parallel jobs or
workers (workflow and Makefile). The other two stay as work after the submission (W385).

**Decision.** The same rule, about three times the longest measured run, rounded up to five
minutes, on the 2026-12-18/19 runs: `check` 914 s (a lower bound, cancelled at the limit)
gives 45.7 minutes, so **50**; `functional` 1,057 s gives 52.9 minutes, so **55**. The
cancelled `functional` run on c92b9bd (1,206 s or more) is left out: it ran a version of the
demo tests that 39fe304 made faster before the merge. The 2026-12-14 values were rounded to
the nearest five (16.5 minutes became 15); this revision rounds up, as the decision text
says. Unchanged: the per-test limit of 120 s, protected-paths 5, security 10 (longest 187 s),
ai-quality 15 (longest 76 s) and promote-staging 5.

**Consequences.** A hang inside pytest still fails after 120 s with the stack of every thread,
so the per-test limit still names the hung test. A longer job limit only delays catching a
hang outside pytest (set-up steps such as `setup-uv`, which the 5-minute limit of
protected-paths cut off once on 97c01bc): up to 50 or 55 minutes instead of 15 or 20. The CI
test jobs take about 8 to 18 minutes per run (`check` 508 to 914 s, `functional` 637 to
1,057 s in these 25 runs), so a fix forward through CI takes about that long before it can
be promoted; a rollback redeploys the previous release and does not go through CI
(evidence/drill.md).
