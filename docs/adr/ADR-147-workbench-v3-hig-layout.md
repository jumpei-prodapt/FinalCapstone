---
id: ADR-147
title: The demo workbench uses the Copilot V3 layout adapted to Apple HIG (theme, claim overview card, four claim tabs, English sidebar names), UI only
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-16
sources:
  - docs/workbench-v3-ui.md (the design note and its HIG references, checked 2026-12-16)
  - https://developer.apple.com/design/human-interface-guidelines/tab-views (checked 2026-12-16)
  - https://docs.streamlit.io/develop/api-reference/layout/st.tabs (key and on_change, checked 2026-12-16)
  - "command: git diff --stat origin/main...HEAD -- app/ harness/ eval/ tests/acceptance/ AGENTS.md Makefile   (empty: no application, API or protected-path change)"
  - "command: uv run pytest -q tests/integration/test_copilot_panel_ui.py -k chosen_claim_tab"
revisit_when: The claim-screen header (what the claim waits for, whose turn; W190) is built, or the presentation is over and the mixed-language screen titles are revisited
reviewed: false
---

## Context

AGENTS.md lists UI polish as a non-goal. A restyle of the Streamlit workbench after the
offline Copilot V3 mock, adapted to Apple's Human Interface Guidelines, was prepared
outside the repository. The owner chose to adopt it after fixes on 2026-12-16 (relayed by
the PM, who had reviewed it: UI only, `make check` green on main). This records what is
adopted and the limits it keeps.

## Options

1. **Keep the current workbench.** No risk to the demo; the claim screen stays one long
   page and the mixed-language sidebar stays.
2. **Adopt the V3/HIG layout, UI only, with the review's fixes** (chosen). A theme
   (`.streamlit/config.toml`, base font 18 px), a logo, English sidebar page names, a claim
   overview card with the masked identifiers in a collapsed expander, four tabs (Assessment,
   Evidence, Investigation, Audit), Pin/Unpin labels and suggested questions that only
   prefill. Costs a re-rehearsal of the demo and leaves the evidence screenshots older than
   the screens.
3. **Adopt and also build the hub header** (what the claim waits for, whose turn). Needs new
   API data; too late before the feature freeze.

## Decision

Option 2: it makes the demo path shorter to show while changing no API route, permission,
financial rule or claim state. Every tab draws the same widgets and makes the same API
requests as before; opening a tab sends no write request. The tabs are keyed and
state-tracked (`key="claim_sections"`, `on_change="rerun"`), as the approval queue's tabs
since PR #75, so Pin/Unpin and an action's redraw keep the chosen tab; an AppTest checks it.

## Consequences

- Authorisation stays in the API (red lines 1–3 unchanged); a garage or claimant sees only
  the card and the documents, as before.
- The masked identifiers are one click away; the demo opens the expander for red line 1.
- AppTest renders no layout: font size, wrapping, the 1280×720 share, dark mode and keyboard
  use are not checked by tests (W220, W237–W239). The owner checks them at the rehearsal.
- `evidence/ui/` screenshots predate this change (W240).
- Left for after the presentation: the screen titles still mix English and Japanese, and the
  reserve caption wording is unchanged.
