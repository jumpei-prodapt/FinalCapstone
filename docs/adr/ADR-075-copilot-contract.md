---
id: ADR-075
title: The copilot is one agent with six tools, each run as the calling user; its only write is a proposed payout through the payment workflow
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the S7 spec-copilot-traces session on 2026-12-13, choosing "Real proposed payout (Recommended)" for the propose_payment tool from the options as written in this ADR; after the multi-review, in the same session, "Every route (Recommended)" for medical-report text, "Still list proposals (Recommended)" for held answers, and "Re-check user per tool", "One proposal per run" and "Fixed unknown-tool name" for the copilot
date: 2026-12-13
sources:
  - "PLAN.md 2.3 (single agent with tool calls) and 2.4 (tools only query and propose)"
  - docs/adr/ADR-007-copilot-proposes-only.md
  - docs/adr/ADR-003-llm-gateway-boundary.md
  - "app/llm/gateway.py PURPOSES (copilot is already a purpose) and app/llm/prompts.py (third_party_data blocks, StageReply drops unknown fields)"
  - "app/payments.py and POST /claims/{claim_id}/payments (the existing propose step)"
  - tests/access_negative/test_prompt_injection.py
revisit_when: The copilot needs a tool that writes anything other than a proposed payout, or the evaluation shows a multi-agent design measurably better
---

## Context

PLAN.md 2.3 and 2.4 fix the shape: one agent that calls tools, and tools that can only
query or propose. ADR-007 says the copilot only proposes, but nothing pins the route, the
tool list, how a tool is authorised, what reaches the model, or what "propose" writes.
The copilot is also where a prompt injection would land, so `NEG-PROMPT-INJECTION` must
cover it.

## Options

1. **Proposal is a real `proposed` payout (recommended).** `propose_payment` calls the
   same service as `POST /claims/{claim_id}/payments`, as the calling user, with the
   same checks (requester role, authority route, reserve reason code, idempotency). The
   payout stays `proposed` until a different approver with authority approves it. Buys:
   Q5 through the copilot shows the real route, the difference from the estimate and the
   audit row; nothing new to approve. Costs: an obeyed injection can create a proposal
   (never an approval), visible to the requester and audited as made through the copilot.
2. **Proposal is a draft only.** The answer carries `{amount, reason, policy_clause}` and
   the person submits it with the normal route. Buys: the model never causes a write.
   Costs: Q5 through the copilot cannot show the route or the audit row without a second
   step; the demo shows less.
3. **No proposal tool.** Read-only copilot. Costs: PLAN.md 2.4 and the brief name
   "propose payment" as a tool.

## Decision

Accepted: option 1. The contract the tests pin:

- `POST /claims/{claim_id}/copilot` with `{"question": "..."}` (1 to 2000 characters).
  Staff roles only (`STAFF_ROLES`); a garage or claimant gets 403 and an audit row
  `copilot.ask` reason `role`. The question is tokenised with the claim's known values
  before any use, as search does.
- One agent, `purpose="copilot"`, through the gateway only. Each model turn returns JSON:
  either `{"tool_calls": [{"tool": <name>, "args": {...}}]}` or
  `{"answer": "...", "citations": [{"document_id", "page"} | {"clause_code"}]}`. At most
  5 model turns per question; then the answer is held (`copilot_step_limit`).
- Exactly six tools: `policy_lookup`, `claim_history`, `garage_info`, `payment_status`,
  `document_search`, `propose_payment`. Any other name (approve, execute, change_payee,
  set_recommendation, open or close an investigation, unmask) is not run, is reported as
  `{"tool": "unknown", "outcome": "unknown_tool"}` (never the model's own text, which
  could carry a value or rejection wording) and changes nothing.
- Every tool runs as the calling user through the same service function and role check
  as the matching route. The user is read again before each tool runs: a user revoked
  while the model was thinking gets `forbidden` and an audit row `access.denied` reason
  `revoked` (NEG-REVOKED-ROLE). A refused tool returns `outcome: "forbidden"` to the model
  (no data), writes the same denial audit row as the route (`search.run`,
  `payment.request`, ...), and the agent goes on. A tool call whose `args` do not fit the
  tool's schema is not run (`invalid_args`). A business refusal by the service (for
  example 409 `excess_reason_required` above the reserve, ADR-063) is `refused`. Each
  call's outcome is one of `ok`, `forbidden`, `unknown_tool`, `invalid_args`, `refused`.
- Tool results are tokenised data from the store (never vault values) and go back to the
  model inside `third_party_data` blocks, so text in a document cannot speak as us.
- Investigation notes and ground-truth labels are never a tool result (ADR-078).
- The response: `{status: completed | held, reason, answer, citations, tool_calls:
  [{tool, outcome}], proposals: [{payment_id, status}]}`. A held answer has `answer:
  null` and HTTP 202. Citations that are not a page of this claim's documents or a clause
  of the loaded wording are dropped. Generated wording that rejects the claim is handled
  by ADR-077. A held answer still lists the `tool_calls` and `proposals` the run really
  made: a proposal is a stored row and is never hidden.
- `propose_payment` takes `amount`, `reason`, `policy_clause` and an optional
  `excess_reason_code`, and creates a payout with `requested_by` = the calling user and
  an audit row `copilot.payment_proposed` next to the payment service's own
  `payment.requested`, both naming the payment. At most one proposal per copilot run; a
  second `propose_payment` in the same run is `refused`. The idempotency key is made by
  the system for the run, never taken from the model. It never approves or executes; the
  requester still cannot approve their own payout.
- This extends ADR-003 and ADR-034, which say no model output reaches a payment
  function: the copilot's checked `propose_payment` is the one exception, and it only
  proposes. Extraction, coverage, damage and summary replies still cannot propose.

## Consequences

The copilot inherits every route's authorisation, so a role that cannot search cannot
search through the copilot. A copilot answer is never an action: the only write is a
proposal a different person must approve. Open: the copilot keeps no conversation
history between questions (one question, one run); a chat history would be a later ADR.
