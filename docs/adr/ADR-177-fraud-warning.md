---
id: ADR-177
title: Show unresolved signals alongside the count of completed checks
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-18
sources:
  - ADR-155
  - ADR-173
  - "command: uv run --frozen pytest tests/integration/test_fraud_warning.py"
  - "command: uv run --frozen --group browser pytest web/browser_tests/test_flow.py"
revisit_when: Investigators need to compare multiple unresolved estimates side by side.
reviewed: false
---

## Context

Four completed checks can include an inflated estimate. A green check beside it
can look like clearance even while the signal still needs investigation.

## Options

1. Relabel the saved recommendation. This is inexpensive but misses new signals
   until recalculation and can retain a warning after case closure.
2. Ask the existing signals endpoint for current review details. This adds a
   read on staff claim pages and keeps the saved assessment intact.

## Decision

Use the second option under the existing access checks. Show a warning for
unresolved signals and signals cited by open investigations. For the most recent
active inflated estimate, compare the estimate and rate set used at detection.
Show the case state separately from the count of checks run.

## Consequences

The displayed comparison survives later edits to estimates and rates. The
warning shows one comparison at a time. The investigation and payment rules,
the demo inputs and the recommendation remain unchanged.
