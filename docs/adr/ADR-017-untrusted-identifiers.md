---
id: ADR-017
title: Untrusted identifiers and codes are validated before use
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - app/schemas.py
  - app/main.py
  - "command: make check (tests/integration/test_review2_findings.py)"
revisit_when: New input formats (email, OCR) add identifiers that need the same treatment
---

## Context

Identifiers in paths and codes in bodies can carry sensitive data into logs and errors.
This tightens red line 1.

## Options

- Accept free strings and scrub logs afterwards.
- Fixed formats and enums at the edge, and logs that never see raw paths.

## Decision

Claim and payment ids in paths, policy clause references and investigation reason codes are
fixed formats or enums. Validation errors report only known field names, and the access log
records route templates, not raw paths.

## Consequences

Malformed input fails early with a safe error; each new identifier needs a pattern.
