---
id: ADR-132
title: On a claim opened by first notice, a payout cannot be proposed without a declared estimate, and cannot be approved or executed without a payee that went through the checked payee workflow (designed only)
importance: high
criteria: [red_line_control, spec_change]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - "app/payments.py request (a payout can be proposed with no reserve: excess check reads 'no_reserve'), _approve (binds payee_in_force; none is 404 payee_not_found), execute (payee_state must be consistent with a version in force)"
  - "app/claims.py payee_state and payee_in_force (in force: version 1 FROM_INTAKE or APPROVED)"
  - "app/domain.py PayeeVerification and PayeeStatus (FROM_INTAKE is in force without an out-of-band check)"
  - docs/adr/ADR-009-approval-binding.md
  - docs/adr/ADR-063-payout-above-reserve.md
  - docs/adr/ADR-065-claim-reserve-when-not-computed.md
  - docs/adr/ADR-070-payee-change-workflow.md
  - docs/adr/ADR-131-first-notice-before-estimate-and-payee.md
revisit_when: ADR-131 is decided or built, or the owner wants form-intake payees verified too (option 3)
---

## Context

ADR-131 lets a claim exist without an estimate or a payee. The payment workflow was built
for claims that always have both. What happens today on such a claim, read from the code:

- **Propose.** Allowed with no reserve (`no_reserve`: the excess-reason rule of ADR-063
  does not apply), and the proposal does not check the estimate.
- **Approve.** Binds the approval to the payee in force (ADR-009); with no payee it
  refuses (404 `payee_not_found`). It fails closed, but the code does not say why.
- **Execute.** Re-reads the payee state and refuses unless one version is in force and
  the state is consistent.
- **Payee in force.** Version 1 written by the full intake form (`from_intake`) is in
  force without any out-of-band check; only changes go through ADR-070 (requested,
  verified by someone else, approved by a third person).

A payee added later to a first-notice claim must not become version 1 `from_intake`: that
would let one person type an account that is payable at once, without the checks a change
gets. The owner's handoff asks that a missing or unverified payee stop approval and
execution, and that a missing estimate stop the reserve and fast-track.

## Options

1. **Gate each step and route the first payee through ADR-070 (recommended).**
   - A payee added after intake is requested, verified out of band by someone else and
     approved by a third person, exactly as a change. Only `approved` is in force.
   - Propose is refused with 409 `estimate_missing` while the claim has no declared
     estimate.
   - Approve is refused with 409 `payee_missing` while no payee is in force (today a bare
     404 `payee_not_found`).
   - Execute keeps its re-read: no payee in force refuses, and an open payee change
     already refuses with `payee_change_pending`.
   - Buys: the gates say why; no account is payable without two other people; only refusals
     are added. Costs: three more refusal codes and their tests.
2. **Write the later payee as version 1 `from_intake`, as the form does.** Buys: no new
   workflow step. Costs: an account becomes payable on one person's word. The handoff's
   "unverified" stop is not met.
3. **Option 1, and also require verification of form-intake payees before approval.**
   Buys: one rule for every claim. Costs: changes accepted ADR-070 behaviour, the seeded
   demo (Q3, Q5) and existing acceptance tests. Too large before the presentation; an
   owner decision.

## Decision (proposed)

Option 1. Every new condition is a refusal added before an existing check; none replaces
or skips one.

How red line 3 (no payout without the right approval) stays intact:

| Control (existing) | Effect of this design |
|---|---|
| Authority limit by role, no self-approval (ADR-009) | Unchanged; checked after the new gates. |
| Hold while an investigation is open | Unchanged. |
| Approval bound to amount and payee version, re-checked at execution (ADR-009) | Unchanged. A payee approved after a payout was proposed is the version the approval binds; a later change voids it (ADR-070). |
| Re-read state right before execution | Unchanged; also refuses when no payee is in force. |
| Idempotent execution, every step audited | Unchanged. Each new refusal writes a `payment.request` or `payment.approve` denial with its reason code (`estimate_missing`, `payee_missing`), no values. |
| Nothing filled to pass a check (ADR-131) | No zero estimate, no placeholder account; NULL stays NULL. |

Impact by area:

- **API.** New 409 codes on `POST /claims/{claim_id}/payments` and `POST /payments/{id}/approve`.
  The first payee uses `POST /claims/{claim_id}/payee` and the existing verification and
  approval routes. `request_change` already refuses only when a change is open, so on a
  claim with no payee it would add version 1 as `pending_verification`; a test must pin
  that. The out-of-band check calls a channel on file (`phone_on_file`), so the first
  notice must keep the reporter's phone (ADR-131 question 1). No change to `/execute`.
- **Storage.** None beyond ADR-131. The payee table already allows a claim with no
  version; `payee_state` already treats it as "no payee in force".
- **Reserve and recommendation.** Unchanged. No itemised estimate means no reserve and
  standard review. Whether a declared estimate alone should allow a proposal while the
  reserve is not computed is open question 2.
- **Copilot.** `propose_payment` gets the same 409 `estimate_missing` as the route and
  reports `refused` (ADR-075). The copilot still cannot add or approve a payee.
- **Screens.** The claim header (ADR-130) shows "Payee: none in force · waiting for
  verification by …" and "Estimate: not declared". Approve is not offered while either
  is missing; the API decides anyway.

**Open questions for the owner:**
1. Should form-intake payees also need verification before approval (option 3), after
   the presentation?
2. Is a declared estimate enough to propose a payout, or must the reserve be computed
   (an itemised estimate on file)? Recommended: the declared estimate is enough to
   propose; the reserve and the ADR-063 excess rule apply once computed.
3. Does a claim with "policy not matched" (ADR-131 question 2) also refuse proposals?
   Recommended: yes, with `policy_not_matched`.

## Consequences

- Payouts on first-notice claims fail closed, with reasons a person can act on.
- Today's form-intake claims behave exactly as now.
- Weakness: W184 (today an approval with no payee is a bare 404, and a payout can be
  proposed on a claim with no reserve).
