---
id: ADR-088
title: A held model call is an error span with its error's class; the default exporter keeps the last 2,000 spans; a broken exporter never breaks a request
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-079-tracing.md (the tracer's contract)
  - "command: uv run pytest tests/leakage/test_traces.py -k 'tracer or error or nested or raw_path' -q"
revisit_when: An OTLP exporter or a trace view in the workbench is built (W77, W91)
reviewed: false
---

## Context

ADR-079 fixes what a span may carry. The implementation still had to choose how a held
model call looks, how many spans to keep, and what happens when an exporter fails.

## Options

A held call as (1) an `error` span (chosen) or (2) an `ok` span with `outcome: held`.
Option 1 lets a trace view colour holds without reading attributes; the hold's reason is
an attribute either way.

## Decision

- `llm.complete` and `llm.embed` end with `outcome` `completed` or `held`; a held call
  sets `status: error`, `reason` (the hold code) and `error_type` (the provider error's
  class name when the model was unreachable, otherwise `LLMHeld`). The span ends before
  the hold is raised, so it keeps that error type.
- `http.request` is `error` only for an unhandled exception (a 500); a 4xx is `ok` with
  its `status_code`.
- The default exporter keeps the last 2,000 spans in memory; nothing leaves the process.
- An exporter that raises is ignored, and its error is not kept.
- A span name outside the six constants raises `ValueError` (a programming error).

## Consequences

Traces show holds at a glance. Spans are lost on restart and have no view yet (W91).

- Amended by ADR-115 (owner, 2026-12-15): spans are written to two database tables joined
  by claim id, not kept in memory, and the trace view reads them; they survive a restart.
