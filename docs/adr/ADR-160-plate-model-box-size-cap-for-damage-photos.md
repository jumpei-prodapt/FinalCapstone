---
id: ADR-160
title: Whether to cap a plate-model box at the 95th percentile of plate size (0.059 of the photo, not 0.25), so less damage is blurred; measured, the owner decides
importance: high
criteria: [red_line_control, presented_claim]
decided_by: ai
status: proposed
date: 2026-12-17
sources:
  - evidence/blur-damage-tradeoff.md and evidence/blur-damage-tradeoff.json (measured 2026-12-17, real model, 5 runs a pattern)
  - "command: uv run python -m scripts.experiments.blur_damage_tradeoff offline (no model: blur, holds, plate test split under every pattern)"
  - "command: uv run --env-file .env python -m scripts.experiments.blur_damage_tradeoff send --pattern P4b --rep 1"
  - "app/imaging/detectors.py MODEL_BOX_MAX_AREA_SHARE = 0.25 and _plate_like (a box above it is neither blurred nor counted for vouching), on main and on task/small-plates"
  - docs/adr/ADR-137-plate-release-rule-second-detector.md
  - "docs/weaknesses.md W201 (main); W287 on task/small-plates (PR #100); W302 to W304 (this pull request)"
revisit_when: The plate set used here is replaced by Indian claim photos (W175), or the redactor's plate models or release rule change, or a plate is sent sharp in any evaluation with the cap in place
---

## Context

The redactor of ADR-137 blurs a median 51% of each damage close-up and 68% of the labelled
damage (W287). Measured with the real model on the 38 damage photos the app sends, that blur
takes the damage judgment's recall from about 0.51 (an earlier run with almost no blur) to
0.29–0.36 ([evidence](../../evidence/blur-damage-tradeoff.md)). Six other ways of blurring
were measured. Only one beat that range and sent no plate sharp on the plate test split:
capping the size of a plate-model box. A redactor change is a red-line control, so the
owner decides.

## Options

| | Damage recall, 5 runs (P1's range 0.286–0.357) | Plates sent sharp, test (902) | Plate photos held, test (882) | Damage close-ups the app sends (163) |
|---|---|---|---|---|
| **A. Keep as it is (P1)** | 0.286–0.357 | 0 | 75 | 40 |
| **B. Cap at 0.059 (P4b)** | **0.429–0.480** | 0 | 91 | 36 |
| C. Cap at 0.139 (P4a) | 0.327–0.367 (overlaps P1's range) | 0 | 79 | 38 |
| Higher blur thresholds (P2a, P2b), boxes blurred one by one (P3), or P2a+P3+P4a (P6) | 0.347–0.500 | **1 to 3: red-line failure** | 75–79 | 38–40 |

**A. Keep as it is.** Costs damage recall: the median run finds 30 of 98 labelled types
on the photos sent, against about 50 with almost no blur. Buys nothing new on plates.

**B. Cap a plate-model box at 0.059 of the photo** (the 95th percentile of labelled plate
area on the plate set's valid split, rounded up). One constant, `MODEL_BOX_MAX_AREA_SHARE`,
goes from 0.25 to 0.059. A larger model box is neither blurred nor counts towards vouching
for a plate.
- Buys: recall 0.429–0.480 on the same 38 photos (every run above P1's best), precision
  about the same (0.694–0.754 against 0.622–0.778). Damage under blur on those photos goes from 45% to 27%,
  and on all 163 from 68% to 19%.
- Costs: more photos held for a person. On the plate test split 91 of 882 photos are held,
  not 75, because a plate larger than 5.9% of the photo (a close-up) no longer vouches.
  Plates missed go from 10 to 16, all in held photos. Of the 163 damage close-ups the app
  sends 36, not 40. A claimant's close-up of a number plate is held rather than released.
- Risk left: a large plate the shape detector does not box, in a photo that another
  plate releases (two vehicles), would be sent sharp. None did so on the test split. It is one
  set of non-Indian plates (W175), and the cap was chosen on its valid split and checked
  once on its test split.

**C. Cap at 0.139.** Little change: recall overlaps P1's range, 4 more plate photos held.

**Not options:** P2a, P2b, P3 and P6 score higher than P1 but each sent 1 to 3 plates sharp
on the test split. Blurring overlapping boxes one by one (P3) is weaker than merging them:
the merged box carries the largest box's blur radius over the whole area.

**Not measured:** a cap between 0.059 and 0.139 or below 0.059; a cap on blur only (with
large boxes still vouching); "no blur" on these photos (no photo has zero candidates, and
no unblurred photo is sent); how the model judges the 115 photos every pattern holds as
uncertain.

## Decision

Proposed, not decided. The agent's recommendation is **B**. It is the only pattern measured
that beats P1's run-to-run range on damage recall (by about 0.14) and sends no plate sharp.
Its cost falls on the fail-closed side: more photos held for a person. If the owner chooses
B, the change goes in its own pull request after PR #100 is merged. That pull request
changes the one constant and re-runs the plate evaluations on main (test split, lighting,
held-out, fixtures). It is accepted only if they still show 0 plates sent sharp.

## Consequences

- B: damage photos lose less to blur. More plate close-ups go to a person (+16 of 882 on
  the test split). Docs that quote 75 held photos or 68% damage under blur need new numbers.
- A: W287 stays as measured, and the damage numbers quoted for the app are for photos with
  about half the damage blurred.
- Either way, the damage judgment measured here is on 38 photos, 5 runs each. Strict
  release still sends only 40 of 163 damage close-ups, so most damage photos go to a
  person whatever is chosen (W150).
