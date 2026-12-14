---
id: ADR-114
title: The reserve has a rule for nine of the ten wordings (two-wheeler deductible INR 500, no zero depreciation on PC-FT) and none for the total-loss-only PC-TL
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the policy-wordings session on 2026-12-14, choosing "3件とも承認 (Recommended)" for ADR-112, ADR-113 and ADR-114
date: 2026-12-14
sources:
  - docs/adr/ADR-061-reserve-formula.md (the reserve steps and the rule per wording version)
  - docs/adr/ADR-112-wording-text-and-sources.md (the deductibles in OD-4)
  - "command: uv run pytest tests/integration/test_wording_set.py (CL-30418's estimate: PC-SAOD with ZD-1 Rs 1,79,000; TW-PKG 2026.1 and 2026.2 Rs 1,79,500; PC-FT Rs 1,43,000; PC-TL no reserve, missing_input policy_wording)"
revisit_when: A total-loss reserve is built, or a deductible is verified against the tariff
reviewed: false
---

## Context

The reserve (ADR-061) is computed only for a (product, version) with a rule row, and a
payout above the reserve needs a reason (ADR-063, a payout control). ADR-104 adds nine
wordings. Every new wording uses the same clause codes, so the rules differ only in the
deductible and whether zero depreciation exists.

## Options

1. **A rule for each wording that pays repairs; none for PC-TL (recommended).** Deductible
   from OD-4 (Rs 1,000 car, Rs 500 two-wheeler); `zero_depreciation_clause` may be None,
   used by PC-FT, which offers no ZD-1. PC-TL pays only a total loss, which a repair-estimate
   reserve does not compute, so it has no rule: its claims get no reserve and the
   recommendation cites the missing `policy_wording` input, and any payout needs the
   excess reason. Buys: no reserve where the rule would be wrong.
2. **A PC-TL rule reusing the repair steps.** A number for every claim, but a wrong one: it
   would reserve repairs the cover does not pay.
3. **A total-loss reserve (IDV less deductible, less salvage).** Right for PC-TL, but needs a
   total-loss decision and salvage value that nothing records yet.

## Decision

Option 1 (approved by the owner on 2026-12-14).

## Consequences

A PC-TL claim always needs a person to set the amount (W119). Adding an eleventh wording
still needs its row (ADR-061).
