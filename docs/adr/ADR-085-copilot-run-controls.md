---
id: ADR-085
title: A copilot run stops when its user is revoked; tools without a route get fixed roles; the copilot drops medical-report hits and citations; runs are capped
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the impl-copilot-traces session on 2026-12-13, choosing "Stop the run (Recommended)" for a revocation during a run and "Approve as written (Recommended)" for the tool roles, the medical-report filter and the caps, from the options as written in this ADR
date: 2026-12-13
sources:
  - docs/adr/ADR-075-copilot-contract.md (each tool runs as the calling user, re-read before it runs; a refused tool returns forbidden and the agent goes on)
  - docs/adr/ADR-072-medical-documents-restricted.md (a medical report is never chunked or embedded)
  - "app/fraud/service.py CHECK_ROLES (the roles of GET /claims/{id}/fraud-signals)"
  - "command: uv run pytest tests/integration/test_copilot_service.py tests/access_negative/test_copilot_revoked_role.py -q"
revisit_when: A tool gets a route of its own, or the copilot keeps a conversation across questions
---

## Context

ADR-075 fixes the copilot's contract but leaves four things to the implementation, each
part of a red-line control: what a run does once its user is revoked, which roles may run
the tools that have no matching route, whether the copilot relies only on intake to keep
medical text out of its results, and how much one run may do.

## Options

Revocation during a run:

1. **Stop the run (recommended).** The tools of that turn are `forbidden` and audited as
   `access.denied` reason `revoked`; the model is not asked again and the answer is held
   (202, `access_revoked`). Buys: no model answer goes to a revoked user. Costs: a
   departure from "the agent goes on", which ADR-075 wrote for refused tools.
2. **Go on.** Every later tool is `forbidden` too and the model still answers (200).
   Costs: the revoked user's request still gets generated text.

Tool roles, medical filter and caps:

1. **As implemented (recommended).** `policy_lookup` (the insurer's wording) and
   `claim_history` (as `GET /claims/{id}`) for all staff; `garage_info` for the fraud
   view's roles (adjuster, senior adjuster, claims manager, investigator), audited as
   `estimate.view` when refused. `document_search` drops any hit on a medical report and
   a citation of a medical report's page is dropped, even if one was indexed. At most 20
   tool calls per run (later calls `refused`, not run) and an answer of at most 20,000
   characters (longer: held `llm_output_invalid`).
2. **`garage_info` for all staff**, the rest as 1. Costs: the injury handler and intake
   read estimate items they have no route to today.

## Decision

Accepted: option 1 for both (owner, 2026-12-13). To give revocation option 1's stated
effect (no model answer goes to a revoked user), the user is also read again right
before the answer is returned; revoked then, the answer is held as `access_revoked`.

## Consequences

A revoked user gets 202 with the tool calls that were refused and nothing else. The
copilot's own filter means a medical report indexed by mistake (an upload declared later,
or a bug in extraction) still does not reach the copilot's answers. Tested in
`tests/integration/test_copilot_service.py`.
