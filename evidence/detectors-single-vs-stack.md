# Each plate detector alone, against the stack

The plate decisions so far (ADR-056, ADR-137, ADR-157, ADR-160) were measured on the
combined stack. At the owner's request (2026-12-17), this measures each detector on its own,
side by side with the stack, with **no model call**. Measured on 2026-12-17 on the redactor
of `task/small-plates` at `1e128ff`. Its code is the same as PR #102's (only comments
differ), merged into main on 2026-12-17. Counts and rates:
[detectors-single-vs-stack.json](detectors-single-vs-stack.json).

## In short

- **Every detector alone sends plates sharp on the test split** (a red-line failure): the
  shape detector 21, LPD-YuNet 6, YOLOv9-t 1, the text rows 230, and the two plate models
  together without the shape detector 2. **The stack sends 0.** This is why the stack
  exists. No single detector, and no pair measured, is safe alone.
- **YOLOv9-t is the strongest single detector**: 1 plate sharp on test, 21 missed, 53 photos
  held. It blurs 9% of the damage on the damage close-ups.
- **The damage blur comes from LPD-YuNet.** Alone it covers 66.2% of the labelled damage
  pixels. The stack covers 68.4%, YOLOv9-t alone 9.0%, the shape detector 3.3%, the text rows
  2.5%. W287 called the cause "low-score plate-model boxes"; this narrows it to LPD-YuNet.
- **The stack is not perfect on the splits it was tuned on.** It sends 6 plates sharp on
  valid and 16 on train's small-plate photos (15 of them under 40 px). These are W288's
  known residual (W288 counts 6 and 15 with its own measure). Valid and train chose the
  stack's thresholds, so test is the split that decides.
- **Time:** the stack takes 0.252 s a photo (median) and 0.508 s (p95), against 0.027 s for
  the shape detector alone.

Real-model damage recall per arm: **approved, not run.** The owner approved it on
2026-12-17, in the PM session's chat, relayed to this one. The rule is that only an arm
with 0 plates sharp on test may send damage photos to the model, and no arm except the stack
meets it. The stack is P1, already measured 5 times in
[blur-damage-tradeoff.md](blur-damage-tradeoff.md). So nothing was spent on the single arms.

## The rule, fixed before measuring

Each arm is one plate detector, or the stack, under the same rule:

- **Blur** every box at or above that detector's blur threshold as the app sets it:
  LPD-YuNet from 0.1, YOLOv9-t from 0.05 (ADR-137), each kept to a plate's geometry as in
  the stack. The text rows keep ADR-157's width limit, at most 8% of the photo's width. The
  shape detector blurs every candidate, as in ADR-056.
- **Release** the photo only when that detector itself vouches for a plate. For the plate
  models that is a box at 0.7 or more (ADR-137's vouch threshold). For the shape detector
  it is its own "ok" (every candidate stable across levels, ADR-056). Otherwise the photo
  is held, as the redactor holds: "uncertain" when the detector found something but did not
  vouch, "no plate" when it found nothing.
- **The text rows have no vouch in the app**: in the stack they only add blur. Alone, a row
  they blur counts as their vouch, as a stable candidate does for the shape detector.
  "Never vouches" would hold every photo, so it would send nothing sharp and nothing at all.
- **LPD-YuNet + YOLOv9-t, no shape:** both models' boxes are blurred, and a box of either
  at 0.7 or more vouches. The shape detector's path in ADR-137 (a shape box with a model
  box of 0.2 or more on it) is gone with the shape detector.
- **The stack:** the app's default as on that branch: ADR-137 plus ADR-157's text rows.
- **Faces stay on in every arm** (OpenCV's Haar cascades). They are not plate detectors;
  their boxes are blurred and count in the blurred shares.
- **Same image path in every arm:** `app.imaging.redact` (decode, detect, pad and blur, a
  new JPEG without Exif). The plate outcomes are counted by `scripts/eval_plate_real.py`,
  unchanged: a plate is **missed** when under 90% of it lies in a blurred area, and **sent
  sharp** when its photo is sent and `harness.image_blur.is_blurred` does not find it
  blurred.

## Plates

### Test split (882 photos, 902 plates): the split that decides

| Arm | Plates sent sharp | Photos sent with a sharp plate | Missed | Photos held | Photos sent | Blurred share of a sent photo, median |
|---|---|---|---|---|---|---|
| Shape detector alone (ADR-056) | **21: red-line failure** | 18 | 716 | 702 | 180 | 0.087 |
| LPD-YuNet alone | **6: red-line failure** | 5 | 65 | 215 | 667 | 0.103 |
| YOLOv9-t alone | **1: red-line failure** | 1 | 21 | 53 | 829 | 0.078 |
| PP-OCRv3 text rows alone | **230: red-line failure** | 225 | 834 | 586 | 296 | 0.010 |
| LPD-YuNet + YOLOv9-t, no shape | **2: red-line failure** | 2 | 14 | 34 | 848 | 0.108 |
| **Stack** (ADR-137 + ADR-157 text rows) | **0** | 0 | 10 | 75 | 807 | 0.111 |

The stack's row repeats the numbers of PR #102 (10 missed, 75 held, 0 sharp). The shape
detector's row is the W174 finding: it misses most real plates and releases photos anyway.

### Valid split (1,765 photos, 1,840 plates): a second view, used for tuning

| Arm | Plates sent sharp | Photos sent with a sharp plate | Missed | Photos held | Photos sent |
|---|---|---|---|---|---|
| Shape detector alone | **46** | 42 | 1,423 | 1,373 | 392 |
| LPD-YuNet alone | **12** | 11 | 150 | 399 | 1,366 |
| YOLOv9-t alone | **7** | 6 | 71 | 124 | 1,641 |
| PP-OCRv3 text rows alone | **512** | 489 | 1,682 | 1,132 | 633 |
| LPD-YuNet + YOLOv9-t, no shape | **5** | 4 | 46 | 83 | 1,682 |
| Stack | **6** | 5 | 34 | 174 | 1,591 |

### Train split, photos with a plate under 40 px (453 photos, 645 plates, 563 under 40 px)

| Arm | Plates sent sharp | Missed | Photos held | Photos sent | Under 40 px: sharp / missed / held (of 563) |
|---|---|---|---|---|---|
| Shape detector alone | **44** | 587 | 381 | 72 | 34 / 508 / 483 |
| LPD-YuNet alone | **38** | 329 | 306 | 147 | 36 / 298 / 392 |
| YOLOv9-t alone | **25** | 126 | 171 | 282 | 24 / 119 / 224 |
| PP-OCRv3 text rows alone | **195** | 369 | 106 | 347 | 158 / 322 / 151 |
| LPD-YuNet + YOLOv9-t, no shape | **22** | 105 | 154 | 299 | 21 / 98 / 205 |
| Stack | **16** | 80 | 169 | 284 | 15 / 78 / 227 |

On valid and train every arm sends plates sharp, the stack included. Those two splits
chose the stack's thresholds (ADR-137 on valid, ADR-157 on train and valid), so they are
not clean tests, and the stack's leaks there are W288's residual. The stack sends the fewest plates sharp on test (0)
and on train's small plates (16; YOLOv9-t alone 25). On valid the two plate models without
the shape detector send 5, one fewer than the stack's 6.

## Damage close-ups (163 photos, no model)

| Arm | Damage pixels blurred | Photo blurred, median | Sent as the app would | Held, uncertain | Held, no plate |
|---|---|---|---|---|---|
| Shape detector alone | 0.033 | 0.010 | 2 | 5 | 156 |
| LPD-YuNet alone | **0.662** | 0.489 | 22 | 128 | 13 |
| YOLOv9-t alone | 0.090 | 0.023 | 34 | 41 | 88 |
| PP-OCRv3 text rows alone | 0.025 | 0.012 | 74 | 0 | 89 |
| LPD-YuNet + YOLOv9-t, no shape | 0.684 | 0.501 | 41 | 115 | 7 |
| Stack | 0.684 | 0.507 | 40 | 120 | 3 |

- The shape detector's row is the app before ADR-137: it sent 2 of these photos, as
  measured in [damage-public.md](damage-public.md).
- The text rows alone "send" 74 photos only because a row they blur counts as a vouch here.
  On damage close-ups that is any text (badges, stickers): this rule would be unsafe in
  the app, and the plate rows above show it.
- Under the rule above, LPD-YuNet's low-score boxes (blurred from 0.1) do most of the
  hiding. The ADR-160 patterns that blurred less all changed LPD-YuNet's boxes too (P2's
  higher thresholds, P4's cap). A change to LPD-YuNet alone was not measured.

## Time and size

Redaction seconds per photo: `app.imaging.redact` wall time (the plate arm and the face
detector), on the first 150 photos of the test split, one photo at a time in one process.
Nothing was cached, the arm warmed up on one photo first, and nothing else of this session
was running. One Apple-silicon Mac. The small-plates pull request measured the stack at 0.347 s on the
same photos in another run, so compare arms within this table, not across runs.

| Arm | Seconds a photo, median | p95 | Model files | Size | Licence |
|---|---|---|---|---|---|
| Shape detector alone | 0.027 | 0.131 | none (our OpenCV code) | — | (OpenCV: Apache-2.0) |
| LPD-YuNet alone | 0.068 | 0.231 | `license_plate_detection_lpd_yunet_2023mar.onnx` | 4,146,213 bytes | Apache-2.0 |
| YOLOv9-t alone | 0.152 | 0.312 | `yolo-v9-t-640-license-plates-end2end.onnx` | 7,835,770 bytes | MIT (weights; trained with GPL-3.0 code, W200) |
| PP-OCRv3 text rows alone | 0.060 | 0.246 | `text_detection_en_ppocrv3_2023may.onnx` | 2,423,490 bytes | Apache-2.0 |
| LPD-YuNet + YOLOv9-t | 0.188 | 0.361 | both plate models | 11,981,983 bytes | as above |
| Stack | 0.252 | 0.508 | all three | 14,405,473 bytes | as above |

The face cascades ship with OpenCV (Apache-2.0) and run in every arm. Sizes and licences are
from `app/imaging/models/README.md`.

## The stack without one part (leave-one-out, no model)

At the PM's request, the stack was also measured with one of its four parts finding nothing,
under the stack's own release rule ([JSON](detectors-leave-one-out.json), counts only). Same
redactor, splits and photos as above; the stack's rows are the ones above.

| Arm | Test: sharp | missed | photos held (882) | Valid: sharp | Train small: sharp | Damage blurred (163) | Damage photos sent (163) | Median s | p95 s |
|---|---|---|---|---|---|---|---|---|---|
| Stack | **0** | 10 | 75 | 6 | 16 | 68.4% | 40 | 0.358 | 0.579 |
| Without the shape detector | **0** | 10 | 34 | 5 | 20 | 68.4% | 41 | 0.271 | 0.488 |
| Without LPD-YuNet | **0** | 14 | 88 | 6 | 15 | **9.2%** | 34 | 0.235 | 0.522 |
| Without YOLOv9-t | 4 | 48 | 243 | 10 | 23 | 67.0% | 21 | 0.156 | 0.416 |
| Without the text rows | 2 | 14 | 75 | 6 | 20 | 68.4% | 40 | 0.230 | 0.528 |

- **Without LPD-YuNet, the stack still sends 0 plates sharp on test, and the damage blur
  drops from 68.4% to 9.2%.** It misses 4 more plates on test (14, none of them sent sharp) and
  holds 13 more test photos (88). On valid it sends 6 sharp, as the stack does, and on
  train's small plates 15, one fewer. On the damage close-ups it sends 34 photos, not 40:
  56 are held because no plate was found (the stack: 3), and 73 as uncertain. This is the
  measurement W304 asked for, in its strongest form (LPD-YuNet removed, not retuned).
- **Without the shape detector, the stack also sends 0 sharp on test and holds far fewer
  photos** (34, not 75): the shape detector's doubt ("uncertain") is what holds most of the
  stack's photos. It sends 5 sharp on valid but 20 on train's small plates, 4 more than the
  stack, and the damage blur is unchanged.
- **YOLOv9-t and the text rows are what keep test at 0.** Without YOLOv9-t, 4 plates are
  sent sharp on test and 243 photos are held. Without the text rows, 2 are sent sharp (both
  under 40 px), which is what the text-row pass was added for (ADR-157).
- **"0 sharp" here is a count, not "the same photos".** The JSON gives counts per split, not
  which photos leak, so whether an arm sends sharp a photo the stack does not (the test of
  ADR-160's condition (c)) is not shown for valid and train. On test, both 0-sharp arms send
  none.
- **Time:** measured in one run, 150 test photos, nothing cached, one warm-up photo per arm.
  The stack took 0.358 s in this run and 0.252 s in the run above, so compare arms within
  one table only. Some light commands of this session (git, the ADR check) ran during this
  run.

Real-model damage recall for these arms was **not** measured: whether to spend on the arms
with 0 plates sharp on test (without the shape detector, without LPD-YuNet) is the owner's
decision, which the PM is asking for. A redactor without LPD-YuNet would also be a red-line
change (ADR-137), needing the plate evaluations of ADR-160's condition (c).

## How to reproduce

From a checkout of that redactor, with the datasets under `data/` (no key needed):

```bash
uv run python -m scripts.experiments.blur_damage_tradeoff arms --split test
uv run python -m scripts.experiments.blur_damage_tradeoff arms --split valid
uv run python -m scripts.experiments.blur_damage_tradeoff arms --split train-small
uv run python -m scripts.experiments.blur_damage_tradeoff arms --split damage
uv run python -m scripts.experiments.blur_damage_tradeoff arms-time --limit 150
uv run python -m scripts.experiments.blur_damage_tradeoff arms-report
# the leave-one-out arms, in their own files:
uv run python -m scripts.experiments.blur_damage_tradeoff arms --split test \
  --arms no_shape no_lpd no_yolo no_text --prefix ablation   # and valid, train-small, damage
uv run python -m scripts.experiments.blur_damage_tradeoff arms-time --limit 150 \
  --arms no_shape no_lpd no_yolo no_text stack --prefix ablation
uv run python -m scripts.experiments.blur_damage_tradeoff arms-report --prefix ablation \
  --report evidence/detectors-leave-one-out.json
```

Each `arms` run computes each model once per photo and reuses the answer for every arm
(the models are deterministic). `arms-time` caches nothing.

## What was not measured

- **Damage recall per arm with the model**: approved, not run. No arm except the stack
  sends 0 plates sharp on test, and the stack is P1, already measured.
- **Damage recall of the leave-one-out arms with the model**: waiting for the owner's
  decision. Only the arms without the shape detector and without LPD-YuNet qualify.
- **Other rules for a single detector**, such as lower vouch thresholds, or other pairs
  (shape with one model, a model with the text rows).
- **LPD-YuNet retuned alone** (a higher blur floor or a size cap for it only, YOLOv9-t
  unchanged). Only its removal was measured (the leave-one-out table above). A change
  of the redactor is a red-line decision (ADR-160) and would need the plate evaluations
  again.
- **Indian plates** (W175), the lighting and held-out sets, and the fixtures were not run
  per arm.
