---
id: ADR-015
title: Append-only audit log as a hash chain with a chain-head row
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - app/audit.py
  - docs/weaknesses.md (W12)
  - "command: make check (tests/acceptance/test_intake_and_audit.py)"
revisit_when: Production, where the chain head should be anchored outside the database (W12)
---

## Context

Every payout step must be audited, and tampering with the log should be detectable. This
tightens red line 3; it loosens nothing.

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
