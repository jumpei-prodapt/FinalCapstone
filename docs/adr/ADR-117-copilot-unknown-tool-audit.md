---
id: ADR-117
title: A copilot request for a tool it does not have is a refused copilot.tool audit row with reason unknown_tool and no tool name, one per call up to the run's tool-call limit
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-15
sources:
  - app/copilot/agent.py (_call_tool reports an invented tool as `unknown`, never the model's text; MAX_TOOL_CALLS = 20)
  - app/workbench_api.py (security_events lists every row with outcome denied, so no new action needs adding to SECURITY_ACTIONS)
  - app/copilot/tools.py (a tool of the six that the role may not use raises ToolForbidden after its route wrote the denial row)
  - "command: uv run pytest tests/integration/test_copilot_injection_audit.py"
revisit_when: A detector flags instruction-like text on intake (W143), or the copilot gets a tool that is privileged for some roles only
reviewed: false
---

## Context

The assignment asks that each access-control negative attempt fail, be logged and appear in
the evidence; one family is a prompt injection that asks the copilot to approve a payment.
The attempt already fails (the copilot has no approve tool, ADR-007), but a model that obeys
and asks for `approve_payment` left only a log line and a span, no audit row (W143). Other
refusals are audited and shown by the routes of ADR-098 and ADR-115.

## Options

1. A refused audit row per unknown tool call, in the style of the other refusals
   (`copilot.tool`, outcome `denied`, reason `unknown_tool`, actor, claim id). It shows in
   the claim's audit trail and in the security events with no change to either route, since
   that view lists every denied row. Costs one row per call; a hostile model could ask for
   many, so the rows stop at the run's limit of 20 tool calls.
2. One row per run that asked for any unknown tool. Fewer rows, but the trail no longer
   matches the response's tool-call list, and the run has to remember it already wrote one.
3. A new action such as `copilot.injection_suspected`. It names a cause the system cannot
   know: a model may invent a tool name with no injection at all.

## Decision

Option 1. It extends the existing refusal pattern without a new action, route change or
schema change, and the row says only what the system knows (an unknown tool was refused).
The tool name is never stored: the model's text stays out of the audit (red line 1). The
copilot run otherwise goes on as before.

## Consequences

The injection evidence now includes a security event. Still not recorded: an injection that
the model ignores or that only shapes the answer or the one allowed proposal (W79), because
nothing detects instruction-like text on intake (W143). Rows from the copilot are denial
rows, which the copilot's claim history already leaves out (ADR-086) and which are not stage
inputs.
