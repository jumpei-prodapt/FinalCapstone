---
id: ADR-050
title: The inflated-estimate rule judges collision claims only, because the market rates are collision repair rates
importance: high
criteria: [red_line_control, spec_change, narrows_high_decision]
decided_by: human
status: accepted
approved_in: Owner in chat in the fraud-signals session (I6) on 2026-12-13 ("Collision claims only (Recommended)")
date: 2026-12-13
sources:
  - docs/adr/ADR-049-fraud-signals.md (the rule this refines; the 1.5 ratio is unchanged)
  - tests/acceptance/test_fraud_signals.py (test_the_fixture_set_matches_the_ground_truth_without_reading_it fails under ADR-049's rule as written)
  - "command: python3 -c \"import json,glob; r=json.load(open('tests/fixtures/synthetic/reference/market_rates.json')); [print(e['claim_id'], json.load(open(f.replace('estimate','form')))['incident_type'], round(e['total']/sum(r[i['item']] for i in e['items']),2)) for f in sorted(glob.glob('tests/fixtures/synthetic/claims/*/estimate.json')) for e in [json.load(open(f))]]\" (collision estimates 0.95 to 1.04 normal, 2.00 to 2.11 inflated; the flood estimate CL-30704 is 4.58 on its one item)"
  - PLAN.md 7.1 (a flood alone must not make a claim look like fraud)
revisit_when: Rates for other incident types are loaded, or an inflated non-collision estimate is found in the evaluation set
---

## Context

ADR-049 says an estimate is inflated when its total is at least 1.5 times the sum of the
market rates of its items, with every item priced. The flood claim CL-30704 (normal in the
ground truth) has one item, "labour and consumables", at Rs 1,65,000 against a market rate
of Rs 36,000: 4.6 times. The rule as written flags it and FRAUD-NORMAL-NOT-FLAGGED fails.
The market rate table is a collision body-repair table: flood labour (drying, engine and
interior work) is not priced like collision labour.

## Options

1. **Judge collision claims only (recommended).** Other incident types get no judgement
   until they have rates of their own. Gap: an inflated flood, fire, theft or vandalism
   estimate is never caught.
2. Judge only estimates with at least two priced items. Gap: a one-line inflated estimate
   is never caught; the number 2 has no basis.
3. Compare parts only, leaving labour out. The labour item would be named in code, since the
   rate table cannot mark it.

## Decision

Option 1 (owner, 2026-12-13): `app/fraud/rules.py` `JUDGED_INCIDENT_TYPES = {"collision"}`.
Both the claim's own estimate and the same-garage estimates it links to are judged only
when their claim is a collision. The 1.5 ratio and the rest of ADR-049 stay.

## Consequences

- The rule now says what the rate table can support; the flood claim raises nothing.
- Inflation on other incident types is not detected (docs/weaknesses.md W50).
- Adding a rate table per incident type (or a field on the rate set naming the types it
  prices) reopens this decision.
