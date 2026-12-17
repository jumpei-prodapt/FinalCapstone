---
id: ADR-160
title: Cap a plate-model box at 0.059 of the photo (the 95th percentile of plate size, not 0.25) so less damage is blurred, under five conditions (a high-score above-cap box is not dropped; the evaluation never sends a photo emptied by the cap; 0 sent sharp on test, relit, held-out, fixtures and demo claims, and no new leak on any split; damage recall re-measured; a separate pull request by 15:00 IST or applied after the presentation)
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the blur-damage-tradeoff session on 2026-12-17 ("B（条件つき）": option B with the conditions (a) to (e) the PM proposed, put to the owner in that chat). The owner had first picked B in the PM session''s chat at about 07:10 IST; that was recorded only once the owner answered in this one. Condition (c) was then reworded at the PM''s request, approved by the owner in the same chat ("PM 案で直す")'
date: 2026-12-17
sources:
  - evidence/blur-damage-tradeoff.md and evidence/blur-damage-tradeoff.json (measured 2026-12-17, real model, 5 runs a pattern)
  - "command: uv run python -m scripts.experiments.blur_damage_tradeoff offline (no model: blur, holds, plate test split under every pattern)"
  - "command: uv run --env-file .env python -m scripts.experiments.blur_damage_tradeoff send --pattern P4b --rep 1"
  - "app/imaging/detectors.py MODEL_BOX_MAX_AREA_SHARE = 0.25, _plate_like (a box above it is neither blurred nor counted for vouching) and the vouching rule in VouchedPlateDetector.detect, on task/small-plates-v2 (PR #102)"
  - "app/imaging/redaction.py redact (uncertain and no-box photos held); app/damage.py (every photo of a run redacted before the first is sent, one hold holds the run); app/reveals.py blurred and app/main.py photo route (the same redact result is shown to parties)"
  - "command: count of labelled plates above 0.059 of the photo, from data/plates-vrp/{test,valid,train}/_annotations.coco.json (test 41 in 41 photos, none with a second plate; valid 89, 1 with a second plate; train 304, 1)"
  - docs/adr/ADR-137-plate-release-rule-second-detector.md
  - docs/adr/ADR-118-damage-public-eval.md
  - "docs/weaknesses.md W201 (main); W287 on task/small-plates-v2 (PR #102); W302, W303 (this pull request)"
  - "Independent review of this record by a Fable subagent for the owner (relayed by the PM on 2026-12-17; advice, not approval)"
revisit_when: The plate set used here is replaced by Indian claim photos (W175), or the redactor's plate models or release rule change, or a plate is sent sharp in any evaluation with the cap in place, or B or D is measured on more large plates
---

## Context

The redactor of ADR-137 plus the text-row pass of PR #102 blurs a median 51% of each damage
close-up and 68% of the labelled damage (W287). It was measured on the small-plates branch;
main does not have that redactor yet, so main has no P1 or B numbers of its own.

Damage recall was measured with the real model on 38 damage photos
([evidence](../../evidence/blur-damage-tradeoff.md)). 35 are photos the app sends as it is;
3 are released only by ADR-118's evaluation rule (no plate found). On them, P1's recall is
0.29–0.36 over 5 runs. One earlier run with another redactor that blurred little (damage-v3,
2026-12-16) scored 0.51 on the same photos; that is a reference, not a measured cause.
Six other ways of blurring were measured. Only one beat P1's range and sent no plate sharp
on the plate test split: capping the size of a plate-model box. A redactor change is a
red-line control, so the owner decides.

## Options

| | Damage recall, 5 runs (P1's range 0.286–0.357) | Plates sent sharp, test (902) | Plate photos held, test (882) | Damage close-ups the app sends (163) |
|---|---|---|---|---|
| **A. Keep as it is (P1)** | 0.286–0.357 | 0 | 75 | 40 |
| **B. Cap at 0.059 (P4b)** | **0.429–0.480** | 0 (of 41 plates the cap affects, see risks) | 91 | 36 |
| C. Cap at 0.139 (P4a) | 0.327–0.367 (overlaps P1's range) | 0 | 79 | 38 |
| D. A photo with an above-cap model box is held, not the box dropped | not measured | not measured | not measured | not measured |
| Higher blur thresholds (P2a, P2b), boxes blurred one by one (P3), or P2a+P3+P4a (P6) | 0.347–0.500 | **1 to 3: red-line failure** | 75–79 | 38–40 |

**A. Keep as it is.** Costs damage recall: the median run finds 30 of 98 labelled types on
the 38 photos. Buys nothing new on plates, and changes nothing on the day of the feature
freeze.

**B. Cap a plate-model box at 0.059 of the photo.** The cap is the 95th percentile of
labelled plate area on the plate set's valid split, rounded up. It is taken from label
areas but applied to model-box areas, which are not the same thing (a model box can be
looser or tighter than the label). One constant, `MODEL_BOX_MAX_AREA_SHARE`, goes from 0.25
to 0.059. A larger model box is neither blurred nor counted towards vouching for a plate.
- Buys: recall 0.429–0.480 on the same 38 photos (every run above P1's best), precision
  about the same (0.694–0.754 against 0.622–0.778). Damage under blur on those photos goes
  from 45% to 27%, and on all 163 from 68% to 19%.
- Costs: more photos held for a person. On the plate test split 91 of 882 photos are held,
  not 75, because a plate larger than 5.9% of the photo (a close-up) no longer vouches.
  Plates missed go from 10 to 16, all in held photos. Of the 163 damage close-ups the app
  sends 36, not 40. A claimant's close-up of a number plate is held rather than released.

Risks of B (from the independent review, checked):

1. **The test that matters is small.** The cap changes the outcome only for plates larger
   than 5.9% of the photo. On the test split there are 41, each alone in its photo (valid:
   89, 1 with a second plate; train: 304, 1). "0 sent sharp" is therefore 0 of 41 for what
   B changes, with no photo where a second plate could release a large one. With 0 of 41,
   a leak rate of up to about 7% cannot be ruled out (95% upper bound).
2. **A second way to leak.** An above-cap box leaves both the blur and the vouching. The
   photo is still released if any under-cap model box elsewhere scores 0.7 or more (a
   badge, a sign, part of the same plate), or a shape box overlaps a model box scoring 0.2
   or more. The large plate is then sent sharp unless the shape detector boxed it, and that
   detector misses most real plates on its own (W174). The text-row pass only blurs narrow
   boxes, so it does not cover a large plate.
3. **Where a leak would show.** The app has no lenient release: uncertain and no-box
   photos are held, and photos reach a model only through `app/damage.py`. But the same
   redacted photo is what parties see (`app/reveals.py`, the photo route in `app/main.py`),
   so a plate sent sharp under B would also be shown sharp there. And the evaluation
   script's `--accept-no-plate` (ADR-118) sends photos whose only problem is "no plate
   found": under B, those damage photos go from 3 to 36, many of them photos whose only
   boxes the cap dropped. That evaluation would need a stricter rule before it is run
   under B.
4. **Per claim, holds dominate.** The 5 runs repeat the same 38 photos, so the error from
   which photos were sampled is not measured. Per photo, share sent times recall is about
   0.075 for A (40/163 × 0.306) and 0.099 for B (36/163 × 0.449). A damage run is held as a
   whole if any of its photos is held (`app/damage.py`), so for a claim with several
   photos the holds weigh more than the recall (W150).

**C. Cap at 0.139.** Little change: recall overlaps P1's range, 4 more plate photos held.

**D. Hold a photo with an above-cap model box (not measured).** Instead of dropping a large
model box, the photo is held as uncertain. This closes risk 2 (a large box can no longer
be released by another box) and keeps the blur of the photos that are sent as small as in
B. It holds every photo with a large low-score box, so on the damage close-ups it may send
fewer photos than B or even A. It needs its own measurement on the same sets before it
can be chosen.

**Not options:** P2a, P2b, P3 and P6 score higher than P1 but each sent 1 to 3 plates sharp
on the test split. Blurring overlapping boxes one by one (P3) is weaker than merging them:
the merged box carries the largest box's blur radius over the whole area.

**Not measured:** D; a cap between 0.059 and 0.139 or below 0.059; a cap on blur only (with
large boxes still vouching); "no blur" on these photos (no photo has zero candidates, and
no unblurred photo is sent); how the model judges the 115 photos every pattern holds as
uncertain.

## Decision

**B, with conditions.** The owner chose option B with five conditions. The agent had
recommended A now (B's red-line evidence is 0 of 41 large plates, with a leak path the test
split cannot exercise). The conditions close that path and make the change wait for
evidence:

- **(a) Close the second leak path (risk 2).** An above-cap model box that scores at or
  above that model's vouch threshold is not dropped. Either it stays blurred and vouching,
  or the photo is held; the choice between the two is made from offline numbers. Only
  low-score above-cap boxes are dropped. A synthetic test covers it: one large plate plus a
  small high-score box elsewhere must not be sent sharp.
- **(b) The evaluation never sends what the cap emptied (risk 3).** `--accept-no-plate`
  (`scripts/eval_damage_public.py`, ADR-118) never sends a photo whose only boxes were
  dropped by the cap.
- **(c) The plate evaluations, re-run on the implementation, show no new leak:** 0 plates
  sent sharp on the test split, the lighting (relit) and held-out sets, the 12 fixtures and
  the demo claims Q1 to Q6; and on every split (valid and train's small plates included),
  no photo newly sent with a sharp plate compared with the current redactor. Otherwise the
  change is not merged. (The current redactor already sends 6 plates sharp on valid and 16
  on train's small plates, W288, so "0 everywhere" could not be met by any change.)
- **(d) Damage recall is measured again** for the final variant with the real model in the
  sandbox (5 runs on the same 38 photos), inside the existing ₹300 cap (₹51.08 used).
- **(e) The implementation is its own code pull request from main**, after PR #102 is
  merged, green by 15:00 IST on 2026-12-17. If it is not, B stays accepted, is applied
  after the presentation, and the presentation uses A's numbers.

Option D is not chosen; condition (a) may choose "hold the photo" for the high-score case,
which is D for that case only. Nothing in the redactor changes in this pull request.

## Consequences

- A: W287 stays as measured, and the damage numbers quoted for the app are for photos with
  about half the damage blurred. W302 says so.
- B (chosen, with conditions): damage photos lose less to blur. More plate close-ups go to a person (+16 of 882 on
  the test split). Risks 1 to 3 stay open until measured. Docs that quote 75 held photos
  or 68% damage under blur need new numbers.
- Either way, the damage judgment measured here is on 38 photos, 5 runs each. Strict
  release still sends only 40 of 163 damage close-ups, so most damage photos go to a
  person whatever is chosen (W150).
