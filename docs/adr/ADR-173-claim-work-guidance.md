---
id: ADR-173
title: Show the same next task in My work and the claim, with a checklist from the last calculation
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-17
sources:
  - "command: sed -n '431,560p' app/recommendation.py"
  - "command: uv run --frozen pytest tests/integration/test_web_workflow.py tests/integration/test_web_redesign*.py"
  - ADR-151 (third revision, role labels and thin web client)
revisit_when: The API supplies a work queue, a live stage summary or assignment deadlines.
reviewed: false
---

## Context

A calculation stores a recommendation and possibly a reserve without advancing the claim.
The worklist and the detail page previously used different inputs for their next action.
Only the recommendation exposes all four stage states together, as of that calculation.

## Options

1. Use the claim status alone. Fewer requests, but the page can keep asking for the same
   work after a calculation or an approval.
2. Read the existing claim, payout, payee and recommendation views together. This costs
   more GETs but gives both pages the same basis for guidance.

## Decision

Use option 2 for staff. Label the checklist as a snapshot and link each check to its
work area. Keep recalculation explicit. Order work by reported date within each group,
oldest first. This is a display order, with no inferred priority or deadline.

## Consequences

The UI can distinguish a missing snapshot, missing checks, and a calculated reserve.
No change to status transitions, payment permissions, controls or the API contract.
The queue does more reads and can go stale between them (W361).
