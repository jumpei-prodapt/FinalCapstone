---
id: ADR-152
title: A read-only ai_ops role sees AI monitoring and security events, without payout, payee, unmask or data-load rights
importance: high
criteria: [red_line_control, spec_change]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - "command: grep -n 'MONITORING_VIEW_ROLES' app/monitoring/api.py (claims_manager only, ADR-127)"
  - "command: grep -n 'AUDIT_VIEW_ROLES' app/workbench_api.py (senior_adjuster, claims_manager, investigator; gates the claim audit, the claim trace and the security events)"
  - "command: grep -rn 'CLAIMS_MANAGER' app --include=*.py (authority ₹25,00,000, payee change and approval, unmask, wording, reference and fraud-rate loads)"
  - "command: grep -n 'role' app/models.py (users.role is String(32): no enum type and no check constraint, so a new role needs no migration on SQLite or PostgreSQL)"
  - "command: sed -n 16,24p docs/ai-monitoring-alerts.md (Operations lead, AI owner, Security as separate roles; in production the platform team and the SOC)"
revisit_when: Real authentication or SSO replaces the demo identities, or the platform team names who runs model operations
reviewed: false
---

## Context

ADR-127 (accepted, high) shows the AI monitoring view to `claims_manager` only. The
security-events view (`GET /audit/security-events`, ADR-115) is open to senior adjusters,
claims managers and investigators. `docs/ai-monitoring-alerts.md` gives model, cost and
drift checks to an AI owner (in production, the platform team) and the blocked and
`unknown_tool` events to Security (in production, the SOC). The system has no role for
either of them.

So the only way to let an operations person read the monitoring view is to give them
`claims_manager`. That role also approves payouts up to ₹25,00,000 (the top of the staff
ladder), changes and approves payees, reveals clear values, and loads the wording, the
reference data and the fraud rates. That breaks least privilege (red lines 1 and 3). It
also makes the top approver the reviewer of the security events that record their own
approvals and reveals, which is a separation-of-duties problem.

## Options

1. **Keep `claims_manager` only (ADR-127 as it is).** Costs nothing. It keeps the
   problem above, and a panel question on "who runs AI operations" has no answer in code.
2. **Move all AI operations to `claims_manager`.** One place, as today, extended to
   evaluation and alerts. Costs: the same over-privilege, now written down as the
   design; the name says business management, not operations.
3. **Add a read-only `ai_ops` role (recommended).**
   - `ai_ops` reads `GET /monitoring/ai` and `GET /audit/security-events`, nothing else.
   - The security events hold ids, codes and usernames only: sequence, time, claim id,
     actor username, action, outcome, reason code and a system target id (a refused party
     link's typed target is withheld, and investigation-note rows are left out for every
     role but the investigator). No personal, financial or health value.
   - It is in no other allow-list: no claim list or read, documents, photos, facts,
     coverage, copilot, recommendation, fraud, payment, payee, approval, reveal or load
     route.
   - The per-claim audit trail and trace (`/claims/{id}/audit`, `/claims/{id}/trace`)
     stay with the ADR-115 roles: they carry business context about one claim, which an
     operations reader does not need.
   - `claims_manager` keeps the monitoring view, because the operations lead decides
     the business response (for example, pausing fast-track).

   Costs: one enum value, two allow-lists, one demo user, negative access tests and
   documentation changes.
4. **Split further into `ai_ops` and `sec_ops`.** Matches the alert document exactly.
   Costs: twice the work for a prototype with one person behind both.

## Recommendation

Option 3. It is the smallest change that removes the need to hand over payout authority
just to read operational numbers, and it gives the alert document's "AI owner" a role in
code. Security events go to the same role in the prototype; option 4 is the production
shape, recorded under Consequences.

Recorded as `proposed`. Not built until the owner approves it in chat. It changes an
accepted high decision (ADR-127's viewers), so the implementation commit needs
`Decision-Approved: ADR-152`.

## Plan if approved

- **Code:**
  - `app/domain.py`: `Role.AI_OPS = "ai_ops"`. It is not in `STAFF_ROLES` or any other
    role set, so every existing check refuses it. `users.role` is a plain string column,
    so no migration.
  - `app/monitoring/api.py`: `MONITORING_VIEW_ROLES = {CLAIMS_MANAGER, AI_OPS}`.
  - `app/workbench_api.py`: a separate `SECURITY_EVENTS_VIEW_ROLES = AUDIT_VIEW_ROLES |
    {AI_OPS}`; the per-claim audit and trace keep `AUDIT_VIEW_ROLES`.
- **Workbench (Streamlit):** the `ai_ops` identity sees only the AI monitoring screen and
  the security-events part of the trace log. Cosmetic: the API decides. `web/` is left to
  the htmx-web session.
- **Demo:** one `ai_ops` user in `scripts/demo/seed.py`, so the identity switch lists it.
- **Tests:**
  - **Negative** in `tests/access_negative/` (protected path, `Spec-Change:`): `ai_ops`
    gets 403 on every route of the app's route table except its two, so a new route is
    covered without editing the test; refusals are audited where the route audits other
    refusals.
  - **Positive:** `ai_ops` reads both views, each read is audited, and no canary value
    from `eval/canaries.json` appears in them.
- **Docs:** the role tables, a threat-model row, weaknesses W271–W275, and a note on
  ADR-127 and W126 that their reader set is now wider.
- `make check` green.

## Consequences

An operations person can watch the model and the refusals without any money or unmask
right. Their refused attempts are audited like everyone else's.

Still open:
- Security events name staff usernames and claim ids to `ai_ops`; in production the SOC
  would see pseudonymous actor ids (W271).
- Security operations share the role with AI operations (option 4 is the production
  shape, W272).
- Without real authentication, a role is still only a demo identity (non-goal, W273).
- Alerts are not delivered and there is no switch for the actions (W169).

If the work does not fit before the feature freeze (2026-12-17 20:00 IST), record the gap
as a weakness ("no operations role; reading the monitoring view needs approval
authority") and present option 3 as the design.
