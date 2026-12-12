---
id: ADR-002
title: Deterministic HMAC tokens per data class and an encrypted vault
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: PLAN.md section 3, tokenisation row (owner-approved plan, commit 9c197e5)
sources:
  - PLAN.md section 3 (tokenisation)
  - app/privacy/tokens.py
  - "command: make check (tests/leakage, tests/integration)"
revisit_when: A requirement to unlink records across claims, or key rotation in production
---

## Context

Fraud correlation has to see that two claims share a bank account or a phone, while no
clear value may reach logs, prompts or vectors.

## Options

- Random tokens: nothing links across claims, so shared-account fraud is invisible.
- Deterministic tokens: an HMAC per data class over the normalised value; the same value
  always gives the same token, and clear values sit only in an encrypted vault.

## Decision

Deterministic HMAC-SHA256 tokens per data class, with a Fernet-encrypted vault for clear
values. Unmasking is an audited action for entitled roles. Inserts are
insert-on-conflict-do-nothing, so concurrent intake of the same value is safe.

## Consequences

Matching across claims works without clear values. Anyone with the pepper can test guesses
of low-entropy values such as phone numbers, so production keeps the pepper in a key vault;
rotating it means re-tokenising.
