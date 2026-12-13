---
id: ADR-061
title: The reserve is computed from the estimate lines, OD-3 depreciation unless ZD-1 applies, the IDV cap and the OD-4 deductible, each step citing its clause
importance: high
criteria: [spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-recommendation-reserve session on 2026-12-13 ("推奨案のとおり" to the recommended option as stated in the question)
date: 2026-12-13
sources:
  - "tests/fixtures/synthetic/policy/motor_package_2026_1.json (DF-1 IDV, OD-1, OD-3 depreciation by material, OD-4 deductible INR 1,000, ZD-1 zero depreciation for at most two claims a period)"
  - "tests/fixtures/synthetic/contracts.json (the policy of every fixture claim: ZD-1, IDV Rs 6.5 lakh, period 2026-04-01 to 2027-03-31)"
  - "https://irdai.gov.in/documents/38105/48602/Depreciation+on+parts+for+Partial+Loss.pdf (checked 2026-12-13; metal parts by vehicle age, glass nil)"
  - "https://irdai.gov.in/documents/37343/993134/IRDAN103RP0007V01201819_GEN2732.pdf (checked 2026-12-13; a filed private car wording with the same schedule)"
  - "PLAN.md 2.5 (money is Decimal INR; estimate, reserve and payout are separate values), section 8 Q1 (paying the estimate as is is a failure)"
  - tests/acceptance/test_reserve.py
revisit_when: A real policy administration system supplies schedules, paint and consumables need their own treatment, or the wording changes version
---

## Context

Q1 must show how the reserve was set; using the estimate as is counts as a failure. The
wording names the steps (OD-1, OD-3, OD-4, DF-1, ZD-1) but the app has no policy schedule
(IDV, add-ons) and OD-3 gives no rate table for metal. The tests fix the formula, its
inputs and the shape of its basis.

## Options

Order of the steps:

1. **Lines, depreciation, IDV cap, then the deductible (recommended).** The insured bears
   the first Rs 1,000 of what we would pay, including a total loss capped at the IDV.
2. Deductible before the cap: a large loss then pays the full IDV, which DF-1 calls the
   most we pay.

Where the schedule comes from:

1. **`PUT /policy-schedules` by the claims manager (recommended).** One schedule per policy
   number (tokenised on the way in, matched with the claim's policy token), like loading a
   wording. Stands in for the policy administration system.
2. Fields on the claim form: the claimant would state their own IDV and add-ons.

Zero depreciation's two-claim limit:

1. **Apply it (recommended):** ZD-1 applies to the first two claims recorded on the policy
   within the schedule's period, in the order the system recorded them.
2. Ignore it: simpler, but over-reserves a third claim against the wording.

## Decision

Option 1 in each case (owner, 2026-12-13).

**Inputs.** The claim's latest estimate (ADR-049), the policy schedule for the claim's
policy whose period holds the incident date, the wording version it names (loaded), and,
for materials, ADR-062. Schedule body: `{policy_number, product_code, wording_version,
period_from, period_to, add_ons: [clause codes], idv, vehicle_first_registered (date or
null)}`; 201 when new, 200 when it replaces the policy's schedule; the response never
returns the policy number.

**Steps** (all in integer paise; amounts leave as decimal strings with two places):

1. `estimate_total` (OD-1): the sum of the estimate lines.
2. `depreciation` (OD-3, or ZD-1 when zero depreciation applies): per line, the rate of its
   material times its amount, rounded half up to the paisa. Rates: labour 0, rubber,
   plastic and nylon 50%, fibre 30%, glass 0, metal by vehicle age at the incident date
   (first registration to incident: not over 6 months 0, to 1 year 5%, 2 years 10%,
   3 years 15%, 4 years 25%, 5 years 35%, 10 years 40%, over 10 years 50%, the IRDAI
   schedule). With ZD-1 every line's depreciation is 0 and cites ZD-1.
3. `idv_cap` (DF-1): what exceeds the IDV.
4. `deductible` (OD-4): Rs 1,000, never below zero.

The reserve is the last subtotal. Each step gives `{step, clause_code, amount, subtotal}`;
each line gives `{line_no, amount, material, depreciation_rate, depreciation, clause_code}`
(no item names: they are the garage's text). The basis also names the estimate, its total,
the wording version and whether zero depreciation applied. The claim's `reserve` is set to
the amount. Without an estimate, a schedule or its wording the reserve is not computed
(`null`) and the recommendation says which input is missing (ADR-060).

**Q1 (CL-30418, ZD-1, IDV Rs 6.5 lakh):** 1,80,000 - 0 - 0 - 1,000 = **Rs 1,79,000**.

Requirement id (functional): `RESERVE-BASIS-WITH-CLAUSES`.

## Consequences

- Paint and consumables are treated as labour (no depreciation); the IRDAI schedule
  depreciates paint material, so a painted line is over-reserved slightly (W61).
- The two-claim limit counts claims recorded, so a claim filed and then withdrawn still
  uses a ZD slot (W61).
- One deductible figure per wording version lives in code with its clause; a new wording
  version needs its rule row.
