---
id: ADR-152
title: A read-only ai_ops role reads the AI monitoring report only, without payout, payee, unmask, data-load or security-event rights
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
date: 2026-12-16
sources:
  - "command: grep -n 'MONITORING_VIEW_ROLES' app/monitoring/api.py (claims_manager only, ADR-127)"
  - "command: grep -n 'AUDIT_VIEW_ROLES' app/workbench_api.py (senior_adjuster, claims_manager, investigator; gates the claim audit, the claim trace and the security events)"
  - "command: grep -rn 'CLAIMS_MANAGER' app --include=*.py (authority ₹25,00,000, payee change and approval, unmask, wording, reference and fraud-rate loads)"
  - "command: grep -n 'role' app/models.py (users.role is String(32): no enum type and no check constraint, so a new role needs no migration on SQLite or PostgreSQL)"
  - "command: sed -n 16,24p docs/ai-monitoring-alerts.md (Operations lead, AI owner, Security as separate roles; in production the platform team and the SOC)"
  - "command: uv run pytest -q tests/access_negative/test_ai_ops_role.py tests/integration/test_ai_ops_role.py"
revisit_when: Real authentication or SSO replaces the demo identities, the platform team names who runs model operations, or security operations need their own read of the security events
reviewed: false
approved_in: "Owner in the PM chat on 2026-12-16 chose the scope 「AI 監視だけ」 (no security events); then in the ai-ops-role session, answering 「両方を承認」 to the question 「ADR-152（AI 監視だけ）と、ADR-127 への注記を承認しますか？」"
---

## Context

ADR-127 (accepted, high) shows the AI monitoring view to `claims_manager` only.
`docs/ai-monitoring-alerts.md` gives the model, cost, abstention and drift checks to an AI
owner (in production, the model owner on the platform team). The system has no role for
that person.

So the only way to let an operations person read the monitoring view is to give them
`claims_manager`. That role also approves payouts up to ₹25,00,000 (the top of the staff
ladder), changes and approves payees, reveals clear values, and loads the wording, the
reference data and the fraud rates. Handing out that authority just to read operational
numbers breaks least privilege (red lines 1 and 3).

## Options

1. **Keep `claims_manager` only (ADR-127 as it is).** Costs nothing. It keeps the
   problem above, and a panel question on "who runs AI operations" has no answer in code.
2. **Move all AI operations to `claims_manager`.** One place, as today, extended to
   evaluation and alerts. Costs: the same over-privilege, now written down as the design;
   the name says business management, not operations.
3. **A read-only `ai_ops` role that reads the monitoring report only (chosen).** One enum
   value, one allow-list widened, one demo user, a negative test over every route, and
   documentation. The report holds counts, rates, durations, token counts, ₹ amounts,
   reason codes and bin shares only: no claim id, actor or value of any claim (ADR-127).
4. **Option 3 plus the security events** (`GET /audit/security-events`), so the same role
   also covers the alert document's Security row. Not chosen: the view lists, across every
   claim, the claim id, the staff and party usernames, payment, document and payee ids,
   and every investigation opened. That is far more than watching the model needs, and it
   would tell an operations reader which claims are under investigation and who handled
   them.
5. **Split into `ai_ops` and `sec_ops`.** Matches the alert document exactly. Costs twice
   the work for a prototype with one person behind both; the security events stay with
   the ADR-115 roles until a security team needs its own read.

## Decision

Option 3, as the owner chose on 2026-12-16 (in the PM chat, "AI monitoring only"): the
effect is that reading the model's numbers no longer requires handing out approval
authority. `claims_manager` keeps the view, because the operations lead decides the
business response (for example, pausing fast-track). The security events, the per-claim
audit trail and the per-claim trace keep their readers (ADR-115).

Approved by the owner on 2026-12-16, with the amendment note on ADR-127. It changes an
accepted high decision (ADR-127's readers), so the implementation commit carries
`Decision-Approved: ADR-152`, and the commit that adds the note to ADR-127 also
`Decision-Approved: ADR-127`.

## Plan (built)

- **Code:**
  - `app/domain.py`: `Role.AI_OPS = "ai_ops"`. It is in no role set, so every other check
    refuses it. `users.role` is a plain string column, so no migration.
  - `app/monitoring/api.py`: `MONITORING_VIEW_ROLES = {CLAIMS_MANAGER, AI_OPS}`.
- **Demo:** one `ai_ops` user in `scripts/demo/seed.py`, so the identity switch lists it.
  The workbench has no screen gating for it: every other screen shows the API's refusal
  with its code (the UI sweep checks that). `web/` is left to the htmx-web session.
- **Tests:**
  - **Negative** in `tests/access_negative/` (protected path, `Spec-Change:`): a
    hand-written table of every route but the monitoring one, checked against
    `app.routes` (a new route fails until it is added); each answers 403 (`role`, or
    `entitlement` on the two reveal routes) with exactly one denied audit row, both with
    real ids and with ids that exist nowhere (never 404).
  - **Positive:** `ai_ops` reads the report through the API and the monitoring screen;
    the read is audited; no canary value and no claim id appears.
- **Docs:** a threat-model row, weaknesses W271–W275, an amendment note on ADR-127, W126
  and the Who table of `docs/ai-monitoring-alerts.md`.
- `make check` green.

## Consequences

An operations person can watch the model without any money, payee, unmask or load right,
and without a cross-claim view of who handled which claim. Their refused attempts are
audited like everyone else's.

Still open:
- Security monitoring (the alert document's Security row) still needs an ADR-115 role
  (W271).
- `ai_ops` cannot look into one claim's trace to see why a model call was held (W273).
- Without real authentication, a role is still only a demo identity (non-goal, W272).
- Alerts are not delivered and there is no switch for the actions (W169).

If the work does not fit before the feature freeze (2026-12-17 20:00 IST), record the gap
as a weakness ("no operations role; reading the monitoring view needs approval
authority") and present option 3 as the design.
