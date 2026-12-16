---
id: ADR-009
title: Approvals are bound to the payment terms, payee and approver, and re-checked at execution
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: >-
  Principle: PLAN.md ADR candidate 9 (owner-approved plan, commit 9c197e5). The detailed
  design was made by the agent and checked by two independent reviews (17cd81c, 92ed937).
sources:
  - app/payments.py
  - docs/weaknesses.md (W9, W10)
  - "command: make check (tests/acceptance, tests/integration/test_review_findings.py)"
revisit_when: W10 is fixed (approval states the payee version the approver saw), or production keys move to a key vault
---

## Context

An approval must not cover a different amount, payee or approver than the one approved,
and execution must not trust a stale approval.

## Options

- Store the approval and compare a few fields at execution.
- Bind every term with a keyed MAC and re-check everything right before execution.

## Decision

Approvals carry a keyed MAC over every payment term, the exact payee and the approver's
identity; a payee change voids them. Execution re-checks the binding and that the approver
is still active and still has the authority, and voids an approval that no longer stands
(the payment goes back to proposed). Every change that can move money locks the claim
first; status changes are compare-and-set; execution is idempotent through a unique ledger
key. Excluded roles are refused before any payment is read.

## Consequences

Tampering, revocation and late approvals are caught (regression tests from both reviews).
Someone with database write access and the pepper could forge a MAC (W9).

Authority limits (an assumption; the assignment gives none, PLAN.md section 4): adjuster up to
₹2,00,000, senior adjuster up to ₹5,00,000, claims manager up to ₹25,00,000, committee above
(`app/domain.py` `AUTHORITY_LADDER`). An amount exactly at a limit is within it; one paisa
over goes to the next role. The committee is one user with the committee role, not a
multi-member committee (W6); the insurer's real delegation of authority replaces these
figures before a pilot.
