# E33: the HTMX web UI walked in a browser (Q1)

The web UI in `web/` (ADR-151) is a second thin client of the API. This is one recorded run
of its browser walk, `web/browser_tests/test_q1_walk.py`, which is outside `make check`
(ADR-151 choice (a), W263).

## Run

| | |
|---|---|
| Date | 2026-12-16 14:33 UTC |
| Commit | c3f8e12 (branch `task/htmx-web`) |
| Command | `WEB_EVIDENCE=1 uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests` |
| Browser | Google Chrome 159.0.8154.107 (installed; Playwright 1.66.0, `channel="chrome"`), headless, 1440×900 |
| Data | its own seed in `data/web-check/` (`scripts.demo.seed`), its own API (port 8150 or the next free) and web UI (8750 or the next free); no model key |
| Result | 1 passed in 9.76 s |
| Run by | an AI agent (Claude), not by a person |

## What the walk checks

1. Picks `adjuster_a` in the identity box (a POST with the CSRF token).
2. The worklist lists `CL-30418`; opens it. The header shows *Waiting on* and *Next to act*
   (a UI label, W266); *Masked identifiers* shows tokens only.
3. *Compute recommendation and reserve*: `standard_review`, reserve ₹1,79,000.00.
4. *Coverage* → *Run coverage check*: held `llm_unavailable` (no key).
5. *Documents*: at least one document listed.
6. *Payouts*: the tab is the one marked in the tab bar (`aria-selected`, one only).
7. A suggested Copilot question fills the box and sends nothing; *Ask* is held
   `llm_unavailable`.

On every page: none of the values in `eval/canaries.json` is in the page's text, and the
browser console has no error (a CSP violation or a failed request would be one).

## Screenshots (`web-ui/`)

| File | Step |
|---|---|
| [q1-01-worklist.png](web-ui/q1-01-worklist.png) | 2 |
| [q1-02-claim.png](web-ui/q1-02-claim.png) | 2 |
| [q1-03-recommendation-reserve.png](web-ui/q1-03-recommendation-reserve.png) | 3 |
| [q1-04-coverage-held-without-key.png](web-ui/q1-04-coverage-held-without-key.png) | 4 |
| [q1-05-documents.png](web-ui/q1-05-documents.png) | 5 |
| [q1-06-payouts.png](web-ui/q1-06-payouts.png) | 6 |
| [q1-07-copilot-held-without-key.png](web-ui/q1-07-copilot-held-without-key.png) | 7 |

## Found by the walk

- A browser POST was refused `csrf` while the tests passed: with `Referrer-Policy:
  no-referrer` Chrome sends `Origin: null` on a form POST, which the origin check refuses.
  Fixed with `same-origin` (ADR-151).
- After a tab switch the tab bar kept the first tab marked. Fixed by swapping the bar with
  the tab; `test_a_tab_answer_marks_the_tab_it_shows` failed before the fix, and step 6
  checks it in the browser.

## Not covered

The other screens and Q2 to Q6 are tested through the API's test client in
`tests/integration/test_web_screens.py` and `tests/integration/test_web_ui.py` (in
`make check`), not in a browser (W262). No model key: no model stage was shown (as E26).
Layout was looked at only at 1440×900 (W270).
