---
id: ADR-100
title: Each test has a 120 s limit (pytest-timeout, thread method) and each CI job a timeout-minutes of about three times its longest measured run
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the ci-evidence-timeouts session on 2026-12-14, choosing "承認する (Recommended)" for the values below
date: 2026-12-14
sources:
  - docs/weaknesses.md W97 (the one-off local hang this answers)
  - "command: uv run pytest -m 'not postgres' --durations=8 (2026-12-14, macOS: slowest test 19.29 s, tests/leakage/test_image_blur.py::test_photos_reach_the_model_blurred_and_without_exif; 1270 passed in 134.59 s)"
  - "command: gh run view <id> --json jobs for runs 49134041323, 49143645967, 49153731698, 49180571035, 49181374436, 49182823978, 49186061026 (2026-12-13/14: longest check 330 s, functional 404 s, security 108 s, ai-quality 26 s, protected-paths 14 s)"
  - https://github.com/pytest-dev/pytest-timeout (thread method prints every thread's stack and ends the process with os._exit(1); checked 2026-12-14)
  - "command: a test file with time.sleep(30) run under this repo's pytest config with -o timeout=3 (2026-12-14: stack printed, exit code 1, the tests after it did not run)"
revisit_when: A test legitimately needs more than 120 s, a job's measured run comes near its limit, or ai-quality starts calling the real model in CI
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
