---
id: ADR-086
title: Copilot tool results are JSON in one data block per call; claim history shows days, not timestamps, and leaves out notes, copilot and denial rows
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-075-copilot-contract.md (tool results go back as third_party_data blocks, tokenised)
  - docs/adr/ADR-078-investigation-notes.md (notes are never a tool result)
  - "command: uv run python -c \"from app.privacy.scan import holds_clear_value as h; print(h('2026-12-13T17:06:39Z'), h('2026-12-13'))\"   (True False: a full timestamp reads as a number to the gateway)"
revisit_when: The gateway's check learns to tell timestamps from phone and account numbers
reviewed: false
---

## Context

The copilot sends each tool's result back to the model. The first version sent the claim's
audit history with full timestamps, and the gateway held the whole prompt: a run of digits
such as `17:06:39.459035` reads like a phone or account number to its check (W87).

## Options

1. **Days only (chosen).** `claim_history` gives each event's day (`2026-12-13`) and
   action, in order; documents show the day received. Buys: no hold. Costs: no time of
   day in an answer.
2. **Relax the gateway's check for timestamps.** Costs: a red-line control widened for a
   convenience; rejected.

## Decision

Option 1. Each tool call is one `third_party_data` block, source `tool result <n> <tool>`,
body JSON `{"tool", "outcome", "reason", "result"}`: `result` only when `ok`, and
`reason` only when `refused`, a code from the allow-list `REFUSAL_REASONS`
(`excess_reason_required`, `one_proposal_per_run`, `too_many_tool_calls`, `search_held`,
`recognition_failed`, `claim_not_found`; anything else is `refused`); the tool name is ours
or `unknown`. Each result is built field by field for the model, never an API response
model passed whole: `payment_status` gives amounts, status, approval route, the number of
approvals and the reserve figures, with no requester, approver or payee; `garage_info`
counts the garage's other claims by their latest estimate, as the fraud check does
(ADR-051). `claim_history` returns the claim record (tokenised location and
description, status, dates, estimate, reserve, whether an investigation is open), the
documents' metadata (id, kind, page count, day received, no text) and the allowed audit
events of the claim except `investigation.note*`, `copilot.*` and `access.*`, with no
target ids or reasons. The model's own previous turn goes back as an assistant message,
with any data delimiter defused.

## Consequences

The copilot cannot say at what time something happened. A note's id never reaches the
model through the history.
