---
id: ADR-017
title: Untrusted identifiers and codes are validated before use
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat on 2026-12-12 (approved together with ADR-015, ADR-016, ADR-017 and ADR-020)
date: 2026-12-12
sources:
  - app/schemas.py
  - app/main.py
  - "command: make check (tests/integration/test_review2_findings.py)"
revisit_when: New input formats (email, OCR) add identifiers that need the same treatment
---

## Context

Identifiers in paths and codes in bodies can carry sensitive data into logs and errors (red
line 1).

Implemented in slice 0 by the agent. It is a red-line control, so the decision is the human's; the owner approved it on 2026-12-12.

## Options

- Accept free strings and scrub logs afterwards.
- Fixed formats and enums at the edge, and logs that never see raw paths.

## Decision

Claim and payment ids in paths, policy clause references and investigation reason codes are
fixed formats or enums. Validation errors report only known field names, and the access log
records route templates, not raw paths.

## Consequences

Malformed input fails early with a safe error; each new identifier needs a pattern.
