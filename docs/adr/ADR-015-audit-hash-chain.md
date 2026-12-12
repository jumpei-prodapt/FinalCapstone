---
id: ADR-015
title: Append-only audit log as a hash chain with a chain-head row
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat on 2026-12-12 (approved together with ADR-015, ADR-016, ADR-017 and ADR-020)
date: 2026-12-12
sources:
  - app/audit.py
  - docs/weaknesses.md (W12)
  - "command: make check (tests/acceptance/test_intake_and_audit.py)"
revisit_when: Production, where the chain head should be anchored outside the database (W12)
---

## Context

Every payout step must be audited, and tampering with the log should be detectable (red
line 3).

Implemented in slice 0 by the agent. It is a red-line control, so the decision is the human's; the owner approved it on 2026-12-12.

## Options

- A plain append-only table.
- A SHA-256 chain over gap-free sequence numbers and content, with a head row.

## Decision

A hash chain over gap-free sequence numbers and content, with a chain-head row that
serialises appends and lets verification detect dropped newest rows. Denials are recorded
in their own transaction.

## Consequences

Edits, gaps and dropped rows are detected; someone who can rewrite the whole table and the
head can recompute it (W12).
