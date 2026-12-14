---
id: ADR-113
title: Twelve new policies use policy.number canaries 2 to 13 as placeholders, and eighteen generator claims with labels live apart from the v1 set
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the policy-wordings session on 2026-12-14, choosing "3件とも承認 (Recommended)" for ADR-112, ADR-113 and ADR-114
date: 2026-12-14
sources:
  - docs/adr/ADR-104-wording-set-and-peril-catalogue.md (label policy, the claims each peril and product needs, new policy.number canaries approved by the owner 2026-12-14)
  - "command: grep -n 'gen.CLAIMS\\|GT_COVERAGE_FILE' harness/eval_cases.py (the eval cases are built from claims.CLAIMS and labels/gt_coverage.json, checked by eval_cases --check)"
  - "command: grep -n 'iterdir' tests/support/fraud.py tests/integration/*_measure.py (protected fraud tests and the recogniser and gateway measures walk every folder in claims/)"
  - "command: python3 -c \"import json,collections; print(collections.Counter(c['data_class'] for c in json.load(open('eval/canaries.json'))['canaries'])['policy.number'])\" (1 on 2026-12-14)"
revisit_when: The eval's Spec-Change adds the canaries and reads the new claims, or data generator v2 replaces the fixtures
reviewed: false
---

## Context

ADR-104 needs a policy on every wording, claims on the new perils and products, and the
wording of a claim taken from its policy's schedule record. Every v1 claim shares the one
`policy.number` canary, a schedule record is one per policy number, and the protected eval
builder and fraud tests read the v1 claims and labels as they are. The new canaries are
added by the eval's Spec-Change (I13), after this branch.

## Options

1. **Placeholders now, claims in their own folder (recommended).** contracts.json keeps its
   first entry byte for byte and adds twelve policies whose number is `{{policy.number#N}}`,
   N = 2 to 13; the new claims are in `wording_claims/<id>/` with
   `labels/gt_coverage_wordings.json`, and CL-30704 gains `claims/CL-30704/schedule.json`
   (ZD-1, no EP-1). The runner fills `#N` with the N-th canary; the demo seed loads a policy
   only once its canary exists (`scripts.datagen.common.fill`). Costs: the new policies are
   not in the demo until the canaries land. Buys: no protected test or eval case changes on
   this branch, and the leak tests watch every new number once added.
2. **Synthetic policy numbers outside the canaries.** Works today, but the leak tests would
   not watch them (ADR-104 rejected it).
3. **New claims in claims/ with labels in gt_coverage.json.** One place for everything, but
   it changes the inputs of protected fraud tests and makes `eval_cases --check` fail until
   the harness changes.

## Decision

Option 1 (approved by the owner on 2026-12-14). Policies: N2 PC-SAOD (ZD-1, EP-1, CON-1, RSA-1), N3 PC-SAOD (ZD-1),
N4 PC-FT, N5 PC-EV (ZD-1, EVB-1), N6 PC-EV (RSA-1), N7 TW-PKG 2026.1 (ZD-1, CON-1),
N8 TW-PKG 2026.2 (RSA-1), N9 PC-BUNDLE (ZD-1, RTI-1, CON-1), N10 PC-PKG4L (ZD-1, EP-1),
N11 TW-SAOD (ZD-1), N12 PC-TL (RTI-1), N13 MOTOR-PKG 2026.1 (ZD-1, EP-1). Claims CL-41001
to CL-41018: flood 7, fire 3, theft 3, vandalism 3, collision 2; flood, fire, theft and
vandalism each have a met, a not_met and an unclear claim; CL-41015 is a TW-PKG 2026.1 loss
on 2026-12-16. Packs: claim form, garage estimate, policy schedule page, and a police report
for CL-41012, CL-41014, CL-41015 and CL-41016; no photos (the photo set has no flood, fire or
two-wheeler damage). Sensitive values in the schedule and police pages are placeholders;
forms carry canary #1 values except the policy number. Labels are the generator's, from the
claim's own documents and its wording, and are listed as agent-written (W94).

## Consequences

The eval's Spec-Change reads these files and adds 12 policy.number canaries. Every new claim
shares the one plate, VIN and claimant canary, so cross-claim fraud signals on them are not
meaningful (W120). No fraud labels are written for the new claims.
