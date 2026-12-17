# UI review of the claims workbench (E28)

**Removed on 2026-12-17 (ADR-169).** The Streamlit workbench and the AppTest tests named
below are no longer in the repository; this page is the record of that review, at the
commits named. Its code and tests are at commit c90f00a; its screens, captured before the
removal, are in [streamlit-ui/](streamlit-ui/). The web UI that replaced it is reviewed in
[web-ui.md](web-ui.md) (E33).

What was checked on the Streamlit workbench (`ui/`), how, and with what result. Two
sources:

- **Browser walk**, 2026-12-16, manual, once, on one machine: a fresh demo seed, no
  `OPENAI_API_KEY`, main at 06a7d67, at 1440×900 and 1280×720, following
  [docs/demo-script.md](../docs/demo-script.md).
- **AppTest**, repeatable in `make check`: every screen as every demo role
  (`tests/integration/test_workbench_ui_sweep.py`, removed by ADR-169)
  and one test per defect found in the walk
  (`tests/integration/test_workbench_ui_fixes.py`, removed by ADR-169).
  Each defect test failed before its fix. AppTest renders no HTML, so layout findings rest
  on the single browser walk (W220).

The screenshots in [ui/](ui/) were **not** refreshed in this review; the owner captures
the ones needed for the slides with `make demo`. They also predate the V3/HIG layout below
(W240).

## After the V3/HIG layout (ADR-147, 2026-12-16)

The workbench was restyled after the walk: theme with an 18 px base font, English-only
sidebar page names, a claim overview card with the masked identifiers in a collapsed
expander, and four claim tabs (Assessment, Evidence, Investigation, Audit). **No browser
walk was made of it in the repository**; the walk above describes the earlier layout.

| What | How checked | Result |
|---|---|---|
| The chosen claim tab survives Pin, Unpin, Pin and an action inside the tab (*Open document*), and opening a tab sends only GET requests | AppTest, `test_the_chosen_claim_tab_survives_pin_unpin_and_an_action_without_writes` in `test_copilot_panel_ui.py` (removed by ADR-169); it failed before `on_change="rerun"` was added (the tab container was not state-tracked) | **Fixed** |
| Every screen as every demo role, no clear canary value on screen | AppTest sweep, unchanged, `make check` | Passes |
| W221 (cut-off tokens at 1280), W222 (trace columns), W223 (identifiers beside the pinned panel) | Not checked: AppTest renders no layout | **Open**; the 1280×720 check is the owner's rehearsal (W237) |
| Dark mode, keyboard | Not checked | Open (W238, W239) |

## Browser walk: demo steps

Roles are those the demo script names for each step; the walk followed the script.

| Screen | Role | Viewport | What was checked | Result |
|---|---|---|---|---|
| Claim, coverage checklist | per demo script (Q1) | 1440×900, 1280×720 | Q1 on CL-30418 without the model | Held with its code (`llm_unavailable`), as the script says |
| Approval queue, *Payee change* | per demo script (Q3) | 1440×900, 1280×720 | Q3: payee change on CL-30877 after approval | As expected |
| Claim (injury summary) | per demo script (Q4) | 1440×900, 1280×720 | Q4: who sees the injury summary on CL-29915 | As expected |
| Approval queue | per demo script (Q5) | 1440×900, 1280×720 | Q5: ₹4.2 lakh payout on CL-30418 | As expected |
| Claim | garage (Q6) | 1440×900, 1280×720 | Q6: garage asks for the medical report | As expected |
| Approval queue | per demo script (Not canned) | 1440×900, 1280×720 | Not canned: other claim, other amount | Held while an investigation is open, as expected |
| Trace log | claims manager | 1440×900, 1280×720 | The claim's trace | As expected; at 1280 the result, tokens and trace columns need horizontal scrolling (W222) |
| Tables with masked identifiers | — | 1280×720 | Token columns | Tokens cut off (W221) |
| Claim with the copilot panel pinned | — | not recorded | Masked-identifier table beside the panel | Shrinks to about 266 px (W223) |
| Fraud cases (cases table) | investigator | not recorded | Reading the table as text | Canvas (`st.dataframe`): text extraction cannot read it (W224, note) |

## Defects found in the walk

| Screen | Role | Viewport | What was checked | Result |
|---|---|---|---|---|
| Approval queue, *Payee change* tab | claims manager (AppTest) | browser (walk); AppTest | After a payee-change action the screen jumped back to *Payouts* | **Fixed**: the tabs are keyed and state-tracked (`key="approvals_tab"`, `on_change="rerun"`), so a redraw keeps the tab. Test `test_payee_change_action_keeps_the_payee_tab` |
| Coverage checklist | adjuster (AppTest) | browser (walk); AppTest | The empty state shown twice ("No facts…" and "None.") | **Fixed**: the facts table is drawn only when there are facts. Test `test_coverage_without_facts_says_so_once` |
| Fraud cases, *Investigation candidates* | adjuster (AppTest) | browser (walk); AppTest | Reasons cut off, `stage_not_checked` repeated 3–4 times | **Fixed**: each reason code once with its stages, e.g. `stage_not_checked (extraction, coverage, damage)`; also in the fast-track and standard-review tables. Test `test_investigation_reasons_are_listed_once_each` |
| Sidebar identity, approval queue | `senior_a` → `adjuster_a` (AppTest) | browser (walk); AppTest | A proposal recorded as made by `senior_a` after switching to `adjuster_a` | **Not reproduced.** See below |

### The identity switch (not reproduced)

Tested with AppTest through the real shell (`ui/app.py`, sidebar included) against the
real API with the demo seed, with both users in the picker and a recorder in front of the
API client that keeps the `Authorization` header of every call:

1. Start as `senior_a` on the approval queue, switch the picker to `adjuster_a`, propose a
   payout on CL-30418. The proposal's POST carried `adjuster_a`'s token, and the API
   lists the payment as requested by `adjuster_a`
   (`test_switched_identity_on_the_same_screen_acts_as_the_new_user`).
2. Start as `senior_a` on the claim screen, switch to `adjuster_a`, then open the approval
   queue and propose. Every call after the switch carried `adjuster_a`'s token, and the
   payment is requested by `adjuster_a`
   (`test_switched_identity_then_another_screen_acts_as_the_new_user`).

Both passed before any change. In the code, `ui/workbench/client.py` reads the token from
the session on every call and `ui/workbench/identity.py` sets it from the picker before
the page runs; the seed proposes only as `adjuster_a`. Not covered: the copilot panel
(its runs are held without the model, so it proposes nothing), two browser tabs, and
anything only a real browser does. The cause of the observation is unknown; it is
recorded in W220 with the check to make before the presentation.
