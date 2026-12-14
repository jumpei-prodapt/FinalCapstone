---
id: ADR-097
title: The Streamlit workbench is a thin HTTP client; the demo identity is a picker over seeded bearer tokens kept server-side
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-14
sources:
  - PLAN.md sections 3 and 8 (Streamlit; the six sample questions pass from the screens)
  - AGENTS.md (authorisation is decided in the API and service layer, never in the UI; real SSO is a non-goal)
  - tests/support/api.py (callers authenticate with Authorization Bearer, as the workbench does)
  - "command: uv run pytest tests/integration/test_workbench_ui.py -q"
revisit_when: Real sign-in (SSO/OIDC) is in scope, or the workbench is served to anyone beyond the presenter's machine
reviewed: false
---

## Context

PLAN.md section 8 asks that Q1 to Q6 pass from the screens, and that the same claim looks
different to an investigator and a general adjuster. The API already decides every
request from the bearer token's user (re-read per request). The workbench needs a way to
act as different users in one demo, without real sign-in (a non-goal).

## Options

1. **Thin client, token picker.** Every screen calls the API over HTTP with the chosen
   user's token; a sidebar picks among users seeded by `scripts/demo/seed.py`, whose
   tokens are in `data/demo/tokens.json` (0600, git-ignored). The token stays in the
   server-side Streamlit session and goes only into the `Authorization` header. Costs: the
   UI machine can act as anyone in the file, which is acceptable only for a local demo.
2. **Paste a token.** No file, but slow on stage and the token is typed into a browser.
3. **Import the services in the UI process.** Fewer moving parts, but authorisation would
   no longer be exercised the way a client sees it, and the UI could bypass the API.

## Decision

Option 1. It keeps the API the only decision point (the screens only show what came
back; hiding a button is cosmetic and said so in the sidebar) and makes role switching a
single click in the demo.

Details decided with it:
- Refusals and holds are shown as the API's code, the HTTP status and a plain sentence
  (`ui/workbench/messages.py`); a 403 `restricted_document` also shows the `channel` field.
  `client.showErrorDetails` is `none`, so an unexpected error shows no stack trace.
- Values the API returns as tokens are shown as they are. Clear values appear only after a
  reveal call (`/payee/{v}/unmask`, `/documents/{id}/original`), which the API audits.
  Payee-change fields are password inputs, so clear account numbers are not drawn on screen.
- Text from a model, a document or a person (copilot answers, summary points, claim descriptions, every table cell) is shown literally (`st.text`, `st.dataframe`), never as Markdown or HTML, so an injected link or image is not live (PR #31 review).
- Money is formatted from the API's decimal strings with `Decimal` (Indian grouping and
  lakh), never float.
- Screens do not call the staff-only routes automatically for a garage or claimant
  (cosmetic: it avoids a refusal row on every redraw; the API refuses them anyway).
- The approval queue lists claims and payouts client-side (`GET /claims`, then
  `GET /claims/{id}/payments` per claim), with no new queue route.

## Consequences

The demo walks every question through the same API and audit as the tests. The token file
is a demo-only identity store (W100). The queue makes one call per claim (W101). The
settlement service lists no claims, so it executes by payment id.

## Authorship and review

`ui/` was written by Claude (Claude Code, Opus 5.5) and reviewed and tested by Claude: the
AppTest suite (`tests/integration/test_workbench_ui.py`), a browser walk of Q1–Q6 against a
freshly seeded API (`docs/demo-script.md`), and one read-only display check by Codex
(`codex_exec` profile `ui-check`; the run reported model `gpt-6.1-terra`) on 2026-12-14. From that check,
these were fixed: parties no longer reach the payout cards (a crash on the party payment
shape); chat history is kept per user and claim; "not computed yet" only for the
`*_not_found` code; batch failures keep their own status and reason; the approval queue
says when a claim's lists could not be read; a held damage run clears the older result;
a non-finite or huge amount is a validation message. What was left is in W101. A second
`ui-check` run on screens 4–6 (same day, same profile and model) confirmed those fixes and
found two more, both fixed: the fraud screen now shows refused reads instead of counting
them as unchecked, and a 409 on execution redraws the queue. No other model wrote code in
`ui/`.
