---
id: ADR-130
title: The claim screen becomes the hub (tabs, what blocks it and who is next) with a claim-scoped copilot panel in Streamlit (pinned column or right-side dialog), over the unchanged stateless copilot route, with citations re-checked by the API when opened
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the ux-design-record session on 2026-12-16. Chose option 1 ("fine, but the current flow is far too hard to follow; check whether React could be fastest"), then, after the React and mock-wiring options were costed, "Redesign the flow in Streamlit (Recommended)" (option 1 with the flow redesign below). Also chose "Delete from the session (Recommended)" for the previous user's history and "Allow (Recommended)" for the two read-only routes and the tighter citation check
date: 2026-12-16
sources:
  - docs/adr/ADR-075-copilot-contract.md (route, six tools, checked citations, proposals)
  - docs/adr/ADR-097-workbench-thin-client-and-demo-identity.md (thin client, demo tokens kept server-side, literal text)
  - docs/adr/ADR-007-copilot-proposes-only.md
  - "ui/app.py (seven separate pages) and ui/screens/claim.py (one long page, no tabs)"
  - "ui/screens/chat.py (history key chat:{username}:{claim_id}; citations shown as a table that opens nothing)"
  - "app/copilot/agent.py _checked_citations and _is_page (this claim's attached, non-medical pages; page OCR status not checked)"
  - "app/copilot/api.py (POST /claims/{claim_id}/copilot takes only the question: no earlier turns reach the model)"
  - "tests/integration/test_workbench_ui.py (16 AppTest tests over the real API, every rendered text scanned for canaries)"
  - "command: .venv/bin/python -c \"import streamlit, inspect; print(streamlit.__version__, inspect.signature(streamlit.tabs), inspect.signature(streamlit.dialog))\" (1.68.0: tabs take key and on_change; dialog takes position left|center|right)"
  - "The offline HTML mock (outside the repository, read 2026-12-16): one file of about 130 KB, plain JavaScript in one inline script, no framework, no fetch, simulated replies, 12 innerHTML writes"
  - "Owner's UX handoff and business-workflow notes (outside the repository, 2026-12-15), section 2 'Copilot in the claim'"
revisit_when: After the presentation, if the workbench should look like the mock (options 3 and 5 below); or the copilot needs earlier turns as context; or the evaluation asks for a copilot outside a claim
---

## Context

The owner's UX handoff asks for "Ask Copilot about this claim" on the claim detail screen:
a side panel on desktop that can be pinned and unpinned, one conversation kept while the
user moves between the claim's screens, a citation that opens the clause or document page
of this claim, and a panel that closes, hiding earlier history, when the claim or the user
changes. Today the workbench has seven separate pages, each with its own claim picker; the
claim page is one long page; the copilot lives on a separate `Chat` page
(`Chat → Ask the copilot`) whose citations are a table that opens nothing. The owner
judged this flow "far too hard to follow". An offline HTML mock with simulated replies
shows the target; it is a mock, not the product.

What must not move: the copilot is the one route of ADR-075 (staff roles, six tools, each
run as the calling user, one proposing write); the screens decide nothing (ADR-097);
unread, restricted and unknowable states are shown as such; the AI never approves, pays,
rejects or changes a payee, and a proposed payout is never shown as an approval.

### What Streamlit 1.68 can and cannot do here

| Need | Streamlit 1.68 | Consequence |
|---|---|---|
| Pinned side panel | `st.columns([3, 2])`: the panel is the right column of the claim screen. `st.chat_input` works inside a column. | Pinned works. The column is not sticky: it scrolls with the page. Fixed positioning would need injected CSS, which we do not rely on. |
| Unpinned panel | `st.dialog(position="right", width="large")`, opened by the button. | A dialog is modal: while it is open the page behind it cannot be used. It closes on dismiss or a page change. Pinned is the mode for working beside the claim. |
| One conversation across the claim's views | Tabs on one page share the run; `st.session_state` also survives page changes inside `st.navigation`. | Continuity holds across the claim's tabs. State is per browser tab and lost on reload, as today. |
| Tabs that remember the selection | `st.tabs(..., key=..., on_change="rerun")` keeps the selected tab across reruns and runs only the open tab. | A citation can switch to the right tab; only the open tab calls the API. |
| Rerun cost | Every question reruns the page script; `@st.fragment` reruns only the panel. | The panel is a fragment, so asking does not re-fetch the claim. |
| Mobile | Columns stack below about 640 px; the dialog takes the width. | On a phone the panel is the full-width dialog. Not tested on a phone. |
| Separate OS window, always-on menu | Not available. | Not built (the handoff asks for neither). |

## Options

1. **Streamlit: claim screen as the hub, with a claim-scoped panel (chosen).** The mock's
   information architecture moved into Streamlit; details under Decision. Buys: the
   handoff's behaviour on the stack we have; the 16 AppTest tests with their canary scan
   and ADR-097 stay; about 1 to 1.5 days (estimate, not measured). Costs: it will not look
   like the mock; the panel scrolls with the page; unpinned mode blocks the page while open.
2. **A button that switches to the existing Chat page with the claim chosen.** About an
   hour. Costs: no side-by-side reading, citations still open nothing, and the flow the
   owner found hard to follow stays.
3. **The claim screen and panel in React (Vite), served same-origin by FastAPI; other
   screens stay in Streamlit.** Buys: closest to the mock; React escapes text by default.
   Costs (estimate 2 to 3 days): the demo token must live in the browser (changes
   ADR-097); a Node toolchain, a lock file and `npm audit` in the security gate (Makefile
   and workflows are protected paths); the UI canary tests rebuilt (Playwright or
   similar); two UIs in the demo. High risk against the feature freeze of 2026-12-17
   20:00 IST.
4. **The panel in `st.sidebar`.** Costs: the sidebar already holds navigation and the
   demo identity; it is on the left, narrow, and collapses on small screens.
5. **The mock's HTML and CSS wired to the real API with build-free JavaScript.** Buys: the
   look of the mock fastest. Costs (estimate 1.5 to 2 days): every `innerHTML` write must
   be rewritten before untrusted text (model answers, OCR, emails) reaches it, or it is a
   script-injection hole; the token lives in the browser; no UI tests.

## Decision

Option 1, accepted by the owner. React (3) and the wired mock (5) are recorded for after
the presentation (`revisit_when`). The rules below are the acceptance criteria for P1-2.

**The claim screen is the hub.**
- One shared claim choice at the top. Under it a header: claim id, status, and what the
  claim is waiting for and whose turn it is (from what the API returns: missing documents,
  missing inputs of the reserve, open investigation, open payee change, payouts waiting
  for approval by a named role). An empty or failed read is shown as "unknown", never as
  "nothing to do".
- Below the header, tabs with a key: Overview, Documents, Coverage, Photos and fraud,
  Payments, Audit. They reuse what the existing screens show for one claim; the separate
  pages stay for cross-claim work (approval queue, fraud cases, trace log).
- "Ask Copilot about this claim" in the header opens the panel.

**The panel.**
- Pinned: the right column of the claim screen. Unpinned: a right-side dialog. The pin
  choice is kept in the session.
- The panel belongs to one claim and one user. The history key stays
  `chat:{username}:{claim_id}`. When the shared claim changes, the panel closes and shows
  only the new claim's history. When the demo identity changes, every `chat:*` entry of
  the previous user is deleted from the session, not hidden, because one browser plays
  several users in the demo (ADR-097).
- Continuity is display only. The route stays stateless: each question reaches the model
  alone (ADR-075). The panel says "Each question is answered on its own." Sending earlier
  turns to the model is a separate decision, not taken here.
- The `Chat` page stays for document summaries and as the route the demo names until the
  panel lands.

**Citations open through the API.**
- A citation is `{document_id, page}` or `{clause_code}` (ADR-075). Opening one is a read
  through the API, never a link the screen builds from model text. The API checks again
  that the document belongs to this claim, that this user may read it (a medical report
  is "restricted", shown with the API's code, ADR-072), and the page's OCR status ("not
  readable" for a page that was not read, never filled in). A clause opens from the
  wording in force for this claim. A citation that cannot be checked is shown as "could
  not be verified", not dropped silently.
- P1-2 adds two read-only routes for this, staff roles only, with the same role and
  medical-report checks as `GET /documents/{document_id}`:
  `GET /claims/{claim_id}/documents/{document_id}/pages/{page}` and
  `GET /claims/{claim_id}/clauses/{clause_code}`. Responses carry tokenised text only.
- `_checked_citations` keeps a page only if that page was read (`ocr_status` done or not
  required). A citation to an unread page is dropped and the response counts the drops,
  as document summaries do with `dropped_points`. (Today it is kept: W181.)

**Proposal is not approval.**
- A `propose_payment` result shows in the panel as "Proposed payout · waiting for
  approval by <required role> · not approved · not paid", linked to the Payments tab. The
  panel has no approve, execute, payee or investigation control. Text from the model is
  shown literally (ADR-097).
- Held answers show the API's reason; refusals show the code; a tool call that was
  `forbidden` or `refused` is listed as such; no answer is never shown as "nothing found".

**Not in scope.** Multi-agent copilot, a separate window, sticky positioning, phone
testing, the mock's look.

## Consequences

- P1-2 can start: UI restructuring, a tighter citation check, two read-only routes. No
  change to the copilot's tools, the gateway, payments or payees.
- Tests P1-2 adds (under `tests/integration/` and `tests/unit/`): the panel shows only
  this user's and this claim's history; an identity switch deletes the previous user's
  history; a citation to another claim's document, a medical report or an unread page
  does not open; a proposal is labelled as not approved; the canary scan covers the
  new tabs and the panel.
- The live demo keeps `Chat → Ask the copilot` until P1-2 lands; the offline mock is shown
  as a mock (docs/demo-script.md).
- Left open: multi-turn context; phone layout; the mock's look (options 3 and 5).
- Weaknesses: W180 (continuity is display only), W181 (unread-page citations kept today),
  W182 (Streamlit panel limits).
