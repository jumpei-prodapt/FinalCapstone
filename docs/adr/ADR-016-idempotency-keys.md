---
id: ADR-016
title: Idempotency keys belong to one caller and one operation and are stored as keyed MACs
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - app/idempotency.py
  - "command: make check (tests/acceptance/test_intake_and_audit.py)"
revisit_when: Keys must be shared across services, or replay windows need expiry
---

## Context

A resent request must not create a second claim or a second payout, and keys or bodies must
not become a store of sensitive data.

## Options

- Store keys and request bodies in clear.
- Scope keys to caller and operation, store keyed MACs of key and body.

## Decision

Keys are scoped to one caller and one operation; neither the key nor the body is stored,
only keyed MACs. Money is canonicalised before fingerprinting.

## Consequences

Replays return the first result; a reused key with a different body is refused.
