---
id: ADR-151
title: A FastAPI + Jinja + HTMX web UI in web/ calls the same API over HTTP; Streamlit stays as the demo fallback
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-16
approved_in: Owner in chat in the htmx-web session on 2026-12-16 ("ADR-151 を承認します"; base conditions as in the Fable review; whether HTMX is the main UI decided 2026-12-17 12:00 IST), and later that evening in the same chat, asked "5 画面を先に確かめ、残りは別の PR で用意しますか？", answered "別PRで用意する" (five screens in this pull request, the other screens in a separate one); and on 2026-12-16 in the same chat, asked whether to approve changing the scope to every screen (the reveals and the trace in HTMX too, pull request #92), answered "承認する"; and on 2026-12-17 in the same chat, asked to approve the third revision (the V3 mock's layout and flow, work going on past 12:00 IST, pull request green by 15:00, freeze 20:00) and to choose the language, answered "全て作成。日本語と英語の切り替えも追加" and then "APIの追加等は一旦保留。" (every UI-only item of the gap list, a Japanese/English switch, no API change for now); and later that day, asked whether to add the go rule and the conditions of the PM's independent review to the third revision, chose "承認する (推奨)"
sources:
  - ADR-097 (the workbench is a thin HTTP client; demo identity is a picker over seeded tokens kept server-side)
  - AGENTS.md (authorisation is decided in the API on every request, never in the UI)
  - https://htmx.org/docs/#security (htmx security notes on escaping, CSP and htmx.config.allowEval, checked 2026-12-16)
  - https://github.com/bigskysoftware/htmx/blob/master/LICENSE (Zero-Clause BSD, checked 2026-12-16)
  - https://jinja.palletsprojects.com/en/stable/api/#autoescaping (select_autoescape, checked 2026-12-16)
  - https://owasp.org/www-community/SameSite (SameSite=Strict, checked 2026-12-16)
  - https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html (synchroniser token, checked 2026-12-16)
  - "command: uv run pytest -q tests/integration/test_web_ui.py"
  - "command: uv run --group browser python -m pytest -q -p no:cacheprovider web/browser_tests  (the Playwright Q1 walk, outside make check)"
revisit_when: The presentation is over; or offline use, real-time co-editing, complex client state, a mobile app or a dedicated front-end team is needed (then React); or real sign-in (SSO/OIDC) comes into scope
reviewed: false
---

## Context

The Streamlit workbench (ADR-097, ADR-147) passed Q1–Q6 from the screens, but it redraws
the whole page on every click and cannot be styled or tested like a normal web page. On
2026-12-16 the owner asked for an HTMX + Jinja web UI as today's top priority, with
Streamlit kept as the demo fallback. The presentation tells a staged story: Streamlit
(week 1) → HTMX (pilot) → React only when needed. Every stage calls the same API, so the
red-line tests hold whichever UI is in front. This decision is high because it changes the
screen shown at the evaluation (`presented_claim`).

## Options

1. **Keep Streamlit only.** No risk before the freeze (Thu 2026-12-17 20:00 IST). The demo
   keeps full-page redraws, and there is no browser test that would carry over to a later UI.
2. **HTMX + Jinja in a separate process, Streamlit kept** (recommended). A small FastAPI app
   in `web/` renders HTML on the server and calls the API over HTTP with the chosen user's
   bearer token, as the workbench does. No build step, no Node, one vendored script. Costs
   two UIs to maintain until one is retired, and a second security surface (a browser
   session, forms) that needs CSRF protection and a CSP.
3. **React (or another single-page app) now.** Buys rich client state, but needs a build
   chain, a token in the browser or a back-end-for-front-end anyway, and more than one day.

## Decision

Option 2, approved by the owner in this session's chat on 2026-12-16 ("ADR-151 を承認します";
base conditions as in the independent review by Fable, relayed by the PM session; whether
HTMX is the main UI decided 2026-12-17 12:00 IST).

**Revision of the evening of 2026-12-16.** The review's conditions written out below, the
five-screen scope and the Go/No-Go rule. The owner first said "every screen"; the PM's
chat relayed "five screens"; asked in this session's chat, the owner chose five screens in
this pull request, checked first, and the other screens prepared in a separate pull request
built on this one. Whether that second pull request is merged is the owner's decision; if
it is, this record's scope changes again, with the owner's approval.

**Second revision: every screen (pull request #92), approved by the owner in this session's
chat on 2026-12-16 ("承認する").** The other seven screens come back
with the review's conditions applied to them (below). The review advised leaving the
reveals out of the web UI; with #92 they are in, as the owner's scope decision, on these
terms: a reveal is a POST that the API decides and audits, every role is offered it, the
bank details are drawn once in a no-store fragment and kept nowhere, and an original photo
is kept in the web process's memory for the session that revealed it, for one minute,
behind an unguessable URL.

**Third revision: the V3 mock's layout and flow, approved by the owner in this session's chat
on 2026-12-17 ("全て作成。日本語と英語の切り替えも追加"; then "APIの追加等は一旦保留。").**
The web UI reproduces the layout, the screens and the flow of the owner's V3 Copilot mock
(kept outside the repository) as far as the live API allows: the shell (sidebar, selected
claim, identity menu), the work queue (filters, search, what to check, next owner), the
claim details (stage bar, hero card, the mock's three tabs with every other tab under
"More", next action, summary), a payment approval screen per claim (amounts compared,
cited clause, a confirm box), an audit history page, the Copilot drawer, the payee-change
timeline, the fraud screen, the intake form layout, and a Japanese/English switch (a UI
preference kept in the web session; English with Japanese subtitles by default, because
the presentation is in English). Only class A of the gap list: templates, CSS, `web/` and
existing API routes. What the mock simulates is not built, and what needs the API to
change (class B) waits, by the owner's word; both are listed in `docs/workbench-v3-ui.md`
and `docs/weaknesses.md`. The thin-client rule is unchanged: nothing in the browser decides,
nothing is simulated, a refusal is shown as the API's code. The 12:00 IST stop below is
lifted: the pull request is due green by 15:00 IST and the feature freeze is 20:00 IST. The
risk is the demo: it must be rehearsed again on the new layout, and Streamlit stays the
fallback.

Go rule, in place of the 12:00 IST go/no-go: the HTMX UI opens first only if the owner has
walked Q1 on the new layout before the 20:00 IST freeze and said so in chat; otherwise
`OPEN_FIRST` in `scripts/demo/launch.py` stays `"workbench"` and `make demo` opens what it
opens today.

Conditions of the third revision (from the PM's independent review, 2026-12-17):
- No change to `app/`, to protected paths, to the CSP, to the cookie or CSRF handling, or to
  the Streamlit workbench.
- No inline script and no `hx-on`; no SVG or wording copied from the mock.
- The new pages (approval, history, guide, gaps) send only GETs to the API; no page makes
  more reads than it did before except the claim page's recommendation for its summary
  (four reads; the same refusals as the old default tab).
- The web session keeps only a claim id (`last_claim`, cleared on an identity switch) and
  the language (`en` or `ja`): no answers, no tokenised values, no images.
- The stage bar, the next owner and the approval check box are display only. The check
  box is the browser's `required`; web/ sends the approval either way and the page says the
  tick is not recorded (W312).
- The switch-role button posts `/identity` with a seeded demo user taken from the users
  file by role; no role name is written in `web/`.
- The 8 tab URLs and their test ids stay. No test is deleted and no assertion loosened.

**Scope: every screen of the workbench.** The worklist, the claim (overview, what it waits
on and who acts next, masked identifiers, tabs for recommendation and reserve, coverage,
documents, photos blurred with the reveal of an original, payouts, payee change with the
reveal of bank details, investigation, audit and trace), the Copilot panel pinned on the
right, the approval queue (payouts and payee changes; approve, and execute by payment id),
first notice by phone, fraud cases, security events, AI monitoring and the identity
switch. Five of them came first (#88); the other seven in #92. The Streamlit workbench
keeps every screen as the fallback.

**Go/No-Go: the owner decides on Thu 2026-12-17 12:00 IST.** Go needs both: the pull
request's `check` is green, and the owner has walked Q1 (or Q5) once in the HTMX UI
themself.

- Go: the HTMX UI is the main demo. `make demo` opens it first: one commit that sets
  `OPEN_FIRST = "web"` in `scripts/demo/launch.py` (the workbench is still opened when the
  web UI is not running; `tests/unit/test_demo_launch.py` covers both).
- No-Go: the demo is Streamlit only; HTMX is one slide (the staged path and the security
  design). `make demo` stays as it is.
- HTMX work stopped at 12:00 IST in the second revision; the third revision (above) lifts
  that: the V3 layout is due by 15:00 IST and nothing in the web UI changes after the
  20:00 IST freeze but fixes.

**Which scene in which UI (if Go).** The two UIs keep separate sessions: on a switch, pick
the same user again in the other UI's identity box before the step.

| Scene | UI | Steps there |
|---|---|---|
| Q1 CL-30418: what it needs, coverage, reserve | HTMX | worklist → claim → compute → coverage (held without the key) → Copilot |
| Q2 disaster batch: fast-track, investigate | HTMX | *Fraud cases* (batch run) |
| Q3 payee change on CL-30877 | HTMX | *Payee change* tab: request, verify, approve or send back; the voided approval shows on the *Payouts* tab |
| Q4 injury report summary | HTMX | *Documents* → *Summarise* as `adjuster_a` (refused) and `injury_handler` |
| Q5 ₹4.2 lakh payout | HTMX | *Payouts* → propose; *Approval queue* → approve; execute by id; the *Audit & trace* tab |
| Q6 garage asks for the medical report | HTMX | `garage_partner` → *Documents* → open by id (`restricted_document`); the *Audit & trace* tab |
| Role difference, open-investigation hold | HTMX | *Investigation* → open a case, notes; execute → `open_investigation` |
| Trace log, security events, reveals | HTMX | *Audit & trace*, *Security events*, reveal on *Payee change* and *Photos* |

**The review's conditions, each with a test** (`tests/integration/test_web_hardening.py`
unless named):

1. An idempotency key is drawn into each form that creates something and sent as
   `Idempotency-Key` (the API's propose route and first notice; the web UI does not
   upload): a double click or a resent form gives one proposal or one claim; a form without
   a key of ours is not sent
   (`test_web_screens.py::test_a_double_click_or_a_resent_form_proposes_one_payout`,
   `test_web_screens.py::test_a_first_notice_without_a_key_of_ours_is_not_sent`).
2. Path elements: each id is checked against its pattern (claim id, UUID, the API's clause
   pattern), and every API path passes `web/api.py::safe_path` (plain segments, never `.`
   or `..`, nothing to percent-encode) before it is sent.
3. Host and Origin: `TrustedHostMiddleware` (127.0.0.1, localhost, [::1]); the Origin of a
   POST must be the Host (`Origin: null` is refused).
4. No GET changes anything (`test_web_screens.py::test_no_get_route_sends_anything_but_a_get_to_the_api`);
   a revealed original is read, not taken, and expires on its own
   (`test_web_screens.py::test_a_revealed_photo_expires_after_a_minute`).
5. The CSRF token is compared with `secrets.compare_digest`; every identity switch starts a
   new session id.
6. htmx history cache off: `historyCacheSize: 0` in `<meta name="htmx-config">`,
   `hx-history="false"` on the body, no `hx-push-url`; `Cache-Control: no-store` on every
   page and fragment. The browser walk checks that localStorage is empty.
7. Fixed sentences for 404, 422 (FastAPI's default echoes the input), 500 (no exception
   text in the page; web/ writes no log of its own, W264) and an unreachable API; an API code that is not a plain
   snake_case word is shown as `unrecognised_code`.
8. Jinja `autoescape=True`, fixed; every attribute value quoted; no `|safe`.
9. `/identity` takes a user name from the list only, never a token; the cookie has a name
   of its own (`claims_copilot_htmx_sid`), as cookies are not kept apart by port.
10. Launch: the web UI gets the `withheld()` environment (no model key); if it fails or
    stops, the API and the workbench go on (`watch(optional=...)`); `make demo` opens the
    workbench first; jinja2 is a direct dependency. The Makefile and CI are not changed.
11. Where mypy and bandit do not look (they cover app/ and harness/): no canary value in
    any page or log of a walk through every screen as six roles, no rejection wording on
    those pages, web/ imports nothing from app/ and writes no role name or rupee limit into
    a screen (the "next to act" label is the one, display-only, exception: W266). API codes
    that read as a rejection (`denied`, `rejected`, `declined`, `denials`) get a screen
    label, and `data-code` keeps the code (W268). A row in `docs/threat-model.md` (UI-6).
12. Copilot panel: the model's text is drawn as escaped text only; a suggested question
    only fills the box; a hold is shown with a fixed sentence, for a reason the web UI does
    not know too (`wording_withheld`, `copilot_time_budget`), and a held answer's text is
    never drawn.

Also from the review: no screen names a role. Every role is offered the same tabs and
buttons and the API answers each; a role whose claim list is refused (the settlement
service, or `ai_ops` from ADR-152) sees a fixed sentence (W268).

It gives the screens a normal web page and a Playwright test that a later
React front end can keep, without moving any decision out of the API.

**Staged path.** Streamlit (week 1, every screen) → HTMX (every screen; five
first: worklist, claim detail, Copilot panel, approval queue, user switch) → React only if one of these is
needed: offline use, real-time co-editing, complex client state, a mobile app, or a
dedicated front-end team. Each stage is a client of the same API; nothing in `app/` changes
for this UI.

**Thin client.** Every page and every write is one or more HTTP calls to the API with
`Authorization: Bearer <token>` of the chosen demo user. The web process holds no rule of
its own: authority limits, self-approval, holds, role refusals and masking are the API's,
shown as the API's code and a plain sentence. Hiding a button is cosmetic and says so.
Identifiers are shown exactly as the API returns them (tokens); revealing a value is an
API call that the API decides and audits, as in the workbench.

**Security design.**
- Jinja autoescape on for every template (`select_autoescape` on html, and the default for
  strings); no `|safe` on any value from the API, a document, a model or a person.
- A server-side session: the browser holds only an opaque random session id
  (`secrets.token_urlsafe(32)`) in a cookie that is `HttpOnly`, `SameSite=Strict`,
  `Path=/`. The API token, the user name and the CSRF token live in the web process's
  memory, keyed by that id. Sessions are lost when the process restarts (the user picks an
  identity again). The cookie is not `Secure` because the demo serves plain HTTP on
  127.0.0.1; it must be once served over HTTPS.
- CSRF: a per-session synchroniser token on every POST, sent as a hidden form field and, for
  HTMX requests, as the `X-CSRF-Token` header (from a `<meta>` tag through `hx-headers`).
  A POST without the matching token is refused with 403 before any API call. The identity
  switch is a POST too, so a cross-site page cannot switch the user.
- `htmx.min.js` is vendored in `web/static/` with its version and licence (0BSD) recorded in
  `web/static/VENDORED.md`; no CDN. `htmx.config.allowEval` and `includeIndicatorStyles`
  are off, and no `hx-on` attributes are used, so the page needs no `unsafe-eval` or
  `unsafe-inline`.
- A strict Content-Security-Policy on every response: `default-src 'none'; script-src
  'self'; style-src 'self'; img-src 'self'; connect-src 'self'; form-action 'self';
  frame-ancestors 'none'; base-uri 'none'`, plus `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: same-origin` (with `no-referrer` Chrome sends `Origin: null` on a form POST, which the origin check refuses) and `Cache-Control: no-store` on pages.
- Errors show a fixed sentence and the API's code; no exception text, body or token is shown
  or logged. The web process does not log request bodies.

**Demo identity (ADR-097).** The same picker as the workbench: the users and tokens written
by `scripts/demo/seed.py` to `data/demo/tokens.json` (0600, git-ignored). The header shows a
select of users; choosing one POSTs to `/identity` (CSRF-checked), which stores that user's
token in the server-side session and starts a fresh CSRF token. The role label beside the
name comes from the same file; the API re-reads the user on every request, so a wrong label
grants nothing. Demo only: whoever reaches the web process can act as any seeded user, which
is acceptable only on 127.0.0.1.

**Playwright.** Choice (a): the browser walk of Q1 stays out of `make check` (it needs a
browser: it drives the installed Google Chrome, so nothing is downloaded, but CI has none;
the Makefile and CI workflow are protected). It runs with a documented
command, its packages sit in a separate dependency group (`browser`) that `make setup` does
not install, and one run is recorded as evidence E33. The pytest suite in `make check`
covers roles, masking, CSRF, the canaries and "every POST goes to the API" without a browser.

**Fallback rule.** `make demo` starts the web UI on its own port next to the workbench. If
the web process fails to start or stops, the launcher reports it and keeps the API and the
workbench running. On stage, if the HTMX UI misbehaves at any point, switch to the Streamlit
tab and continue the script there (`docs/demo-script.md`); both show the same data because
both call the same API. Every scene can be shown in either.

## Consequences

The screens become ordinary HTML that a browser test drives, and the same Playwright
test can be kept when a React front end replaces them. Two UIs must be kept in step until
one is retired (a weakness, W261–W270). The web session store is in memory and single
process; a pilot with more than one web process needs a shared store. The demo identity is
still a demo-only token file.

## Authorship and review

Proposed by Claude (Claude Code, Opus 5.5) on 2026-12-16. The PM session asked Fable for an
independent review; the owner approved in chat on 2026-12-16 with the scope and timing
changes above.
