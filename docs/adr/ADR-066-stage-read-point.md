---
id: ADR-066
title: Extraction and coverage note on their completion row up to which audit row they read the claim; staleness compares later input rows with that point
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-060-recommendation-rules.md (a completed stage is stale when an input arrives after the run read its inputs, a document landing mid-run included)
  - docs/adr/ADR-015-audit-hash-chain.md (audit rows are numbered 1, 2, 3 ... with no gaps)
  - "command: uv run pytest tests/acceptance/test_recommendation.py -k stale -q"
revisit_when: Stages get a run table of their own, or the damage stage and the fraud check need the same mark
reviewed: false
---

## Context

ADR-060 judges staleness against when a run read its inputs, not when it finished: a
transcript that lands while coverage waits for the model is not covered by that run.
Extraction and coverage read the claim, call the model outside any transaction, then write
their completion row, so the completion row's own position is too late.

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
number above `n`. Damage and the fraud check have no mark: their completion row stands for
the read point (the fraud check reads and writes under the claim lock; the damage stage is
I5's, W66).

## Consequences

- Reading the head before the inputs errs to stale: an input committed between the two
  reads counts as unseen. It never errs to fresh on SQLite.
- The damage stage reads photos, calls the model and then writes its row; a photo landing
  mid-run is missed until it gets the mark (W66).
