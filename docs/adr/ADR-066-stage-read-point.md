---
id: ADR-066
title: Each stage keeps up to which audit row it read the claim; staleness compares later input rows with that point
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-060-recommendation-rules.md (a completed stage is stale when an input arrives after the run read its inputs, a document landing mid-run included)
  - docs/adr/ADR-015-audit-hash-chain.md (audit rows are numbered 1, 2, 3 ... with no gaps)
  - "command: uv run pytest tests/acceptance/test_recommendation.py -k stale -q"
revisit_when: Stages get a run table of their own
reviewed: false
---

## Context

ADR-060 judges staleness against when a run read its inputs, not when it finished: a
transcript that lands while coverage waits for the model is not covered by that run.
Extraction, coverage and damage read the claim, call the model outside any transaction,
then write their completion row, so the completion row's own position is too late.

## Options

1. **The audit sequence number read before the inputs, kept on the completion row as
   `read:<n>` (chosen).** Inputs (`document.received`, `document.reread`,
   `estimate.received`, `payee.changed`) are audit rows on the claim, so "arrived after" is
   "a later row number": one total order, no clock comparison. No new table or column.
2. A timestamp column per stage run compared with document receipt times: needs a run
   table for extraction, which has none, and depends on clock order across transactions.

## Decision

Option 1. `audit.head_seq` is read first in the run's read transaction; the completion row's
reason is `read:<n>`. A completed stage is stale when an input row of a kind it reads has a
number above `n`. Damage (I5's stage) got the same mark once I5 was merged. The fraud
check keeps the same number in its own row, `fraud_checks.read_seq`, read right after it
takes the claim lock; `fraud.checked` points at that row. The multi-review (Codex) found
that uploads do not take the claim lock, so the check's own audit row was not a safe read
point on PostgreSQL.

## Consequences

- Reading the head before the inputs errs to stale: an input committed between the two
  reads counts as unseen. It never errs to fresh on SQLite.
- `damage.completed` now carries `read:<n>`; I5's test of that row was adjusted to expect it.
- A fraud check stored before this change has no `read_seq`; its audit row is used instead.
