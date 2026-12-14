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

What the audit trail leaves out (found by the PM's review of PR #30, multi-review with agy):
- **Investigation-note rows** (`investigation.note*`: a note added, notes read, a refusal)
  for every role but the investigator. Their target is the note id, and senior adjusters
  and claims managers are outside the investigation unit (ADR-078, NEG-FRAUD-NOTES). The
  prefix is one constant in `app/audit.py`, shared with the copilot's claim history.
- **Not left out, unlike the copilot's history**: `copilot.*` rows and denials. The trail
  is for overseeing a claim, so who asked the copilot and who was refused what is the point
  of it (Q5 and Q6 show those rows). The copilot's history leaves them out for another
  reason: they would feed the model its own past runs. `access.*` is a log event, never an
  audit action, so there is nothing to drop.
- **The target of a refused party link** (`claim.party_link`, denied): it is the username as
  staff typed it (`app/parties.py`), which may name no user and could be a phone, account or
  PAN value. The route returns those rows with `target_id` empty. Fixed at the source too
  (owner's choice on 2026-12-14): a `user_not_found` refusal stores no target, and NEG-IDOR
  (`tests/access_negative/test_idor.py`) says so, changed with `Spec-Change:`. A refusal
  for an existing user (`party_role_mismatch`, `user_inactive`) keeps the username, a
  system identifier. The route's guard stays, for rows written before the fix (W101).

Other audit rows hold system ids, action names, outcomes, reason codes and usernames
(checked by reading every `target_id=` and `reason=` write in `app/` on 2026-12-14), so the
trail carries no clear sensitive value. The new actions are not stage inputs, so
reading never makes a stage stale (a test checks it).

## Consequences

Each read adds an audit row, so the trail grows with every look (W102). The role sets
are ours; the PDF names none.
