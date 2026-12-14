---
id: ADR-080
title: A log record carries its allow-listed fields as attributes too, beside the fields mapping
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - "app/observability.py log_event (the allow-list ALLOWED_FIELDS; until now the kept fields sat only in record.fields)"
  - "tests/access_negative/test_unmask_unblur.py test_the_claims_manager_unmasks_bank_details_and_it_is_audited (reads getattr(record, 'reason'))"
  - docs/adr/ADR-073-unmask-unblur-entitlement.md (the unmask log event carries reason=purpose:<code>)
  - "command: uv run pytest tests/access_negative/test_unmask_unblur.py tests/leakage -q"
revisit_when: Logging moves to a structured logging library with its own record layout
reviewed: false
---

## Context

`log_event` keeps only allow-listed scalar fields and puts them in `record.fields`. The
S6 spec test for unmasking reads the purpose from `record.reason`, the usual place for a
`logging` extra. Nothing about which data is logged changes either way.

## Options

1. **Also set each kept field as a record attribute (chosen).** Same allow-list, same
   values, one more place to read them; no allow-listed name collides with a `LogRecord`
   attribute, so `makeRecord` accepts them.
2. Leave the record as it is and ask the owner to change the protected test to read
   `record.fields["reason"]`. Keeps one place, but costs a spec change for a layout
   detail.

## Decision

Option 1: `extra = {**safe, "event": ..., "fields": safe, "dropped_fields": ...}`. The
JSON formatter still prints `fields`, so the log line is unchanged.

## Consequences

- Handlers and tests can read `record.reason` and the other allowed names directly.
- The leak scans see each kept value twice on the record; nothing new is kept, and a
  dropped field is still dropped.
- Adding a name to `ALLOWED_FIELDS` that is also a `LogRecord` attribute (`name`,
  `module`, ...) would now raise at the first log call; the allow-list holds none.
