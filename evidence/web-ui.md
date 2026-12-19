# E33: the HTMX web UI walked in a browser (Q1, and the redesign's P2 screens)

The web UI in `web/` (ADR-151; redesigned in its third revision) is a second thin client of the API. This is one recorded run
of its browser walk, `web/browser_tests/test_q1_walk.py`, which is outside `make check`
(ADR-151 choice (a), W263).

## Run

| | |
|---|---|
| Date | 2026-12-17 06:15 UTC (the first run, 2026-12-16 14:45 UTC, was of the first design) |
| Commit | branch `task/web-ux-redesign` (the redesign, ADR-151 third revision; the screenshots are in the same commit) |
| Command | `WEB_EVIDENCE=1 uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests` |
| Browser | Google Chrome 159.0.8154.107 (installed; Playwright 1.66.0, `channel="chrome"`), headless, 1440×900 |
| Data | its own seed in `data/web-check/` (`scripts.demo.seed`), its own API (port 8150 or the next free) and web UI (8750 or the next free); no model key |
| Result | 2 passed (2026-12-17, with P2 on branch `task/web-ux-p2`) |
| Run by | an AI agent (Claude), not by a person |

**Re-run 2026-12-19 on main 5406b9c (after ADR-179, #152).** The same command, Google Chrome
159.0.8154.110, no model key: first 4 passed and 1 failed. `test_claim_desk` still expected the
claim to open at 0/4 checks, but the seed now stores CL-30418's extraction, coverage and damage
from recorded replies, so it opens at 3/4. The test was updated to the new state (3/4 with the
"録音した応答" badge on the three recorded stages and none on fraud; 4/4 after the fraud check, with
the matching next step), then **5 passed** (73 s). Step 5 below now shows the coverage check
answered from the recorded reply with its badge, not held. Of the screenshots this run rewrote,
`q1-03-claim.png` and `q1-05-coverage-recorded-without-key.png` were looked at (tokens only, no
plate, no canary value) and committed; the others were left as they were. The same day the screens
were also walked by hand in the agent's browser pane on `make demo` (the badge on Q1, Q2's claims
and Q4; the claims operations screen as `claims_manager` and refused `role` to `adjuster_a`;
CL-60101's payout with `self_approval` refused and paid once), recorded in
[zip-dry-run.md](zip-dry-run.md).

## What the walk checks

1. Picks `adjuster_a` in the account menu (a POST with the CSRF token).
2. *My work* lists `CL-30418` under *Your turn*; selecting it shows its step, what it waits
   on and whose turn it is (a UI label, W266) beside the list.
3. *Run assessment* opens the claim on the *Assessment* tab: the stepper, the next-step card;
   *Masked identifiers* shows tokens only.
4. *Compute recommendation and reserve*: `standard_review`, reserve ₹1,79,000.00.
5. *Evidence* → *Run coverage check*: without a key, answered from the recorded reply with the
   badge "Recorded model reply" (ADR-179; held `llm_unavailable` before it). The Evidence tab is
   the one marked, and the URL stays the claim's (no `hx-push-url`).
6. The documents, in the same Evidence tab: at least one listed.
7. *Payout*: the tab is the one marked in the tab bar (`aria-selected`, one only).
   A suggested Copilot question fills the box and sends nothing; *Ask* is held
   `llm_unavailable`.
8. At the end, the page's localStorage is empty (htmx history cache off).

The second walk, `test_p2_screens_in_the_browser` (build order P2):

1. *New claim* as `intake_agent`: one form in five steps (incident, vehicle and estimate,
   claimant, payee, review), each step an anchor in the stepper beside it. Nothing is typed.
2. *Payout* → *Payee change* on `CL-30877`: `adjuster_a` requests the scenario's account;
   for `adjuster_b` the claim's next step reads *Payee change v2: call-back verification*
   (your turn), not the payout whose approval the change voided, and the section opens on
   *Verify by call-back* (the step marked current).
3. `garage_partner` opens its claim: *Your claim* instead of the next-step card, and the
   *Evidence* tab, documents first.
4. `claims_manager` → *Oversight* (AI monitoring) → 日本語: the page and its tables in Japanese.

On every page: none of the values in `eval/canaries.json` is in the page's text, and the
browser console has no error (a CSP violation or a failed request would be one).

## Screenshots (`web-ui/`)

| File | Step |
|---|---|
| [q1-01-my-work.png](web-ui/q1-01-my-work.png) | 2 |
| [q1-02-my-work-selected.png](web-ui/q1-02-my-work-selected.png) | 2 |
| [q1-03-claim.png](web-ui/q1-03-claim.png) | 3 (2026-12-19: 3/4, badges) |
| [q1-04-recommendation-reserve.png](web-ui/q1-04-recommendation-reserve.png) | 4 |
| [q1-05-coverage-recorded-without-key.png](web-ui/q1-05-coverage-recorded-without-key.png) | 5 (2026-12-19) |
| [q1-06-documents.png](web-ui/q1-06-documents.png) | 6 |
| [q1-07-payouts.png](web-ui/q1-07-payouts.png) | 7 |
| [q1-08-copilot-held-without-key.png](web-ui/q1-08-copilot-held-without-key.png) | 7 |
| [p2-01-new-claim-steps.png](web-ui/p2-01-new-claim-steps.png) | P2 1 |
| [p2-02-payee-verify-step.png](web-ui/p2-02-payee-verify-step.png) | P2 2 |
| [p2-03-party-view.png](web-ui/p2-03-party-view.png) | P2 3 |
| [p2-04-oversight-ja.png](web-ui/p2-04-oversight-ja.png) | P2 4 |

## Found by the walk

- A browser POST was refused `csrf` while the tests passed: with `Referrer-Policy:
  no-referrer` Chrome sends `Origin: null` on a form POST, which the origin check refuses.
  Fixed with `same-origin` (ADR-151).
- After a tab switch the tab bar kept the first tab marked. Fixed by swapping the bar with
  the tab; `test_a_tab_answer_marks_the_tab_it_shows` failed before the fix, and step 6
  checks it in the browser.

## Not covered

Q4, Q5, Q6's refusal, the payee change's later steps, the hold, the approvals screen and the other roles are tested through the API's
test client in `tests/integration/test_web_redesign.py`, `test_web_screens.py`,
`test_web_ui.py` and `test_web_hardening.py` (in `make check`), not in a browser (W262). No model key: no model stage was shown (as E26).
Layout was looked at only at 1440×900 (W270).
