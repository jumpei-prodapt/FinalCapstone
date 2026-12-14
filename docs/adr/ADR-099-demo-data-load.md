---
id: ADR-099
title: Demo data loads in one command through the API in process, into git-ignored data/demo with locally generated keys
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-14
sources:
  - scripts/demo/seed.py, scripts/demo/env.py, scripts/demo/serve.py
  - tests/support/fraud.py and tests/support/copilot.py (how the acceptance tests file the same scenarios)
  - "command: uv run python -m scripts.demo.seed (about 7 s on the presenter's Mac, 2026-12-14)"
revisit_when: The demo moves to PostgreSQL or another machine, or data generator v2 replaces the fixtures
reviewed: false
---

## Context

There was no one-command way to load CL-30418, CL-30877, CL-29915 and the Chennai batch
with users and tokens. The fixtures exist (`tests/fixtures/synthetic`, data generator v1)
and the acceptance tests file them through the API, but only inside tests.

## Options

1. **Seed through the API in process** (`fastapi.testclient` over `create_app` with the
   same settings as the server), so every record passes intake, tokenisation and audit as
   in production. Users are created with `app.users.create_user` (there is no user API).
2. **Insert rows directly.** Faster, but skips tokenisation and the audit chain.
3. **Seed over HTTP to a running server.** Same checks as 1, but needs the server up first.

## Decision

Option 1. `scripts/demo/env.py` writes `data/demo/demo.env` once (SQLite URL, pepper,
vault and document keys generated on this machine, mode 0600) and keeps it across
reseeds, so stored documents stay readable; the seed deletes and rebuilds
`data/demo/demo.db` and rewrites `tokens.json`. `scripts/demo/serve.py` runs uvicorn on
127.0.0.1 with the same file. `OPENAI_API_KEY` is never written; the owner sets it in the
shell that runs the server.

What is loaded: the ten fixture claims with photos and estimates (CL-30431 lands on
CL-30418 as a duplicate, so nine claims), CL-30418's email, transcript and scan, CL-29915
with the 30-page injury report of the acceptance tests (pages 7, 8 and 19 unreadable,
declared `medical_report`) and a garage and a claimant linked to it, and on CL-30877 a
payout proposed by one adjuster and approved by another on the intake payee. The injury
report is built by `tests.support.copilot.injury_report_pdf`, reused rather than copied.

## Consequences

The "Chennai flood batch" is the ten synthetic claims plus CL-29915 (ten claims in the
system), not 2,600 (W103). The seed imports a test helper (W103). No model is called by
the seed: stages that need the model run from the workbench.
