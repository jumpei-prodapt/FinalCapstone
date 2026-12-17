---
id: ADR-166
title: The authority limit and the reserve apply to a claim's committed total (every payment not rejected or reversed), checked under the claim lock at proposal (reserve, routing) and at approval (authority)
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the split-pay-fix session on 2026-12-17: chose "案1で承認 (Recommended)" to the question that stated option 1 as written here, with W325 and W326'
date: 2026-12-17
sources:
  - "app/payments.py propose (amount_paise > reserve_paise, required_approver_role(proposal.amount): per payment), approve (can_approve(Role(user.role), amount): per payment), approval_matches (can_approve(..., payment.amount)), total_paid (no callers)"
  - "app/domain.py PaymentStatus (proposed, approved, rejected, held, paid, reversed) and AUTHORITY_LADDER"
  - "command: grep -rn 'PaymentStatus.REJECTED\\|PaymentStatus.REVERSED' app (2026-12-17: no code sets either status; a voided approval sends the payment back to proposed)"
  - "command: the PM's repro (2026-12-17, main 2ff25a9): a claim with reserve Rs 1,79,000; adj_a proposes Rs 1,79,000 three times, adj_b approves each, each executes: 201/200/200 three times, Rs 5,37,000 paid, no excess reason"
  - docs/adr/ADR-009-approval-binding.md
  - docs/adr/ADR-063-payout-above-reserve.md
  - docs/adr/ADR-143-audit-every-payout-attempt.md
revisit_when: A route to reject, cancel or reverse a payment is built; a cumulative re-check at execution is wanted (an approver demoted after approving, W326); or the insurer's delegation of authority defines per-claim limits differently
---

## Context

Red line 3 needs the right approval for a payout. Today the authority limit, the approver
routing and the reserve check (ADR-063) look at one payment at a time, so splitting a payout
gets past all three: three Rs 1,79,000 payments on a claim with a Rs 1,79,000 reserve were
each approved by an adjuster (limit Rs 2,00,000) and paid, Rs 5,37,000 in all, with no
excess reason. The rule that decides the fix is how a claim's total is counted and where
it is checked.

## Options

1. **Committed total, checked at proposal and at approval under the claim lock
   (recommended).** A claim's *committed total* is the sum of its payments in any status
   except `rejected` and `reversed` (proposed, approved, held, paid). No code sets either
   today; a voided approval sends the payment back to `proposed`, so it still counts.
   - At proposal, under the claim lock: committed total plus the new amount above the
     claim's reserve needs `excess_reason_code`, else 409 `excess_reason_required` as
     today; the stored `required_role` is `required_approver_role` of that sum.
   - At approval, under the claim lock, before the status compare-and-set: the approver's
     limit must cover the committed total (this payment included), else 403
     `authority_limit` as today, audited as today. The per-payment first look before the
     lock stays.
   - At execution: unchanged (re-reads the approval, per payment). Every approval covered
     the committed total when it was given, and nothing leaves the committed total, so
     the total paid on a claim never exceeds the limit of the last approver of a paid
     payment on it.
   - The approval MAC does not bind the total: it is a fact about the claim, not a term of
     the payment, and it is re-read under the lock at the step that decides.
   - No new error code, no new column.
   Costs: a proposal made by mistake cannot be withdrawn (no route), so it keeps counting
   (W325); approving an earlier, smaller payment needs the authority for later proposals
   too, so the stored route of the earlier one can be lower than the role now needed
   (W326).
2. **Paid total only.** Count only `paid` (the ledger), checked at execution. Simple, but
   three proposals each within the reserve and the limit are all proposed and approved
   by an adjuster, and only execution refuses: the approver never saw the total, and the
   refusal comes after the approval. Does not meet "routing from the cumulative amount".
3. **Option 1 plus binding.** Store the committed total seen at proposal on the payment and
   bind it into the approval MAC, and re-check it at execution. Execution would then refuse
   an approval whose total changed. Needs a new column on `payment_requests` (no
   migrations here; existing demo databases break) and turns every new proposal on a claim
   into a voided approval for the others. More moving parts on the day of the freeze for
   little more safety than the lock already gives.

## Decision

Option 1 (owner, 2026-12-17). The total is a claim-level fact re-read under the lock at
the step that decides, so splitting a payout no longer splits the controls, with no new
column, error code or MAC field on the day of the freeze.

## Consequences

- The PM's repro: the first Rs 1,79,000 proposal passes; the second (Rs 3,58,000 committed,
  above the reserve) is refused 409 `excess_reason_required` without a code, and with a
  code is routed to a senior adjuster; an adjuster approving it is refused 403
  `authority_limit`.
- Q5 (Rs 4,20,000 on CL-30418, one payment, approved by a claims manager) and the demo
  seed (one Rs 1,82,000 payment on CL-30877) are unchanged.
- `exceeds_reserve_by` and the reserve shown on a payment stay per payment; the screens do
  not show the committed total yet (W326).
- Two protected tests asserted a per-payment route for Rs 4.2 lakh on a claim that already
  carried a Rs 1.5 lakh proposal (`tests/acceptance/test_copilot.py`,
  `tests/access_negative/test_copilot_injection.py`): that one assert in each now expects
  `claims_manager` (Rs 5.7 lakh committed). Owner, same session, 2026-12-17: "A: 仕様変更で修正
  (Recommended)" to the question that named both tests and the new value.
- `tests/integration/test_business_rule_gaps.py` P1 boundary test: the one-paisa-over case is
  now a second payment that takes the committed total one paisa over the limit.
- PM's independent review (advice, 2026-12-17), and what was done with each point:
  - an idempotent replay with the same key returns before the committed total is read, so
    it is the same payment and is not refused (tested);
  - the 403 is raised inside the locked transaction as an internal exception, rolled back,
    then audited with `_deny` in its own transaction, as `_ExcessReasonRequired` is;
  - execution gets no cumulative check: the naive "paid plus this within this approver's
    limit" refuses a valid order (an adjuster's Rs 1.79 lakh executed after a senior's
    Rs 1.79 lakh). The property is asserted instead by the random walk's new invariant I8
    (what a claim paid stays within the highest limit among the approvals of its paid
    payments). Positive control: with `app/payments.py` from main, seeds 5 and 6 of
    `PAYMENT_WALK_SEEDS=60` break I8; with this change none of the 60 do;
  - the committed total is not written on the approval audit row: audit rows carry no
    amounts (`tests/integration/test_recommendation_service.py`
    `test_a_refused_payout_is_audited_with_the_claim_and_no_amount`); W326 keeps it open;
  - `_excess_code_missing` at approval stays per payment: the committed total was judged
    under the lock at proposal, and later proposals are judged on their own total.
- Demo: rehearsing Q5 twice on one database routes the second Rs 4.2 lakh to a claims
  manager; `docs/demo-script.md` says to re-seed before each rehearsal (W325).
- Requirement id: none new; the tests are under `tests/integration/`.
