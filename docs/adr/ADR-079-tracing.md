---
id: ADR-079
title: A minimal in-house tracer with allow-listed attributes and a pluggable exporter, not the OpenTelemetry SDK
importance: high
criteria: [red_line_control, external_commitment, spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the S7 spec-copilot-traces session on 2026-12-13, choosing "In-house tracer (Recommended)" from the options as written in this ADR; the multi-review clarifications below follow the same decision
date: 2026-12-13
sources:
  - "harness/required.yaml LEAK-TRACES (no canary value in traces)"
  - "PLAN.md 2.1 (logs, traces and exceptions carry ids, stage, version, outcome, time and cost only) and section 4 P1 (traces and audit shown)"
  - "app/observability.py log_event and ALLOWED_FIELDS"
  - https://opentelemetry.io/docs/languages/python/ (checked 2026-12-13)
  - "command: uv pip list | grep -i opentelemetry   (nothing installed today)"
revisit_when: A real deployment needs traces in a collector (Azure Monitor, Jaeger), or a second service joins the trace
---

## Context

PLAN.md section 3 named OpenTelemetry with Jaeger; this decision replaces that for the
prototype.

`LEAK-TRACES` needs traces to exist and to hold no clear value. We have no tracing.
Traces must cover a request, each LLM call and each copilot tool call, so a demo can show
where time and cost went. Every attribute is a place a value could leak.

## Options

1. **In-house tracer, OpenTelemetry-shaped (recommended).** `app/tracing.py`:
   `span(name, **attributes)` as a context manager; trace and span ids, parent, start,
   end, status, attributes. Attributes go through an allow-list like `log_event`:
   only names in `ALLOWED_ATTRIBUTES`, only scalars, strings cut to 80 characters;
   only the number of dropped attributes is kept (a name could itself be a value). An error sets status `error` and
   records `error_type` only, never the message or traceback. Finished spans go to
   `app.state.span_exporter` (read on every span end, like the LLM transport); the
   default keeps the last spans in memory for the workbench. Buys: no dependency, every
   line ours to test, nothing recorded by default. Costs: no standard exporter; an OTLP
   exporter later is an adapter over the same seam.
2. **OpenTelemetry SDK with an allow-list span processor.** Buys: standard model and
   exporters, the panel recognises it. Costs: two new packages to audit and pin; the
   FastAPI and HTTP auto-instrumentations record the raw URL and exception messages by
   default, so each must be off or filtered, and a future instrumentation can add
   attributes we never reviewed; more time before 12/15.
3. **No traces, logs only.** Costs: `LEAK-TRACES` and the P1 "trace display" unmet.

## Decision

Accepted: option 1. The contract the tests pin:

- `app.tracing.Tracer(exporter).span(name, **attributes)` is a context manager that
  yields the span; `span.set(**attributes)` adds attributes through the same allow-list.
  `ALLOWED_ATTRIBUTES` starts as `log_event`'s fields plus `tool` (claim_id,
  payment_id, case_id, request_id, actor, role, stage, status, outcome, reason,
  error_type, method, route, status_code, duration_ms, model, prompt_version,
  index_version, tokens_in, tokens_out, cost_inr, tool) and names no content field (text, query, question, answer, prompt,
  reply, body, url, path, args, result, note, message, traceback and the like). The app's
  tracer hands each finished span to `app.state.span_exporter.export(span)`, read when the
  span ends. Names are constants: `http.request`, `llm.complete`, `llm.embed`,
  `copilot.run`, `copilot.tool`, `summary.run`.
- A span's `status` is `ok` or `error`; an exception leaving the span sets `error`, adds
  `error_type` (the class name) and propagates. Nested spans share `trace_id`; the child's
  `parent_span_id` is the parent's `span_id`, and a root span's is `None`.
- `http.request` wraps every request with `method`, `route` (the template, or
  `unmatched`; never the raw path) and `status_code`; each request is its own trace, and
  LLM, copilot and summary spans are its children (same `trace_id`). Values of `tool`,
  `stage`, `outcome` and `reason` are our constants (an invented tool name is `unknown`),
  never model or caller text.
- `llm.complete` carries `stage`, `model`, `outcome`, and when known `tokens_in`,
  `tokens_out`, `duration_ms`; `copilot.tool` carries `tool` and `outcome`.
- The exporter receives finished span objects with `name`, `trace_id`, `span_id`,
  `parent_span_id`, `status`, `attributes`, `dropped_attributes` (a count).
- No prompt, reply, question, answer, document text, query or tool result is ever an
  attribute or an event.

## Consequences

Traces are as safe as logs by the same mechanism. Swapping to OpenTelemetry later means
one exporter that maps our spans; the allow-list stays ours.

- Amended by ADR-115 (owner, 2026-12-15): the exporter writes spans to the application
  database and a trace view reads them; there is still no OTLP exporter (W77).
