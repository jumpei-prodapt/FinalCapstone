---
id: ADR-016
title: Idempotency keys belong to one caller and one operation and are stored as keyed MACs
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat on 2026-12-12 (approved together with ADR-015, ADR-016, ADR-017 and ADR-020)
date: 2026-12-12
sources:
  - app/idempotency.py
  - "command: make check (tests/acceptance/test_intake_and_audit.py)"
revisit_when: Keys must be shared across services, or replay windows need expiry
---

## Context

A resent request must not create a second claim or a second payout, and keys or bodies must
not become a store of sensitive data (red lines 1 and 3).

Implemented in slice 0 by the agent. It is a red-line control, so the decision is the human's; the owner approved it on 2026-12-12.

## Options

- Store keys and request bodies in clear.
- Scope keys to caller and operation, store keyed MACs of key and body.

## Decision

Keys are scoped to one caller and one operation; neither the key nor the body is stored,
only keyed MACs. Money is canonicalised before fingerprinting.

## Consequences

Replays return the first result; a reused key with a different body is refused.
