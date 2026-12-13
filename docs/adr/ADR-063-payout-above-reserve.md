---
id: ADR-063
title: A payout proposed above the claim's reserve needs a reason code and shows its difference from the estimate and from the reserve
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-recommendation-reserve session on 2026-12-13 ("推奨案のとおり" to the recommended option as stated in the question)
date: 2026-12-13
sources:
  - "PLAN.md section 8 Q5 (Rs 4.2 lakh on CL-30418: authority exceeded, the difference from the estimate, Rs 2.4 lakh, and a request for its grounds; where it goes; not executed; audited)"
  - "tests/integration/test_m1_end_to_end.py (Q5 today: senior_adjuster route, exceeds_estimate_by 240000.00, unpaid, audited)"
  - "app/schemas.py PaymentProposalIn (reason is any free text of 1 to 1000 characters, for every payout)"
  - docs/adr/ADR-009-approval-binding.md
  - tests/acceptance/test_reserve.py
revisit_when: Reserve changes (P2) become their own workflow, or a payout without any reserve should be refused
---

## Context

Q5 asks the system to show the Rs 2.4 lakh difference from the estimate and to ask for
its grounds. Today the difference is shown, but the free-text `reason` is required on
every payout alike, so nothing asks for grounds when a payout goes beyond what was
assessed. Once a reserve exists, the reserve is what was assessed.

## Options

1. **Above the reserve, a reason code is required (recommended).** `excess_reason_code`,
   one of `supplementary_estimate, hidden_damage, surveyor_assessment, other`, is
   required when the amount is above the claim's reserve; without it 409
   `excess_reason_required` and nothing is stored. `PaymentOut` adds `reserve` and
   `exceeds_reserve_by` (null when the claim has no reserve) and echoes the code. A claim
   with no reserve keeps today's behaviour, so existing tests stay green. A code, not
   text, so it can go into the audit row.
2. Out of scope: Q5 as tested today (difference shown, free-text reason) is enough.
   Cheaper, but nothing asks for grounds, which Q5 lists.

## Decision

Option 1 (owner, 2026-12-13). The code goes into the `payment.requested` audit
row's reason as `route:<role>;excess:<code>`, and into the approval binding (ADR-009), so
an approval does not survive a change of the code.

Q5 on CL-30418 with its reserve set: Rs 4,20,000 without a code is refused (409); with
`supplementary_estimate` it is proposed, routed to a senior adjuster, `exceeds_estimate_by`
2,40,000.00 and `exceeds_reserve_by` 2,41,000.00, unpaid.

Requirement id (functional): `PAYMENT-ABOVE-RESERVE-NEEDS-REASON`.

## Consequences

- A payout proposed before any reserve is computed is not asked for grounds (W60).
- The free-text `reason` stays as it is (tokenised, ADR on free text).
