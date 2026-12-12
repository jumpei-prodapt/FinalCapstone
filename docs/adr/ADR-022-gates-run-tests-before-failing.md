---
id: ADR-022
title: A gate runs every collected test first and fails at the end when required tests are missing
importance: high
criteria: [spec_change, red_line_control]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: Owner in chat on 2026-12-12 ("変えて"), choosing it over keeping the stop at collection
sources:
  - "command: gh run view 48955685462 --log (security job: required tests missing, exit at collection, no test run)"
  - "command: uv run pytest --require-gate=security tests/leakage tests/access_negative (12 passed, then the gate fails)"
  - "command: make check (tests/harness/test_pytest_plugin.py)"
revisit_when: Every gate has all its required tests, or a gate's run becomes too slow to run in full while incomplete
---

## Context

`--require-gate` stopped pytest at collection when a required id had no test. Until the
last required test exists, CI ran none of a gate's tests: the leakage and access-control
tests and the PostgreSQL suite had never run in CI (W18), so CI gave no evidence that the
tests that exist pass on Linux or on PostgreSQL.

## Options

- Run every collected test, then fail the gate at the end of the session for missing ids.
- Keep stopping at collection: simple, but CI shows no test result until the gate is
  complete.
- Two steps in CI: run the tests without the gate, then check the ids. The same outcome
  with more moving parts in the Makefile and CI.

## Decision

The first. The plugin records the missing ids at collection, lets the tests run, prints
the missing ids in the summary and sets the exit status to failed. A gate still fails
while any required id is missing; the security gate (red line 1) stays fail-closed.

## Consequences

CI shows the real result of every existing test in each gate, including the first
PostgreSQL run of the suite. Gate runs take longer while incomplete, because the tests
run instead of being skipped by the early exit.
