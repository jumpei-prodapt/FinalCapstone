---
id: ADR-162
title: The payee red-line test looks for the account's four digits outside UUIDs and checks every audit target_id is a UUID or version:<n>
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
date: 2026-12-17
sources:
  - "command: python3 -c 'print(65536/17)'  # one UUID holds a given 4 digits once in ~3,855 ids (17 windows inside its 8-4-4-4-12 groups)"
  - "command: uv run pytest -q tests/unit/test_payee_digit_check.py tests/acceptance/test_payee_change.py"
revisit_when: The audit gets a target_id of another form, or a log line of the payee workflow starts carrying ids outside the id fields
reviewed: false
approved_in: payee-test-flake session chat, 2026-12-17 (owner chose option 1)
---

## Context

`test_the_workflow_puts_no_clear_value_in_responses_audit_or_logs` (red line 1) checked that the payee account's last four digits, and a wrong guess, appear in no audit row's `reason` or `target_id` and in no payee log value, by plain substring. Many `target_id`s are random UUIDs, whose hex holds a given four digits about once in 3,900 ids, so the test failed by chance with nothing leaking; PR #101 added UUID audit rows and made it fail more often. Forcing the app's UUIDs to contain the digits makes the old check fail with "not in audit" every time; over 1,000 unforced runs on SQLite the old check failed 3 times (all "not in audit") and the new one 0 times.

## Options

1. **Take standing-alone UUIDs out of `target_id` and log values before the substring check, and assert every `target_id` is None, a UUID or `version:<n>`** (recommended). Costs: a UUID-shaped token is trusted to be an id; a new `target_id` form makes the test fail until the allowed list is updated. Buys: no chance failures; the digits are still caught in any reason, in a `target_id` outside a UUID (including `version:<n>`) and in any log value outside a UUID.
2. **Check `target_id` only against the form, drop the substring check on it.** Simpler, but `version:<n>` would no longer be read for the digits.
3. **Make the test's UUIDs deterministic (seed or patch `uuid4`).** No change to what is checked, but the test then runs on ids the app never makes, and the patch touches app behaviour inside a red-line test.
4. **Leave it and re-run on failure.** Costs a red run about 3 times in 1,000 (measured locally) and teaches people to ignore this test.

## Decision

Option 1: a UUID is read as an id, not as a number, so taking it out costs nothing a person could read, and the form check stops a `target_id` from carrying the digits in some other shape. The `reason` check stays a plain substring check, UUIDs included. Helpers live in `tests/support/payee.py`; `tests/unit/test_payee_digit_check.py` proves both directions.

## Consequences

The flake is gone without loosening what the test looks for. A UUID-shaped `target_id` that deliberately embeds the digits would pass; the app makes these with `uuid.uuid4()` only. Line 413's check on the 422 body and `access.leaks` were looked at and are not affected (no random ids in the 422 body; the scanner matches whole canary values, not four digits).
