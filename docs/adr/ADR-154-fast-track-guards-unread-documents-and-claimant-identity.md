---
id: ADR-154
title: Fast-track also needs every attached document read and the claimant's intake phone and account to match the policyholder's on the schedule (otherwise standard_review with a reason, never a rejection); approval and execution with no payee in force are refused 409 payee_not_in_force
importance: high
criteria: [red_line_control, spec_change, presented_claim, narrows_high_decision]
decided_by: human
status: proposed
date: 2026-12-16
sources:
  - "app/recommendation.py evaluate (ADR-060's rule: stage states, coverage, pending facts, notice, reserve; no look at OCR status or who the claimant is)"
  - "app/models.py Document.ocr_status (not_required | pending | done | partial | failed), PolicySchedule (no holder contact), Claim.claimant_phone (a token), Payee version 1 from_intake"
  - "app/privacy/tokens.py (token = HMAC of data class + normalised value: the same phone or account gives the same token, so tokens compare without clear values)"
  - "app/payments.py _approve (payee_in_force raises 404 payee_not_found, not audited) and _execute (no payee in force falls to the void branch, refused as approval_required)"
  - "evidence/failure-sims.md section 2 (unread_scan_on_a_clear_claim: fast_track with a scan unread, W112)"
  - docs/adr/ADR-060-recommendation-rules.md
  - docs/adr/ADR-070-payee-change-workflow.md
  - docs/adr/ADR-132-payment-progression-without-estimate-or-payee.md (proposed; names the approval refusal 409 payee_missing)
  - docs/adr/ADR-140-claimant-identity-against-policy-admin.md (accepted; production design A1 B1 C1 D1; prototype build D3 declined on 2026-12-16)
  - "docs/weaknesses.md W112, W184, W211; docs/threat-model.md INT-10"
revisit_when: ADR-140 is built against a real policy admin system (then the schedule's holder tokens are replaced by its record and the OTP); or real first notices show how often a genuine reporter is not the holder
---

## Context

Two weaknesses on the panel's top list let a claim be fast-tracked when a person should
look. W112: a scan whose pages were never read (OCR `pending`, `failed` or `partial`) does
not stop a fast track, because the rule (ADR-060) reads stage outcomes and the stages run
over the pages that have text (measured, `evidence/failure-sims.md` §2). W211: nothing
compares the claimant with the policyholder, so someone with the policy number and the
registration can file with their own phone and bank account and be recommended for fast
track.

ADR-140 chose the production design for W211 (identity from the insurer's policy admin
system, OTP at first notice, payment held while unverified, a gate before the pilot) and
the owner declined building it in the prototype. The owner has now asked, on 2026-12-16,
for a smaller step before the freeze: the recommendation compares tokens it already has.
This record does not change ADR-140; it adds a guard on the recommendation only.

Separately, approval with no payee in force answers a bare 404 `payee_not_found` that is
not audited, and execution with none is refused as `approval_required` (W184).

Red line 2 stands throughout: every outcome below is `standard_review` (or, for option
2c, `refer_to_investigation`), never a rejection, and the claim's status does not move.

## Options

**1. An attached document that has not been read (W112)**

- **1a. The recommendation reads each attached document's OCR status (recommended).**
  `pending`, `failed` or `partial` gives `standard_review` with reason
  `document_unread` (stage `documents`), citing each such document
  `{type: document, id, ocr_status}`. `done` and `not_required` (digital text, photos)
  count as read. Buys: one place, deterministic, no stage changes; the adjuster sees
  which document. Costs: the stages still complete over the pages that have text (they
  do not name the skipped pages; that is the extraction owner's change, not here).
- **1b. Extraction holds while any page is unread.** The whole stage goes `held`, so a
  claim with one bad scan gets no facts at all; changes `app/extraction.py`, which
  another session owns.
- **1c. Leave it, document the gap.** W112 stays open.

**2. The claimant against the policyholder (W211)**

Where the policyholder's tokens come from: the policy schedule, already the stand-in for
the policy admin system (ADR-061, ADR-140 A1), gets two optional inputs,
`holder_phone` and `holder_account`. They are tokenised on load (`personal.phone`,
`financial.account`) and only the tokens are stored and compared; neither is returned.

What is compared: the values given at first notice on this claim, the claimant's phone
(`claims.claimant_phone`) and the account of payee version 1 (`from_intake`). A later
payee change keeps its own control (ADR-070: out-of-band check and two other people), so
it is not compared again here.

Outcomes, reason `claimant_identity_unverified` (stage `identity`), citing
`{type: identity_check, id: phone | account | schedule, result: mismatch | not_on_schedule | no_schedule}`:
a phone or account that differs from the schedule's; a schedule with no holder phone or
account; no schedule for the claim's policy.

- **2a. Any of these gives `standard_review` (recommended).** A reporter who is not the
  holder (the driver, a family member, a garage) is normal, so a mismatch asks a person
  to look and is not a fraud finding (ADR-140's reasoning). Referral stays with the
  fraud rules (`app/fraud/`), which another session owns; the recommendation does not
  invent a second route to investigation.
- **2b. A mismatched account refers to investigation, a mismatched phone alone is
  standard review.** Money going to an account not on the policy is the harm in W211.
  Costs: every genuine non-holder reporter who gives their own account is referred.
- **2c. Any mismatch refers to investigation.** Strongest signal to the panel, most
  friction, and it bypasses the fraud module's signals and cases.

Payment is not held by this record: proposal, approval and execution stay behind the
normal approval (authority, no self-approval, open-investigation hold). The approver sees
the reason in the recommendation. ADR-140 B1's 409 `identity_unverified` hold and C1's
call to the registered contact stay the production design, not built.

**3. Approval and execution with no payee in force**

- **3a. 409 `payee_not_in_force` on both, audited (recommended).** Approval refuses
  before it changes the payment and records the denial (`payment.approve`,
  `payee_not_in_force`); execution answers its usual 409 with reason
  `payee_not_in_force` and records it, as every refused execution is recorded today. The
  name says what is true also when payee rows exist but none is in force. Narrows
  ADR-132's proposed `payee_missing` for these two paths.
- **3b. 409 `payee_missing`, ADR-132's name.** Same behaviour; a less exact name when a
  row exists that no workflow step wrote.
- **3c. Keep the 404.** Fails closed, says nothing, and approval leaves no audit row.

## Decision

Recommended: 1a, 2a, 3a. Not yet approved by the owner.

The one reason: each closes a path to `fast_track` (or a silent refusal) with a reason a
person can act on, without rejecting a claim and without moving a payment control.

## Consequences

- Acceptance tests change (spec change, `Spec-Change:` in the commit): `tests/support/recommendation.py`
  learns the two reason codes and the two evidence types, and its default schedule gains
  the fixture claimant's phone and account as the holder's, so "every check clear" still
  means fast track. Without that, `RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR` and the tests that
  expect an exact reason set would fail for the new reason. Two requirement ids are added:
  `RECOMMEND-UNREAD-DOCUMENT-NOT-FAST-TRACK` and `RECOMMEND-IDENTITY-NOT-FAST-TRACK`; and
  `PAY-PAYEE-NOT-IN-FORCE-REASON` for 3a.
- The demo seed loads the holder's phone and account on the fixture policy, so the demo
  claims (all filed on that policy by its holder) keep their stories.
- W112 is fixed in the recommendation; extraction and coverage still do not name skipped
  pages. W211 is partly mitigated: an impostor's claim is no longer fast-tracked, but it
  is still payable after a normal approval; the schedule is our own table, not the
  insurer's record, and there is no OTP. ADR-140 stays the gate before the pilot.
- Left open: claims on a policy whose schedule has no holder contact (every v2 policy
  until it is loaded) are never fast-tracked; that is intended, fail closed.
