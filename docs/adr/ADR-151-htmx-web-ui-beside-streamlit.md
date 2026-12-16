---
id: ADR-151
title: A FastAPI + Jinja + HTMX web UI in web/ calls the same API over HTTP; Streamlit stays as the demo fallback
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-16
approved_in: Owner in chat in the htmx-web session on 2026-12-16 ("ADR-151 を承認します"; base conditions as in the Fable review; scope every screen; whether HTMX is the main UI decided 2026-12-17 12:00 IST)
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

Option 2, approved by the owner on 2026-12-16 with two changes to the proposal:

- **Scope: every screen**, not only the pilot four. The web UI has the worklist, the claim
  (overview, what it waits on and who acts next, tabs for assessment, coverage, documents,
  photos, payouts, payee change, investigation and audit with the trace, and the Copilot
  panel), the approval queue (payouts and payee changes), fraud cases with the batch run,
  security events, AI monitoring and the first notice (claim form only).
- **Which UI is the main one** on stage is the owner's decision on 2026-12-17 12:00 IST.
  Until then the workbench is the main UI and the web UI the alternative path.

The owner's base conditions are those of the independent review the PM session asked of
Fable. That review had not reached this session when this record was written; where it
adds a condition not met below, it is recorded here and in `docs/weaknesses.md` when it
arrives.

It gives the screens a normal web page and a Playwright test that a later
React front end can keep, without moving any decision out of the API.

**Staged path.** Streamlit (week 1, every screen) → HTMX (pilot: worklist, claim detail,
approval queue, user switch; optionally the Copilot panel) → React only if one of these is
needed: offline use, real-time co-editing, complex client state, a mobile app, or a
dedicated front-end team. Each stage is a client of the same API; nothing in `app/` changes
for this UI.

**Thin client.** Every page and every write is one or more HTTP calls to the API with
`Authorization: Bearer <token>` of the chosen demo user. The web process holds no rule of
its own: authority limits, self-approval, holds, role refusals and masking are the API's,
shown as the API's code and a plain sentence. Hiding a button is cosmetic and says so.
Identifiers are shown exactly as the API returns them (tokens). The two reveals the API
offers (payee bank details, an original photo) are buttons that call the API's audited
reveal; the API decides who is entitled. A revealed photo is held in the web process for
one fetch by the same session within 60 seconds, because the CSP blocks `data:` images.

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
both call the same API. What the web UI shows narrower than the workbench (W269: the
monitoring chart, uploads at first notice, the copilot history) is shown in Streamlit.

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
