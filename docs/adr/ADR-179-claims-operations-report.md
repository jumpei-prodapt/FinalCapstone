---
id: ADR-179
title: A claims operations report (GET /monitoring/claims) for the claims manager only, with own-assumption thresholds
importance: high
criteria: [spec_change, presented_claim]
decided_by: human
status: accepted
date: 2026-12-19
sources:
  - "command: grep -n 'MONITORING_VIEW_ROLES\\|CLAIMS_MONITORING_VIEW_ROLES' app/monitoring/api.py"
  - "command: sed -n 1,40p tests/access_negative/test_ai_ops_role.py (ROUTES is hand-written: a new route fails the test until it is added and the ai_ops decision is made)"
  - "command: grep -n 'Option 4' -A8 docs/adr/ADR-152-ai-ops-read-only-role.md (ai_ops was kept away from claim ids and from which claims are under investigation)"
  - "command: grep -n 'IRDAI Master Circular 2024: surveyor' docs/business-case.md (decision within 7 days of the survey report, S3, a reprint)"
  - "command: uv run pytest -q tests/integration/test_claims_monitoring.py"
revisit_when: Real authentication or SSO names team leads who run queues, real traffic gives the thresholds a base, or ai_ops needs claim-flow numbers
reviewed: false
approved_in: "Owner in the ops-dashboard session chat on 2026-12-19, answering 「claims_manager のみ (Recommended)」 to who may read GET /monitoring/claims and 「このまま採用 (Recommended)」 to the thresholds"
---

## Context

W126: the claims metrics are not computed. ADR-127 built the AI side (`GET
/monitoring/ai`) for the claims manager and, since ADR-152, the read-only `ai_ops` role.
The claims side (queues, holds, cycle times, the recommendation mix, payouts that needed a
higher authority) has no endpoint or screen. Two things need a decision: who reads it,
and the thresholds it flags, which will be shown at the evaluation (`presented_claim`).
Any new route must be added to the hand-written route list of the protected test
`tests/access_negative/test_ai_ops_role.py` (`spec_change`).

What the report holds: counts, rates, durations in hours, role names, reason codes and
**claim ids** of the items waiting longest (at most 10 per list) and of open
investigations. No name, phone, account, plate, VIN, address, token or amount of a claim.

## Options

1. **The claims manager only (recommended).** One role, the one that already sees every
   claim and decides the business response (ADR-127). `ai_ops` stays as ADR-152 set it: it
   reads the AI report and is refused here, which the protected test then checks
   (one route added to its ROUTES list, refused for `ai_ops`).
2. **Also `ai_ops`.** Lets the platform team see queues next to model health. Costs: it
   reopens ADR-152 (accepted, high), whose option 4 was refused because an operations
   reader would learn which claims are under investigation; this report lists exactly
   those claim ids. A variant with the ids removed for `ai_ops` adds a second shape of the
   report to test.
3. **Also the senior adjuster** (team lead). Useful for running a team's queue. Costs: a
   wider reader set across every claim, not only the claims a senior handles; no
   requirement asks for it yet.

Thresholds (all "higher is worse", same rating as the AI view: no_data / low_volume /
green / amber / red), own assumptions except where named:

| Check | Amber | Red | Min count |
|---|---|---|---|
| Oldest held item (stage hold or payment hold), hours | 24 | 72 | 1 |
| Oldest payout waiting for approval, hours | 24 | 72 | 1 |
| Oldest payee change waiting, hours | 24 | 72 | 1 |
| Oldest open investigation, hours | 360 (15 d) | 720 (30 d) | 1 |
| Intake → first recommendation, P95 hours | 24 | 72 | 5 |
| Intake → payout executed, P95 hours | 168 (7 d) | 360 (15 d) | 5 (near IRDAI MC 2024: decision within 7 days of the survey report; counted here from intake) |
| Approvals beyond the approver's authority | any | any | 0 (red line 3) |
| Approvals by the requester | any | any | 0 (red line 3) |

The fast-track rate, the referral rate and the share of payout requests above the
adjuster's authority are shown without a status: they describe the business mix, and no
source gives a target.

## Decision

Option 1, with the thresholds above, as the owner chose on 2026-12-19. The one reason:
the report lists the claim ids of open investigations, which ADR-152 kept away from `ai_ops`.

## Consequences

- The claims manager sees the queue and the flow on one screen beside AI monitoring.
- `ai_ops` keeps its narrow read; the protected route test gains one refused route.
- The state part (queues, ages) is taken at the time of the read, not at the window's end;
  cycle times count only claims that reached the step (a young window looks faster).
- Stage states are computed per open claim with the recommendation's own rule
  (`stage_states`), one set of queries per claim: fine for the demo and a few thousand open
  claims, a summary table or an index is needed before production volume.
