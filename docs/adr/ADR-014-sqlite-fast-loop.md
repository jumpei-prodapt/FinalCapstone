---
id: ADR-014
title: Fast test loop on SQLite; the full suite on PostgreSQL in CI and make check-pg
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - Makefile (check, check-pg)
  - docs/weaknesses.md (W2)
revisit_when: make check-pg runs routinely, or a Postgres-only behaviour causes a defect the SQLite loop missed
---

## Context

Agents and sandboxes often have no Docker, and the dev loop must stay fast.

## Options

- PostgreSQL only: faithful, but needs Docker everywhere.
- SQLite for the fast loop, PostgreSQL in CI and on demand.

## Decision

`make check` runs on SQLite; `make check-pg` and CI run the same tests on PostgreSQL, plus
tests marked `postgres` (none exist yet).

## Consequences

Locking and enum behaviour differ between the two, so PostgreSQL results are required
before claiming production behaviour. The suite first ran on PostgreSQL in CI on
2026-12-12 (all 264 tests passed); true multi-connection concurrency is still untested (W2).
