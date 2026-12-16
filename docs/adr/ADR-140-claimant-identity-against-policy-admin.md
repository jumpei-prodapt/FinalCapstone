---
id: ADR-140
title: The claimant is checked against the policyholder's registered contact read from the insurer's policy admin system (policy + registration + OTP at first notice, a mismatch holds payment for manual review), and the out-of-band payee check calls that contact; a gate before the pilot
importance: high
criteria: [red_line_control, external_commitment, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the claimant-identity session on 2026-12-16 ("推奨どおり承認 (Recommended)": A1, B1, C1, D1 as recommended). Part 3, the prototype build with ADR-141, was declined ("やらない (Recommended)"), so nothing is built before the freeze'
date: 2026-12-16
sources:
  - "app/models.py PolicySchedule (policy number token, product, wording version, period, add-ons, IDV, first registration; no holder name or contact)"
  - "app/claims.py submit (claimant name, phone, email stored per claim as filed; payee version 1 written from_intake, in force without a check)"
  - "app/intake/linking.py match_claim (links later documents to an existing claim by policy, registration and incident date; no identity check)"
  - "app/payees.py verify (contact_token is the claim's claimant_phone: the phone given at intake)"
  - docs/adr/ADR-070-payee-change-workflow.md
  - docs/adr/ADR-131-first-notice-before-estimate-and-payee.md (on main since PR #64; proposed; open questions 2 and 4)
  - docs/adr/ADR-132-payment-progression-without-estimate-or-payee.md (on main since PR #64; proposed; option 3 and open question 3)
  - docs/roadmap.md section 2.2 (row "Claimant identity")
  - docs/weaknesses.md W211; docs/threat-model.md INT-10
  - "https://www.businesstoday.in/personal-finance/insurance/story/insurance-watchdog-irdai-makes-kyc-details-mandatory-while-purchasing-insurance-from-jan-1-358349-2022-12-30 (checked 2026-12-16; secondary source: KYC mandatory for new non-life policies from 2023-01-01; the IRDAI circular itself was not read)"
  - "https://www.tataaig.com/knowledge-center/car-insurance/irdai-regulations-for-kyc-in-car-insurance (checked 2026-12-16; insurer page, secondary)"
revisit_when: An insurer names its policy admin system and its API, or says how it holds registered contacts and KYC; or ADR-131 and ADR-132 are decided
---

## Context

Nothing checks that the person who files a claim is the policyholder (W211). There is no
customer or policyholder record: the policy schedule holds no holder name or contact, the
claimant's phone and bank account are taken as filed, and payee version 1 is in force
without any check. The out-of-band check of ADR-070 runs only on a payee **change** and
calls the phone given at intake, so it protects a genuine claim against a later redirect,
but an impostor who files first, with their own phone and account, is stopped only by the
adjuster, the approver and an investigation if someone opens one (threat INT-10).

In India the policyholder's identity and contact already exist outside this system: the
insurer's policy admin system issued the policy, and KYC has been required for new
non-life policies since 2023-01-01 (secondary sources above; the circular was not read).
The question is where this copilot reads identity from, what it checks at first notice,
whom the out-of-band call goes to, and when this must be true.

Red line 2 stands: a failed check never rejects a claim. It holds money, not handling.
A first notice from someone other than the holder (the driver, a family member, a garage
for a cashless claim) is normal, so a mismatch is a reason for a person to look, not a
finding of fraud.

## Options

**A. Where the policyholder's identity and contact come from**

1. **The insurer's policy admin system, read through an integration API (recommended).**
   At intake the copilot asks the policy admin system for the policy by number and
   receives the registered vehicle registration and the registered mobile and e-mail. It
   tokenises them at once (ADR-002) and keeps only the tokens and the time they were read
   on the claim, as evidence of what was checked. No route here edits a contact: a holder
   who changed their number changes it with the insurer, under its KYC. In the prototype
   the policy schedule (already a stand-in for the policy admin system, `PUT
   /policy-schedules`) carries the registration and contact tokens. Buys: one source of
   truth, contacts as current as the insurer's KYC, no copy of every policyholder here
   (DPDP minimum necessary). Costs: an integration per insurer; a dependency on its uptime
   (fail closed: hold, below).
2. **Our own customer master**, synced nightly from the insurer. Buys: works when the
   policy admin system is down. Costs: a second source of truth that goes stale (a
   changed number keeps calling the old one for a day); a copy of all policyholders, not
   only claimants, under DPDP; sync and reconciliation to build and run.
3. **No record; identity documents (PAN, Aadhaar, driving licence) uploaded with the
   claim and checked by staff.** Buys: no integration. Costs: more sensitive data
   collected and stored; a forged or borrowed document passes; manual on every claim.

**B. What is checked at first notice, and what a mismatch does**

1. **Policy + registration + an OTP to the registered contact; a mismatch holds payment
   for manual review (recommended).** The policy number and the registration must match
   the policy admin record (compared as tokens). An OTP goes to the registered mobile (or
   e-mail when no mobile is registered) and the reporter confirms it. Outcomes are
   recorded on the claim as `identity: verified | unverified | review`, with a reason
   code (`policy_not_found`, `registration_mismatch`, `otp_not_confirmed`,
   `no_registered_contact`, `policy_admin_unavailable`). Anything but `verified` opens
   the claim as today (never rejects) and holds every payment step (propose, approve,
   execute: 409 `identity_unverified`, audited with the reason code) until a senior
   adjuster or claims manager records a review outcome (for example, the holder confirmed
   on the registered number, or visited a branch with KYC documents). Survey, extraction,
   coverage and the recommendation run as usual; the recommendation cannot be fast-track
   while unverified.
2. **Policy + registration only, no OTP.** Cheaper and frictionless. Does not stop the
   impostor of W211, who has a policy copy and can read a plate.
3. **No check at first notice; an OTP to the registered contact only before the first
   payout.** Buys: no friction at first notice, and the holder confirms exactly the
   account being paid. Costs: an impostor's claim takes survey and adjuster time before it
   is caught; the claim header shows no identity state until payment. A fair alternative,
   and the payment-time OTP can be added to B1 later.

**C. Whom the out-of-band payee check calls**

1. **The policy's registered contact from the policy admin system (recommended)**, for
   every payee change and for a first payee added after a first notice (ADR-132 option
   1). The verification response's `contact_token` becomes that contact's token. With no
   registered contact the verification is refused (409 `no_registered_contact`) and the
   change stays open, so nothing pays (ADR-070 B1).
2. **The phone given at intake (today).** Reaches whoever filed the claim, so on an
   impostor's claim it calls the impostor.

**D. When it must be true**

1. **A gate before the pilot (recommended)**, with this exit test: in an integration test
   against the insurer's policy admin sandbox (or test tenant), a first claim whose
   phone and account are not on the policy, without a confirmed OTP, is held and pays
   nothing (no ledger row, an `identity_unverified` denial in the audit), the matching
   holder passes, and the out-of-band check's `contact_token` is the registered
   contact's, never the intake phone's. The pilot then reports how many real first
   notices end `unverified` and why (the friction), before any live payout. Honest
   trade-off: the pilot is shadow mode and pays nothing (roadmap §3), so in the pilot no
   money is at risk; the gate is there because the integration with the insurer's IT is
   the longest lead item, and because hold and fast-track rates measured without the
   check would change once it is added.
2. **Before production only (phase 3).** Cheaper start, and safe in a shadow pilot. Costs:
   the pilot's numbers exclude the identity hold, and the integration starts late.
3. **In the prototype now (ADR-141, reserved, not written; only if the owner approves before the freeze).** A
   contact token on the policy schedule, seeded for the demo policies; the out-of-band
   check calls it; the payee step holds when it is missing or mismatched. Shows the
   control works; does not replace D1, because the source is still our own table.

## Decision

A1, B1, C1, D1 (owner, 2026-12-16). Not built: the owner declined the prototype
build (D3; ADR-141 stays reserved, not written) before the freeze. The one reason: identity already lives with the insurer under KYC, so
reading it from there closes W211 without creating a second record to keep right; a
mismatch holds money and never the claim, so red line 2 is untouched.

How it fits the other open decisions:

- **[ADR-131](ADR-131-first-notice-before-estimate-and-payee.md)** (first notice without estimate or payee): its open question 2 ("person or
  policy not known": hold when no schedule matches) becomes reason code
  `policy_not_found`; its question 4 (name or phone is never identity) holds here too: the
  check uses the policy admin record and the OTP, never a name or phone typed in.
- **[ADR-132](ADR-132-payment-progression-without-estimate-or-payee.md)** (payment progression): option 3 (verify form-intake payees too) follows from
  C1 for every claim, not only first-notice claims; its question 3 (`policy_not_matched`
  refuses proposals) is covered by the `identity_unverified` hold.
- **[ADR-070](ADR-070-payee-change-workflow.md)** (accepted) is not changed by this record. C1 changes whom its check
  calls, so building it needs a successor or addendum (ADR-141, reserved, not written),
  approved by the owner.
- **Roadmap:** the row "Claimant identity (W211)" in [roadmap.md §2.2](../roadmap.md) is this gate.

Acceptance criteria (requirement ids to add when built; protected paths need a
`Spec-Change:` line):

| Id | What it proves |
|---|---|
| `IDENTITY-IMPOSTOR-FIRST-CLAIM-HELD` | A first claim with a phone and account not on the policy and no confirmed OTP: proposal, approval and execution are refused 409 `identity_unverified`, each refusal audited with its reason code, no ledger row |
| `IDENTITY-HOLDER-PASSES` | The same claim with the registered contact and a confirmed OTP pays through the usual approval |
| `IDENTITY-NEVER-REJECTS` | Every identity outcome leaves the claim open; no rejection status or wording (red line 2) |
| `IDENTITY-POLICY-ADMIN-DOWN-HOLDS` | The policy admin system unreachable: the claim opens, payment holds `policy_admin_unavailable` (fail closed) |
| `PAYEE-OOB-CALLS-REGISTERED-CONTACT` | The out-of-band check's `contact_token` is the policy's registered contact, never the intake phone; none registered refuses the verification |
| `IDENTITY-NO-CLEAR-CONTACT` | The registered contact and the OTP appear in no prompt, log, trace, audit detail or response (red line 1) |

## Consequences

- W211 closes when this is built and the exit test passes against a real sandbox; until
  then the docs say plainly that an impostor's first claim is stopped only by people.
- A dependency on each insurer's policy admin API, and an OTP sender (the insurer's SMS
  gateway is assumed, not chosen: an external commitment for the owner).
- Friction: some genuine first notices (driver, family, garage) end `unverified` and wait
  for a person; the pilot measures how many.
- The OTP flow is a reporter-facing step this prototype has no channel for (no claimant
  portal); the prototype can only stub it.
- Left open: the OTP channel when the holder has no mobile; how long a verification stays
  valid if the registered contact changes mid-claim (recommended: re-read before every
  payout, as execution re-reads state); whether a cashless claim paid to a network garage
  needs the holder's OTP (recommended: yes, the holder consents to the payee).
