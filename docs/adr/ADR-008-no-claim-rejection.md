---
id: ADR-008
title: Claims have no rejection value; an approver rejecting a payment request is separate
importance: high
criteria: [spec_change, presented_claim]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: AGENTS.md red line 2 and PLAN.md ADR candidate 8 (owner-approved plan, commit 9c197e5)
sources:
  - AGENTS.md (red lines)
  - app/domain.py
  - "command: make gate-ai (tests/architecture/test_no_reject.py)"
revisit_when: Never within this project
---

## Context

The system must never reject a claim; rejection stays a human decision with a record.

## Options

- Keep a rejection status and forbid the AI from setting it.
- Remove the value from the recommendation enum and the claim status, and enforce it in
  the database.

## Decision

No rejection value exists for claims, in the enum or as a database constraint. An approver
rejecting a payment request is a different object and is allowed.

## Consequences

No code path, prompt or query can produce a rejected claim; tests check the enum and schema.
