---
id: ADR-115
title: Spans are kept in two database tables joined by claim id, and the roles that read a claim's audit trail read its trace and a cross-claim list of security events
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
date: 2026-12-15
sources:
  - app/trace_store.py
  - app/workbench_api.py
  - "command: uv run pytest tests/integration/test_trace_view.py tests/leakage/test_traces.py -q"
revisit_when: A collector (OTLP) is added, a retention period is set, or an auditor role appears
approved_in: Owner in chat in the trace-view session on 2026-12-15, answering "承認する" to the question "ADR-115（スパンの保存先と閲覧権限）を承認しますか？"
---

## Context

The assignment asks for end-to-end tracing and security audit events visible in a dashboard
or log view. Spans were in memory only, had no view, and a claim's requests were not joined
(W91). A persisted trace is one more sink under red line 1, and a cross-claim list widens who
sees what, which ADR-098 had left out.

## Options

1. **Two tables in the application database** (`trace_spans`, `trace_claims`). Survives a
   restart, queried with the audit rows, no new dependency. Grows without limit, and a
   request costs one more write.
2. **A JSONL file.** Simple to write, but every view reads the whole file, and two processes
   would need locking.
3. **An OTLP collector and a trace UI.** The production answer (ADR-079), too much to run
   for the demo.

## Decision

Option 1.
- Stored: span name, ids, start time, duration, status and the allow-listed attributes,
  filtered again at the exporter. Spans are written when their request ends. An HTTP method
  outside the standard ones is stored as `other`, because it is the caller's text.
- A request's trace is linked to every claim id it has in its path, in an audit row it
  writes, or in a span attribute. Only the `CL-` id shape is accepted.
- `GET /claims/{id}/trace` and `GET /audit/security-events`: senior adjuster, claims manager
  and investigator, the audit-trail roles of ADR-098. The role is checked first and each
  view is audited. Investigation-note requests and rows stay with the investigator (ADR-078).
  The typed target of a refused party link is withheld, as in the audit trail.
- A security event is any refusal, a reveal, a payout or payee decision, or an opened
  investigation.

## Consequences

The demo can show one claim from intake to decision. There is no retention or erasure for
spans, the trace tables are not tamper-evident (only the audit chain is), and a failed span
write loses that request's spans (logged as `trace.write_failed`).
