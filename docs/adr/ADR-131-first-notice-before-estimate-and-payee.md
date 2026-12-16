---
id: ADR-131
title: A first notice of loss opens a claim without an estimate or payee through its own intake route; estimate and payee are added later to the same claim id, never filled with zero or a dummy account (designed only, not built before the presentation)
importance: high
criteria: [spec_change, hard_to_reverse, presented_claim]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - "app/schemas.py ClaimForm (estimate_amount Money > 0, payee, claimant, vin, claim_id required at POST /claims)"
  - "app/claims.py submit (claims.estimate_paise and the claimant columns not nullable; payee version 1 written FROM_INTAKE in the same transaction)"
  - "app/models.py Claim (uq_claim_incident on policy_number, vehicle_reg, incident_date); app/main.py create_all (no migrations)"
  - "app/intake/forms.py (idempotent replay, claim_exists, content duplicate) and app/intake/linking.py match_claim (policy and plate tokens plus incident date; exactly one match attaches)"
  - "app/reserve.py MISSING_ESTIMATE and app/recommendation.py _reserve_reasons (no itemised estimate: reserve not computed, standard_review)"
  - docs/adr/ADR-027-intake-formats-and-linking.md
  - docs/adr/ADR-036-intake-storage-details.md
  - docs/adr/ADR-017-untrusted-identifiers.md
  - docs/adr/ADR-002-deterministic-tokens.md
  - "Owner's UX handoff and business-workflow notes (outside the repository, 2026-12-15), section 1 and section 5.1"
revisit_when: The owner answers the open questions below, or the work is scheduled after the presentation
---

## Context

In motor claims the first call usually comes before a garage estimate and before anyone
asks for bank details. Today `POST /claims` refuses that call: it requires a positive
`estimate_amount`, a `payee` (holder, account, IFSC), the claimant's name, phone, email,
address and licence, the VIN and a caller-chosen `claim_id`. An intake agent with only a
first notice must either wait or type a zero amount and a made-up account, which would
put false data on the claim and reach the payee and payment checks. The owner's handoff
asks for a first notice that gets a claim id at once, with estimate and payee added later
to the same claim. This is design only: nothing here is built before the presentation.

What already holds and must keep holding: values are tokenised at intake and clear values
live only in the vault (ADR-002); a resend with the same idempotency key creates nothing
new; a document never opens a claim and links only on a unique match (ADR-027); with no
itemised estimate the reserve is not computed and the recommendation is standard review
(`reserve_not_computed`), so fast-track is already impossible.

## Options

1. **A separate first-notice route; the full form stays (recommended).**
   `POST /claims/first-notice` with its own schema; `POST /claims` unchanged. Estimate and
   payee arrive later on their own routes. Buys: the accepted contract and its tests stay
   as they are; each route has one meaning; the payee added later can go through the
   checked payee workflow (ADR-132). Costs: two intake routes to document; the claims
   table needs nullable columns.
2. **Make estimate and payee optional on `POST /claims`.** Buys: one route. Costs:
   changes an accepted contract and its acceptance tests (protected paths); "missing" and
   "sent empty" blur in one schema; the idempotency fingerprint of a partial form is then
   ambiguous with a later complete one.
3. **A draft record outside `claims`, promoted to a claim when complete.** Buys: the
   claims table and every check downstream stay untouched. Costs: no claim id until the
   estimate and payee exist, which is the opposite of what the handoff asks; documents
   arriving in between have nothing to link to.
4. **Fill required fields with zero and a placeholder account.** Rejected outright: false
   data on the claim, and a placeholder account reachable by the payment checks.

## Decision (proposed)

Option 1. The design the implementation would follow:

**API.**
- `POST /claims/first-notice` (intake roles, `Idempotency-Key` required): channel,
  incident date, reported date (the day the notice actually arrived), incident type,
  location, description, policy number and registration as declared, and the reporter's
  contact. Estimate, payee, VIN, licence and address are not asked. Response 201
  `{claim_id, status, missing: ["estimate", "payee", ...]}`; a replay returns the same
  claim (200).
- `POST /claims/{claim_id}/estimate-amount` (intake and adjuster roles): the declared
  estimate in INR, greater than zero. The itemised estimate stays a document uploaded to
  `POST /intake/documents` with this `claim_id`; the reserve reads that, as today.
- The first payee is added with the payee workflow, not written in force (ADR-132).
- `GET /claims/{claim_id}` adds `missing` (what the claim still needs) and `next_owner`
  (the role whose turn it is), computed by the API, so the claim header of ADR-130 has
  one source.

**Storage.**
- `claims.estimate_paise` becomes nullable: NULL means "not declared yet", never zero.
  The VIN and the claimant's licence and address become nullable. No new claim status:
  a first notice is `received`, then `pending_docs` while something is missing. There is
  still no rejection status (red line 2).
- Every value is tokenised as today; the clear values go to the vault, not the table.
- No migrations exist (`create_all`), so the change needs a database rebuild and a reseed.

**Intake linking.**
- Unchanged rules (ADR-027): a document names a `claim_id` or links on exactly one claim
  whose policy and registration tokens and incident date appear in it; otherwise it
  stays `needs_review`, linked to nothing. A document never opens a claim.
- The content duplicate rule (same policy, registration and incident date) also answers a
  first notice sent twice by two people: the second gets the first claim (created false).
- OCR status is set by the system, never chosen by the intake agent.

**Downstream.**
- Reserve and recommendation: no itemised estimate means no reserve and no fast-track
  (already true). The declared amount alone never computes a reserve.
- Copilot and screens: a missing estimate shows as "not declared", never as ₹0.
- Payee and payment: see ADR-132.

**Open questions for the owner** (each changes the design above):
1. *Minimum fields.* Recommended: incident date, reported date, incident type, channel,
   description, policy number and registration (needed by the duplicate rule and content
   linking), and one way to reach the reporter. Is anything else required at first notice?
2. *Person or policy not known.* There is no customer master; the policy check reads only
   the loaded schedule. Recommended: allow the notice with the declared policy number and
   registration, mark the claim "policy not matched" when no schedule row matches, and
   block reserve and payment until it is matched by a person. Should a notice without any
   policy number be allowed at all?
3. *Who assigns claim ids.* Today the caller sends `CL-nnnnn` (ADR-017 checks the
   format). Recommended: the server assigns ids for first notices, so two intake agents
   cannot collide and ids are not guessable; the idempotency key returns the same id on a
   retry. The full form keeps caller ids for now.
4. *Identity.* A match on name or phone alone is never identity. Recommended: matching
   uses policy and registration tokens plus the incident date (as linking does); name or
   phone may be shown to a person as a hint, never used to link or to fill a field.

## Consequences

- Red line 3 is not weakened: no field is filled to pass a check, and ADR-132 makes a
  missing or unverified payee stop approval and execution.
- Work when scheduled: schema and route (about a day, estimate), tests for each
  acceptance criterion in docs/scope-matrix.md, then the UI header. Not before the
  presentation.
- Left open: the four questions above; whether the full form should also move to
  server-assigned ids.
- Weakness: W183 (first notice cannot be registered today).
