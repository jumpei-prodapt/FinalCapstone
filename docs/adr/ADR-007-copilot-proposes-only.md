---
id: ADR-007
title: The copilot and the LLM only propose; payouts go propose, approve, execute
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: AGENTS.md red line 3 and PLAN.md ADR candidate 7 (owner-approved plan, commit 9c197e5)
sources:
  - AGENTS.md (red lines)
  - app/payments.py
  - "command: make check (tests/acceptance/test_payment_flow.py)"
revisit_when: Never for money movement; revisit only for read-only tools
---

## Context

Untrusted text (emails, transcripts, OCR) reaches the LLM. If LLM output could trigger a
privileged action, a crafted document could move money.

## Options

- Let the copilot call payment tools behind a confirmation prompt.
- Give the copilot read-only tools; money moves only through the API workflow.

## Decision

The copilot and the LLM can only propose. A payout goes propose, approve, execute through
the API, and execution re-checks the approval binding and open investigations.

## Consequences

A prompt injection can at worst produce a wrong proposal, which a human approver sees.
