---
id: ADR-013
title: Money is stored as integer paise and exposed as Decimal rupees
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - app/models.py
  - "command: make check (tests/unit/test_payment_rules.py)"
revisit_when: A currency other than INR, or a Postgres-only deployment that prefers NUMERIC
---

## Context

Money must never be a float, and SQLite has no exact decimal type.

## Options

- NUMERIC columns (exact on Postgres, approximate on SQLite).
- Integer paise in the database, Decimal rupees at the API.

## Decision

Integer paise, converted to and from Decimal at the edges; amounts are canonicalised to two
decimal places.

## Consequences

Exact on both databases. Every new money column must use the same helpers.
