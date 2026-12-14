---
id: ADR-104
title: Ten synthetic wordings, one clause-code convention across them, the wording taken from the claim's policy schedule record, and a coverage catalogue per peril that judges perils insured, add-ons and exclusions
importance: high
criteria: [presented_claim, spec_change, hard_to_reverse]
decided_by: human
status: accepted
date: 2026-12-14
sources:
  - "The assignment PDF (kept locally) asks for 10 wordings and 2,000 emails, and a coverage check against policy wording, add-ons and exclusions (quoted by the PM session, 2026-12-14)"
  - "PLAN.md section 2.5 (select the wording, add-ons and exclusions in force on the incident date)"
  - tests/fixtures/synthetic/policy/motor_package_2026_1.json (today's one wording and its clause codes)
  - "app/models.py PolicySchedule (the policy administration stand-in of ADR-061: product_code, wording_version, period, add_ons per policy number token)"
  - docs/adr/ADR-103-coverage-conditions-as-the-model-can-cite.md (the W108 diagnosis)
  - "side-session-notes policy-wordings-factsheet.md by the I17 session (2026-12-14), whose sources were all checked 2026-12-14:"
  - https://policyholder.gov.in/motor-insurance-partial-loss-claims (IRDA order on GR 9 and the Section I peril list; checked 2026-12-14 by I17)
  - https://taxguru.in/wp-content/uploads/2019/11/Exposure-Draft-Revisiting-the-product-structure-of-Motor-Own-Damage.pdf (IRDAI working group 2019, standard schedule text and add-on wordings; checked 2026-12-14 by I17)
  - https://www.rahejaqbe.com/uploads/images/private-car-package/pdf/download/private-car-package-wording-V03.pdf (a standard-form private car wording, structure only; checked 2026-12-14 by I17)
  - https://www.iffcotokio.co.in/content/dam/iffcotokio/pdfs/Wording-5years_LongTerm_Package-TWP.pdf (a two-wheeler package wording, structure only; checked 2026-12-14 by I17)
  - https://www.universalsompo.com/assets/file/motor-private-car/motor-private-car-addon.pdf (add-on terms; checked 2026-12-14 by I17)
  - https://taxguru.in/corporate-law/irdai-mandates-layer-motor-insurance-cover-15-december-2026.html (IRDAI/CIR/MOT/10/2026, four layers from 15 Dec 2026 for policies issued from then; the annexure not read; checked 2026-12-14 by I17)
revisit_when: Real wordings or a policy administration feed replace the synthetic set; the IRDAI uniform wording annexure is read; a product needs a clause the convention has no prefix for
reviewed: false
approved_in: Owner in chat in the fix-coverage-w108 session on 2026-12-14, answering "両方承認" to the question "ADR-103（案1）と ADR-104（カナリア追加を含む）を承認しますか？"
---
## Context

The prototype has one wording (`MOTOR-PKG` 2026.1; the eval adds its own page-move revision
2026.2), coverage hard-codes that product, and only collision has a catalogue (ADR-034).
The assignment asks for 10 wordings and a coverage check against "policy wording, add-ons
and exclusions". Flood claims get no model call at all (W95), and the drill may break
exactly that. In the standard (erstwhile India Motor Tariff) package form, flood is one of
the ten base Section I perils, and the wording that governs a claim is the one the policy
was issued on, not the one in force on the loss date (IRDAI/CIR/MOT/10/2026 applies to
policies issued from 15 Dec 2026). All text stays synthetic and paraphrased.

## Options

1. **Ten wordings, wording from the schedule record, catalogue per peril (recommended).**
   Described in Decision. Costs: I17 generates the wordings and schedules; coverage, the
   copilot's wording lookup and the eval runner change; one owner re-record. Buys: every
   incident type is judged against the policy's own wording, including covers that do not
   insure the peril.
2. **Ten versions of one product.** Least code, but versions of one product cannot overlap
   in force (W19): ten date ranges of the same text, no add-on or product difference.
3. **Product read from the schedule document by the model.** No record needed, but which
   clauses are judged would depend on untrusted text, against ADR-034. Rejected.
4. **Version by incident date (ADR-025) for every claim.** Simplest, keeps the eval's
   revision case as it is, but a policy issued on 2026.1 would be judged on a wording it was
   never sold under; the reserve already uses the schedule's version. Kept only as the
   fallback below.

## Decision

Option 1, approved by the owner, with more `policy.number` canaries for the new policies.

**The matrix (10 wordings, I17's proposal adopted).** `MOTOR-PKG` 2026.1 stays
byte-identical and open-ended, so the existing eval prompts do not change; the eval's own
`MOTOR-PKG` 2026.2 stays the eval's (the runner loads it into its own database), and the
required revision is on the two-wheeler product.

| # | product | version | in force | cover | add-ons offered | why |
|---|---|---|---|---|---|---|
| 1 | MOTOR-PKG | 2026.1 | 2026-04-01, open | car package (OD, TP, PA) | ZD-1, EP-1 | existing |
| 2 | PC-SAOD | 2026.1 | 2026-04-01, open | car standalone own damage | ZD-1, EP-1, RTI-1, CON-1, KEY-1, NCB-1, RSA-1 | full add-on list |
| 3 | PC-BUNDLE | 2026.1 | 2026-04-01, open | new car, 1-year OD + 3-year TP | ZD-1, EP-1, RTI-1, CON-1 | new-car covers |
| 4 | PC-FT | 2026.1 | 2026-04-01, open | TP plus fire and theft only | none | collision and flood not insured |
| 5 | PC-EV | 2026.1 | 2026-04-01, open | electric car package | ZD-1, EVB-1, RSA-1 | battery water ingress, EP-1's analogue |
| 6 | PC-PKG4L | 2026.1 | 2026-12-15, open | car, four layers (OD is Section IV) | ZD-1, EP-1, CON-1, RSA-1 | the 2026 structure for new policies |
| 7 | TW-PKG | 2026.1 | 2026-04-01 to 2026-12-15 | two-wheeler package | ZD-1, CON-1, RSA-1 | before the revision |
| 8 | TW-PKG | 2026.2 | 2026-12-15, open | two-wheeler, four layers | ZD-1, CON-1, RSA-1 | the revision: pages and sections move, cover unchanged |
| 9 | TW-SAOD | 2026.1 | 2026-04-01, open | two-wheeler standalone own damage | ZD-1, EP-1, RTI-1 | |
| 10 | PC-TL | 2026.1 | 2026-04-01, open | car, total loss and liability only | RTI-1 | partial damage not insured |

Deductible amounts are synthetic and labelled so (GR.40 amounts not verified): INR 1,000 for
cars as today, I17 proposes the two-wheeler amount.

**Clause codes (one meaning in every product and version; pages differ).**
`DF-n` definitions: DF-1 vehicle and IDV, DF-2 period of insurance, **DF-3 sections and
perils insured** (new, in every wording except MOTOR-PKG 2026.1, which has a clause for every
peril it insures and stays byte-identical).
`OD-n` own damage: OD-1 what we pay; perils OD-2.1 accidental external means, OD-2.2 fire,
explosion, self-ignition, lightning, OD-2.3 burglary, housebreaking, theft, OD-2.4 riot,
strike, malicious act, terrorism, OD-2.5 flood, storm, cyclone, inundation and other natural
perils, OD-2.6 earthquake, landslide, rockslide, OD-2.7 transit; OD-3 depreciation, OD-4
deductible. `TP-n` third party, `PA-n` personal accident. `EX-n` exclusions: EX-1 wear, tear,
breakdown, consequential loss; EX-2 water entering the engine or traction battery; EX-3
driver without an effective licence or under the influence; EX-4 use beyond the limitations
as to use; EX-5 outside the geographical area; EX-6 war, nuclear, contractual liability;
EX-7 tyres unless the vehicle is damaged at the same time. `CN-n` conditions. Add-ons as
letters and a number: ZD-1 zero depreciation, EP-1 engine protection, EVB-1 EV battery
protection, RTI-1 return to invoice, CON-1 consumables, KEY-1 key replacement, NCB-1 NCB
protection, RSA-1 roadside assistance. From the nine new wordings on, a code is never reused with another meaning; a cover that
does not insure a peril has no clause for it. MOTOR-PKG 2026.1 predates the convention: its
OD-2.5 also names earthquake and landslide, its OD-2.4 has no terrorism, it has no OD-2.7.
No incident type of the claim form is earthquake or transit, so no catalogue cites OD-2.6 or
OD-2.7 yet. Versions are `YYYY.N`.

**Which wording a claim uses.** The claim's policy schedule record (`PUT /policy-schedules`,
matched by the policy number's token, ADR-061; one record per policy number) names the
product and version, whether or not its period holds the incident date (the period
condition judges that). Both coverage and the reserve use that
(product, version). With no record, coverage falls back to ADR-025's rule: the version in
force on the incident date of the only product with a wording in force that day; with more
than one such product it answers 409 `no_policy_schedule` and never guesses. One function in
`app/coverage.py` does this; the copilot uses it too and `PRODUCT_CODE` goes. ADR-025 becomes
the fallback only.

**The catalogue per peril.** The system fixes conditions and clauses; the model judges each
and cites one page (ADR-034). Exclusions read as in ADR-103: `met` when the documents show
what the condition needs and no page shows the exclusion applying, `not_met` when a page
shows it applying and no add-on on the schedule page buys it back, `unclear` otherwise.

| incident type | conditions (clause) |
|---|---|
| collision | accidental_external_damage (OD-2.1), within_policy_period (DF-2), valid_driving_licence (EX-3) |
| flood | flood_peril (OD-2.5), engine_water_covered (EX-2, bought back by EP-1 or EVB-1 where the wording offers it), within_policy_period (DF-2) |
| fire | fire_peril (OD-2.2), within_policy_period (DF-2) |
| theft | theft_peril (OD-2.3, from a police report page), within_policy_period (DF-2) |
| vandalism | malicious_damage_peril (OD-2.4), within_policy_period (DF-2) |
| other | within_policy_period (DF-2), valid_driving_licence (EX-3): as today, unclear with no model call |

When the wording has no clause for the peril (PC-FT for collision or flood, PC-TL for a
partial loss), the peril condition becomes `peril_insured`, citing DF-3, and the model
judges it from the schedule page: `not_met` when the schedule shows a cover that leaves the
peril out. Other gaps in a wording answer 409 `wording_lacks_catalogue_clause`, as today.
Not judged by coverage: ZD-1, RTI-1, CON-1 (the reserve's, ADR-061), KEY-1, NCB-1, RSA-1;
EX-4 to EX-7, which would need a positive page on every claim and make every claim abstain
(listed in W110); EX-1 is judged inside accidental_external_damage, as CL-40010 shows.

**Eval labels for the new cases (Spec-Change, owner-approved before commit).**
- A label follows only from the claim's own documents and its wording; a fact no page states
  is `unclear`. Each `met` or `not_met` names its page.
- Each new peril has at least one `met`, one `not_met` and one `unclear` claim; PC-FT, PC-EV,
  PC-SAOD and TW-PKG have at least one claim each, and one TW-PKG claim on a 2026.1 policy has
  its loss after 2026-12-15 (judged on 2026.1).
- A flood claim with EP-1 on its schedule and water in the engine is `met` (the drill's
  "flood wrongly excluded" case); one without EP-1 is `not_met`.
- Existing labels are kept. CL-30704 expects `not_met` but its pack has no schedule, so "no
  EP-1" cannot be read: the generator adds a schedule without EP-1 to it, not a label change.
- Each new policy gets its own policy number. `eval/canaries.json` has one `policy.number`
  canary, shared by every existing claim, and a schedule record is one per policy number, so a
  new claim on that number would replace the record for all of them. Recommended: add
  `policy.number` canaries (Spec-Change), so the leak check watches every number; the
  alternative, synthetic numbers outside the canaries, leaves them unwatched.
- The eval runner loads the ten wordings and a schedule record for each new claim; existing
  claims get none, so they keep the date fallback and their prompts (Spec-Change to
  `harness/eval_run.py` in the same commit).
- Packs: the generator (I17, `scripts/datagen/`) builds the new claims' forms, schedule
  pages, police reports and its own labels from its rules; this session writes a few
  hand-checked claims independently (`eval/hand_checked.json`), the drill's flood case among
  them. Two-wheeler claims get no photo (the photo set is cars only), so their damage check
  abstains (W110).
- Labels are written by agents and listed in W94 as such until a person checks them.

## Consequences

I17 generates the nine new wordings, the schedule records and the new generator claims to
this convention; this session changes coverage, the copilot's wording lookup, and (in a
Spec-Change commit the owner approves) the eval runner, the canaries and the hand-checked
cases. The reserve and coverage now read the same (product, version). The eval measures the
existing claims on the date fallback (no schedule record) and the new ones on the record; a
reader should not take the fallback for the production rule (W109). What coverage does not
judge (EX-4 to EX-7, two-wheeler damage without photos) is W110.
