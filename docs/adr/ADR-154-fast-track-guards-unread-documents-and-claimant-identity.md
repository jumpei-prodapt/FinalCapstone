---
id: ADR-154
title: Fast-track also needs every attached document read (W112) and, in a separate pull request, the claimant's intake phone and account equal to the policyholder's on the schedule (W211); otherwise standard_review with a reason, never a rejection; the payee_not_in_force reason is deferred
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the fast-track-guards session on 2026-12-16 ("Fableの案どおり"): 1a first, 2a in its own pull request, 3a deferred, with the conditions of the independent Fable review relayed by the PM (protected-path changes only strengthen; leak, seed and one-break tests; honest documents; a rules version per rule change)'
date: 2026-12-16
sources:
  - "app/recommendation.py evaluate (ADR-060's rule: stage states, coverage, pending facts, notice, reserve; before this record no look at OCR status or at who the claimant is)"
  - "app/models.py Document.ocr_status (not_required | pending | done | partial | failed), PolicySchedule (no holder contact before this record), Claim.claimant_phone (a token), Payee version 1 from_intake"
  - "app/privacy/tokens.py (token = HMAC of data class + normalised value: the same phone or account gives the same token, so tokens compare without clear values)"
  - "app/claims.py submit (payee version 1 is always written at intake) and payee_in_force (also used by the claim view)"
  - "evidence/failure-sims.md section 2 (unread_scan_on_a_clear_claim: fast_track with a scan unread, W112)"
  - docs/adr/ADR-060-recommendation-rules.md
  - docs/adr/ADR-070-payee-change-workflow.md
  - docs/adr/ADR-132-payment-progression-without-estimate-or-payee.md (proposed; names the approval refusal 409 payee_missing)
  - docs/adr/ADR-140-claimant-identity-against-policy-admin.md (accepted; production design A1 B1 C1 D1; prototype build D3 declined on 2026-12-16)
  - "docs/weaknesses.md W112, W184, W211; docs/threat-model.md INT-10"
  - "Independent review of this record by a Fable subagent for the owner (relayed by the PM on 2026-12-16; advice, not approval)"
revisit_when: ADR-140 is built against a real policy admin system (then the schedule's holder tokens are replaced by its record and the OTP); or real first notices show how often a genuine reporter is not the holder; or a first-notice flow (ADR-131) creates claims without a payee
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
the owner declined building it in the prototype. On 2026-12-16 the owner asked for a
smaller step before the freeze: the recommendation compares tokens it already has. This
record does not change ADR-140; it adds a guard on the recommendation only.

Separately, approval with no payee in force answers a bare 404 `payee_not_found` (W184).

Red line 2 stands throughout: every outcome below is `standard_review`, never a
rejection, and the claim's status does not move.

## Options

**1. An attached document that has not been read (W112)**

- **1a. The recommendation reads each attached document's OCR status.** `pending`,
  `failed` or `partial` gives `standard_review` with reason `document_unread` (stage
  `documents`), citing each such document `{type: document, id, ocr_status}`. `done` and
  `not_required` (digital text, photos) count as read. One place, deterministic, no
  stage changes; the adjuster sees which document. The stages still complete over the
  pages that have text and do not name the skipped pages (the extraction owner's change).
- **1b. Extraction holds while any page is unread.** The whole stage goes `held`, so a
  claim with one bad scan gets no facts at all; changes `app/extraction.py`, which
  another session owns.
- **1c. Leave it, document the gap.**

**2. The claimant against the policyholder (W211)**

Where the policyholder's tokens come from: the policy schedule, already the stand-in for
the policy admin system (ADR-061, ADR-140 A1), gets two optional inputs, `holder_phone`
and `holder_account`. They are tokenised on load (`personal.phone`, `financial.account`);
only the tokens are stored and compared, and neither is returned.

What is compared: the values given at first notice on this claim, the claimant's phone
(`claims.claimant_phone`) and the account of payee version 1 (`from_intake`). A later
payee change keeps its own control (ADR-070), so it is not compared again here.

Outcomes, reason `claimant_identity_unverified` (stage `identity`), citing
`{type: identity_check, id: phone | account | schedule, result: mismatch | not_on_schedule | not_given | no_schedule}`.

- **2a. Any difference, nothing to compare with, or no schedule gives
  `standard_review`.** A reporter who is not the holder (the driver, a family member, a
  garage) is normal, so a mismatch asks a person to look and is not a fraud finding
  (ADR-140's reasoning). Referral stays with the fraud rules (`app/fraud/`).
- **2b. A mismatched account refers to investigation, a mismatched phone alone is
  standard review.** Every genuine non-holder reporter who gives their own account is
  referred.
- **2c. Any mismatch refers to investigation.** Most friction, and it bypasses the fraud
  module's signals and cases.

**3. Approval and execution with no payee in force**

- **3a. 409 `payee_not_in_force` on both, audited.**
- **3b. 409 `payee_missing`, ADR-132's name.**
- **3c. Keep the 404 for now.** Payee version 1 is always written by `claims.submit`, so
  no API path reaches approval without one; no test or client relies on the 404; and
  `payee_in_force` is also used by the claim view, so changing it moves more than the
  payment path. `app/payments.py` is also being changed by fraud-lifecycle.

## Decision

1a, 2a and 3c (owner, 2026-12-16, "as the Fable review proposed"). Two pull requests:
1a first; 2a in its own pull request, cut if it is not green by Thursday 2026-12-17
12:00 IST. 3a stays the intended fix for W184 with ADR-132, not now.

The one reason: each built part closes a path to `fast_track` with a reason a person can
act on, without rejecting a claim and without moving a payment control; 3a fixes a path
no client reaches today, so it is not worth a change to the payment code before the
freeze.

Rules version: `RULES_VERSION` goes to `recommendation-v2` with 1a and to
`recommendation-v3` with 2a. Stored results carry it (`recommendations.rules_version`,
shown on the claim screen), so a result made before a guard existed can be told from one
made after; if 2a is cut, v3 never exists.

## Consequences

- Protected-path changes only strengthen the specification (`Spec-Change:` in the
  commit): `tests/support/recommendation.py` gains the new reason codes and evidence
  types (added, none removed), its expected rules version moves with the rule, and with
  2a its default schedule gains CL-30418's claimant as the holder, so "every check clear"
  still means fast track. No existing assertion is loosened. New requirement ids
  `RECOMMEND-UNREAD-DOCUMENT-NOT-FAST-TRACK` (1a) and `RECOMMEND-IDENTITY-NOT-FAST-TRACK`
  (2a); `RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR` names the new conditions. A test breaks a
  clear claim one way at a time (OCR pending, partial, failed; phone mismatch, account
  mismatch, no holder, no schedule) and shows each alone keeps it off fast track.
- W112 is fixed on the recommendation's side; extraction and coverage still do not name
  skipped pages.
- W211 is only partly mitigated by 2a: the result is a label on the recommendation, and
  no payment is held (proposal, approval and execution follow the normal workflow); the
  holder's contact is our own table loaded by the claims manager, not the insurer's
  record; there is no OTP. ADR-140 stays the gate before the pilot.
- Production: an Indian motor policy schedule does not usually carry the holder's bank
  account, so in production the account comparison is replaced by a check of the account
  holder's name with the bank or by the holder's OTP consent to the payee (ADR-140 B1 and
  its open question on cashless claims). The phone comparison maps to the registered
  mobile from the policy admin system.
- `PUT /policy-schedules` replaces the whole schedule, so the claims manager can change
  the holder's phone and account; a reload that leaves them out clears them, and every
  claim on that policy then gets `claimant_identity_unverified` (`not_on_schedule`) on its
  next recommendation (fail closed). The load is audited (`policy_schedule.loaded`), but
  the audit does not say which field changed.
- The demo seed loads the holder's phone and account on the first fixture policy, which
  every v1 demo claim uses; a test checks that no seeded claim's recommendation carries
  `claimant_identity_unverified`. The v2 policies (2 to 13) carry no holder, so every
  claim on them is `standard_review`: their fast-track count is 0 by construction until a
  holder is loaded.
