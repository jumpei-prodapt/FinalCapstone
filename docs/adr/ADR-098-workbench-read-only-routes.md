---
id: ADR-098
title: Two read-only routes for the workbench, a claim's audit trail and its investigation cases, role-checked first and audited
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-14
sources:
  - app/workbench_api.py
  - app/recommendation.py INPUT_ACTIONS (stage inputs; the new audit actions are not among them)
  - "command: uv run pytest tests/integration/test_workbench_routes.py -q"
revisit_when: An auditor or compliance role is added, or audit rows start to carry anything but ids, codes and actor names
reviewed: false
---

## Context

Q5 must show the audit record of a refused payout, Q6 that the garage's refusal is
audited, and staff need to see why a payout is held (an open case). The API had no read
route for either: audit rows were readable only in tests, and an investigation's id came
back only to the investigator who opened it.

## Options

1. **`GET /claims/{id}/audit` and `GET /claims/{id}/investigations`**, each with a fixed
   role set, the role checked before the claim is looked up, a refusal audited (403
   `role`), and an allowed read audited too (`audit.viewed`, `investigation.listed`).
2. **A global audit search.** More useful to compliance, but it would expose every
   claim's trail to one query and needs paging and filters; not needed for the demo.
3. **Show nothing.** The demo would have to assert the audit rows verbally.

## Decision

Option 1, with these role sets:
- audit trail: senior adjuster, claims manager, investigator (the roles that oversee or
  investigate a claim). Adjusters, intake, the settlement service and parties are refused.
  This is also a visible role difference on one claim (PLAN.md section 8).
- investigation cases (status, reason code, opener, time): adjuster, senior adjuster,
  claims manager, committee, investigator. Never intake or a party (no tipping off).

Audit rows hold ids, action names, outcomes, reason codes and usernames only (app/audit.py),
so the trail carries no clear sensitive value. The new actions are not stage inputs, so
reading never makes a stage stale (a test checks it).

## Consequences

Each read adds an audit row, so the trail grows with every look (W102). The role sets
are ours; the PDF names none.
