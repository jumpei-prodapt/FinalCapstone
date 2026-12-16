---
id: ADR-049
title: Fraud checks give candidates with reasons, never verdicts; an investigator opens the case that holds payment
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-image-fraud session (S4) on 2026-12-13 ("Investigator opens it (Recommended)", with the five requirement ids in the functional gate and the API as stated in the question)
date: 2026-12-13
sources:
  - "PLAN.md 2.2 and 2.3 (LLM-free checks run first, photo duplicates, shared accounts, phones and garages; fraud to settlement is the hold checked right before execution), section 3 fraud row (perceptual hash, entity graph, rules; no trained model), section 4 P0 (three scenarios and normal cases), 7.1 (do not call a claim fraud for a flood or the same garage alone)"
  - docs/adr/ADR-008-no-claim-rejection.md, ADR-009-approval-binding.md, ADR-024-ground-truth-in-separate-metadata.md, ADR-027-intake-formats-and-linking.md (photo_reused warning), ADR-035-photo-reuse-threshold.md
  - tests/fixtures/synthetic/claims (CL-30502 reuses a CL-30418 photo; CL-30611 to 30613 at GAR-007 total 2.0 to 2.1 times the market rates; normal estimates 0.92 to 1.04; CL-30877 payee change an hour before settlement; CL-30704 flood at GAR-002; every claim shares the canary account and phone)
  - tests/acceptance/test_fraud_signals.py
  - "command: grep -h '\"total\"\\|garage_id' tests/fixtures/synthetic/claims/*/estimate.json (estimate totals and garages; compare with the sum of tests/fixtures/synthetic/reference/market_rates.json, 180000)"
revisit_when: Recall must cover edited photos or other scenarios (flood clusters, staged accidents), a signal should hold payment on its own, or the recommendation stage starts reading signals
---

## Context

PLAN.md P0 needs three fraud scenarios and normal cases with tests, and the fraud to
settlement link (T03). Red line 2 forbids rejecting a claim, so a signal cannot be a
verdict. The tests are written first, so the API, the signal shape, who acts on a signal,
the requirement ids and their gate are fixed here.

## Options

Who opens the investigation that holds payment (the main choice):

1. **An investigator, citing the signal (recommended).** A signal stays a candidate. The
   existing `POST /claims/{id}/investigations` takes an optional `signal_id`; T03 then
   holds payment. CL-30877 is safe without it: a payee change already voids the approval
   (T06) and needs re-approval.
2. The system opens a case for every signal. Faster protection, but a system-opened case
   on a false positive acts as a verdict and stops honest payouts.

Gate for the new ids: **functional (recommended)**, with precision and recall measured
later by the evaluation, or ai.

## Decision

Option 1 and the functional gate (owner, 2026-12-13). The contract:

- **Inputs.** Photos by intake (ADR-027). Estimates: `POST /claims/{claim_id}/estimates`
  (intake roles, `Idempotency-Key`) with `{garage_id, garage_name, currency: "INR",
  items: [{item, amount}], total}`, amounts as decimal strings; 201 (200 on replay).
  Market rates: `PUT /reference/repair-rates` (claims manager) with `{version, rates:
  {item: amount}}`; 200 or 201.
- **Check.** `POST /claims/{claim_id}/fraud-check` (adjuster, senior adjuster, claims
  manager, investigator) runs the checks on the claim as it is now and returns 200
  `{claim_id, signals: [{signal_id, code, linked_claims}]}`; the latest result is kept.
  No LLM, no ground truth (ADR-024): the tests plant inverted labels and expect the same
  answers.
- **Codes and rules** (the codes are `InvestigationReason` values; the last is new):
  - `photo_reuse`: a photo of this claim is the same picture (ADR-035) as a photo on
    another claim that had it first. `linked_claims`: those claims. The earlier claim gets
    no signal. A resubmitted form lands on the same claim (ADR-027), so it is no reuse.
  - `inflated_estimate`: the claim's estimate total is at least 1.5 times the sum of the
    market rates of its items, and every item has a rate (an unpriced item means no
    judgement). `linked_claims`: other claims whose estimate from the same `garage_id` is
    also inflated. The same garage alone is never a signal.
    Narrowed by ADR-050 (owner, 2026-12-13): only collision claims are judged, because
    the market rates are collision repair rates.
  - `payee_change_before_settlement`: the payee was changed while a payment of the claim
    stood approved and not yet executed. `linked_claims`: none. A change before any
    approval is not a signal.
  - No other code is raised by these checks; shared account, phone or garage alone, and
    the incident type (flood), raise nothing.
    Narrowed by ADR-145 (owner, 2026-12-16): an account shared with one other person's
    claim raises `shared_bank_account`, and a claimant phone given by two other people
    raises `shared_phone` (a person is a policy or a licence); sharing within one holder's
    claims, and a shared garage alone, still raise nothing.
- **Not a verdict.** The check changes no claim status, opens no case, and gives no score
  or fraud finding; the response has only the fields above.
- **To the hold.** `POST /claims/{id}/investigations` accepts an optional `signal_id`
  (a signal of the same claim, else 404 `signal_not_found`) and returns it. Only the
  investigator may open a case (as today). The open case holds payment at execution (T03).
- **Requirement ids (functional gate):** `FRAUD-PHOTO-REUSE`, `FRAUD-INFLATED-ESTIMATE`,
  `FRAUD-PAYEE-CHANGE-BEFORE-SETTLEMENT`, `FRAUD-NORMAL-NOT-FLAGGED`,
  `FRAUD-SIGNAL-TO-HOLD`.

## Consequences

- The rules are explainable and run while the LLM is down; their precision and recall on
  the fixtures are exact by construction, so the evaluation needs cases the rules were not
  written from (PLAN.md 7.2).
- A signal does not hold payment until a person acts; a busy investigation unit delays
  protection. The recommendation stage (later) should not fast-track a claim with an open
  signal.
- Edited or cropped photos, and inflation spread over many small claims, are not caught.
- The 1.5 ratio is our choice, not an industry figure; on the fixtures there is a wide gap
  (normal at most 1.04, inflated at least 2.0).
