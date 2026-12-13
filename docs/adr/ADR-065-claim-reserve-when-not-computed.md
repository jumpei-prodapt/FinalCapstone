---
id: ADR-065
title: A recalculation that cannot compute the reserve keeps the claim's last reserve, and a payout refused for want of a reason code is audited
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the recommendation-reserve session (I7) on 2026-12-13 ("Keep last reserve (Recommended)" and "Audit as denial (Recommended)", both options as stated in the question)
date: 2026-12-13
sources:
  - docs/adr/ADR-061-reserve-formula.md ("the claim's reserve is set to the amount"; without an input the reserve is not computed)
  - docs/adr/ADR-063-payout-above-reserve.md (a claim with no reserve keeps today's behaviour, no reason code asked)
  - "AGENTS.md red line 3 (every step audited); app/payments.py (authority and self-approval refusals are audited denials)"
  - "command: uv run pytest tests/acceptance/test_reserve.py tests/integration/test_recommendation_service.py -q"
revisit_when: Reserve changes (P2) become their own workflow with approval, or a payout without any reserve is refused
---

## Context

ADR-061 sets the claim's reserve whenever the reserve is computed, and returns `reserve:
null` with `reserve_not_computed` when an input is missing. It does not say what happens to
a reserve the claim already has when a later run cannot compute one (the schedule replaced
with a period that no longer holds the incident date, say). That matters for red line 3:
ADR-063 asks for a reason code only above the claim's reserve, so a claim whose reserve
goes back to null is no longer asked for grounds. ADR-063 also does not say whether the
409 `excess_reason_required` refusal is audited.

## Options

What a run that cannot compute the reserve does to the claim's reserve:

1. **Keep the last computed reserve (recommended).** The recommendation shows `reserve:
   null` and the missing input; the claim keeps its last reserve, so a payout above it is
   still asked for grounds. No audit row, because nothing changed. Costs: for a while the
   claim shows a reserve the latest recommendation could not recompute.
2. Clear it to null (audited `reserve.cleared`). The claim mirrors the latest run, but a
   missing input silently removes the reason-code check for the next proposal.

The 409 `excess_reason_required` refusal:

1. **Audit it as a denial (recommended):** `payment.request`, outcome denied, reason
   `excess_reason_required`, with the claim id, in its own transaction, as the authority
   and self-approval refusals are. Nothing else is stored.
2. Do not audit it, like other 409 conflicts (`payment_not_awaiting_approval`).

## Decision

Option 1 in both cases (owner, 2026-12-13): a run that cannot compute the reserve leaves
the claim's last reserve as it is, and the refusal is audited as a denial. Keeping the
reserve decided it: a missing input must not remove a payout control.

## Consequences

- The claim's reserve changes only when a run computes one (`reserve.set`); it never goes
  back to null on its own.
- A payout proposed after an input went missing is still judged against the last reserve.
- Each refused proposal leaves one denied audit row with the claim id and no amount.
