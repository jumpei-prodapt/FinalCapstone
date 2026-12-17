# E33: the HTMX web UI walked in a browser (Q1)

The web UI in `web/` (ADR-151, the V3 mock's layout since its third revision) is a second thin client of the API. This is one recorded run
of its browser walk, `web/browser_tests/test_q1_walk.py`, which is outside `make check`
(ADR-151 choice (a), W263).

## Run

| | |
|---|---|
| Date | 2026-12-17 05:02 UTC |
| Commit | branch `task/htmx-v3-mock` (ADR-151 third revision: the V3 mock's layout and the language switch) |
| Command | `WEB_EVIDENCE=1 uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests` |
| Browser | Google Chrome (installed; Playwright, `channel="chrome"`), headless, 1440×900 |
| Data | its own seed in `data/web-check/` (`scripts.demo.seed`), its own API and web UI; no model key |
| Result | 1 passed |
| Run by | an AI agent (Claude), not by a person |

## What the walk checks

1. Picks `adjuster_a` in the identity menu (a POST with the CSRF token).
2. The work queue lists `CL-30418`; opens it. The stage bar, *Next action* with the next
   owner (a UI label, W266) and the selected claim in the sidebar are shown.
3. *Run assessment*: `standard_review`, reserve ₹1,79,000.00.
4. *Coverage and evidence* → *Run coverage check*: held `llm_unavailable` (no key). The tab
   is the one marked, and the URL stays the claim's.
5. *Intake documents*: at least one document listed.
6. The Copilot drawer opens; a suggested question fills the box and sends nothing; *Ask*
   is held `llm_unavailable` and the box empties.
7. *Payment status*: the tab is the one marked (`aria-selected`, one only) and the
   conversation is still there.
8. A payout of ₹1,50,000.00 (within the reserve) is proposed on *Payment status*; the claim's
   payment approval page compares it with the estimate and the reserve and shows the check
   box with the sentence that the tick is not recorded; then the approval queue.
9. The same claim in Japanese (the switch), then back to English.
10. At the end, the page's localStorage is empty (htmx history cache off).

On every page: none of the values in `eval/canaries.json` is in the page's text, and the
browser console has no error (a CSP violation or a failed request would be one).

## Screenshots (`web-ui/`)

| File | Step |
|---|---|
| [q1-01-work-queue.png](web-ui/q1-01-work-queue.png) | 2 |
| [q1-02-claim-details.png](web-ui/q1-02-claim-details.png) | 2 |
| [q1-03-assessment.png](web-ui/q1-03-assessment.png) | 3 |
| [q1-04-coverage-held-without-key.png](web-ui/q1-04-coverage-held-without-key.png) | 4 |
| [q1-05-intake-documents.png](web-ui/q1-05-intake-documents.png) | 5 |
| [q1-06-copilot-held-without-key.png](web-ui/q1-06-copilot-held-without-key.png) | 6 |
| [q1-07-payment-status-with-copilot.png](web-ui/q1-07-payment-status-with-copilot.png) | 7 |
| [q1-08-payment-approval.png](web-ui/q1-08-payment-approval.png) | 8 |
| [q1-09-approval-queue.png](web-ui/q1-09-approval-queue.png) | 8 |
| [q1-10-claim-details-japanese.png](web-ui/q1-10-claim-details-japanese.png) | 9 |

## Found by the walk

- A browser POST was refused `csrf` while the tests passed: with `Referrer-Policy:
  no-referrer` Chrome sends `Origin: null` on a form POST, which the origin check refuses.
  Fixed with `same-origin` (ADR-151).
- After a tab switch the tab bar kept the first tab marked. Fixed by swapping the bar with
  the tab; `test_a_tab_answer_marks_the_tab_it_shows` failed before the fix, and step 6
  checks it in the browser.

## Not covered

Q4, Q5, Q6, the hold and the other roles are tested through the API's test client in
`tests/integration/test_web_screens.py`, `test_web_ui.py` and `test_web_hardening.py`
(in `make check`), not in a browser (W262). Q2, Q3, the trace and the reveals are not in
the web UI (W269). No model key: no model stage was shown (as E26).
Layout was looked at only at 1440×900 (W270).
