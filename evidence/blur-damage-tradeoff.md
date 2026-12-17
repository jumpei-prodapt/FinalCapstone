# Blur against damage judgment: how each way of blurring trades them (W201, W287)

Measured on 2026-12-17 with the real model (gpt-6-luna, prompt `damage-v3`) through the
app's gateway, on the redactor of `task/small-plates` at `1e128ff` (ADR-137 plus the text-row
pass now in PR #102, which replaced PR #100; its redactor code is the same). Main does not
have that redactor yet, so these are not numbers of main. Numbers only: which way to blur
is the owner's decision.
Counts and rates: [blur-damage-tradeoff.json](blur-damage-tradeoff.json).

## In short

On 38 damage photos (35 that the app sends as it is, 3 released only by ADR-118's
evaluation rule), the damage judgment under P1's blur finds 0.29–0.36 of the labelled
types, and only one of the six other ways of blurring measured scores above that range
without sending a plate sharp on the plate test split:

- **P1, as it is:** recall 0.286–0.357 over 5 runs (median 0.306), precision 0.622–0.778.
  For reference only: one earlier run on the same 38 photos with another redactor that
  blurred little (damage-v3, 2026-12-16, before ADR-137) scored recall 0.510, precision
  0.746. Another redactor, another day and one run: not a measured cause.
- **P4b, a plate-model box capped at 0.059 of the photo:** recall 0.429–0.480 (median
  0.449), every run above P1's best; precision 0.694–0.754. **0 plates sent sharp** on the
  plate test split, but the cap only changes the outcome for the 41 test plates larger
  than 5.9% of the photo, none of them in a photo with a second plate (see ADR-160's
  risks). Cost: 91 of 882 plate photos held, not 75 (a plate larger than 5.9% of the photo
  no longer vouches), and 36 of 163 damage close-ups sent, not 40.
- **P4a, capped at 0.139:** recall 0.327–0.367, overlapping P1's range. 0 plates sharp.
- **P2a, P2b (higher blur thresholds), P3 (boxes blurred one by one) and P6 (P2a+P3+P4a):**
  recall up to 0.500, but each **sent 1 to 3 plates sharp** on the test split: red-line
  failures.
- **"No blur" (pattern 5):** not measured. No photo has zero candidates at every threshold,
  and no unblurred photo was sent.

P4b beats P1 on recall without a plate sent sharp, so [ADR-160](../docs/adr/ADR-160-plate-model-box-size-cap-for-damage-photos.md)
sets out the options with the risks an independent review found (a second way to leak, a
small effective test) and an unmeasured option D (hold a photo with an above-cap box). The
owner chose B with conditions (2026-12-17): it is built and re-measured in its own pull
request. The redactor is not changed here, and the numbers above are P4b's as measured, not
the final variant's.
Spent **₹51.08** of the ₹300 cap (1,350 model calls, 0 errors, 0 holds by the gateway).
B as built (V1, ADR-160's condition (d)) was then measured the same way: recall 0.447–0.494
against P1's 0.306–0.376 on the same photos, with 2 of the 38 photos now held; ₹6.77 more,
₹57.85 in all ([below](#adr-160-condition-d-b-as-built-measured-with-the-real-model)).

## Why

On 163 labelled damage close-ups the redactor of ADR-137 blurs a median 51% of each photo
and covers 68% of the labelled damage pixels (W287, measured on the small-plates branch). Almost
all of it comes from low-score boxes of the two plate models (blurred from LPD-YuNet 0.1 and
YOLOv9-t 0.05). How much that costs the damage judgment had not been measured with the model.

## What was compared

Every pattern is a set of experiment parameters, set in the experiment's own process on the
redactor's modules (`applied` in the script); no app code was changed. Everything else is
the app's image path: `app.imaging.redact` (decode, detect, pad and blur, scale, a new JPEG
without Exif), then `app.damage._assess` through the LLM gateway (purpose `damage`), the
code path of [damage-public.md](damage-public.md).

| Pattern | What changes against P1 |
|---|---|
| P1 | Nothing: ADR-137 and the text-row pass of PR #102, as on that branch |
| P2a | Plate-model boxes blurred from LPD 0.3 / YOLO 0.2 (not 0.1 / 0.05) |
| P2b | From LPD 0.5 / YOLO 0.4 |
| P3 | Overlapping boxes blurred one by one, each with its own radius, not merged into their bounding box |
| P4a | A plate-model box larger than 0.139 of the photo is dropped (from blur and from vouching): the 99th percentile of labelled plate sizes on the plate set's **valid** split |
| P4b | The same at 0.059, the 95th percentile |
| P6 | P2a, P3 and P4a together |
| 5 ("no blur") | Not sent. No unblurred photo went to the model. Its upper bound was to be read on photos where no detector finds any candidate at any threshold; there are **none** among the 157 photos, so it is not measured |

The thresholds of P2 and the caps of P4 were fixed before any model call; the caps come
from the valid split's labelled plates (1,840 plates: median 0.0226 of the photo, 90th percentile 0.0519, 95th 0.0585, 99th 0.1384, largest 0.7776), not from the test split or
the damage photos. The cap applies through the app's own `MODEL_BOX_MAX_AREA_SHARE`
(0.25 today), so a box above it neither is blurred nor vouches for a plate.

### Which photos were sent

- **Damage photos:** the `test` and `valid` splits of Roboflow's "Car Damages Kaggle v1"
  (CC BY 4.0), 163 photos, less the 6 the data generator used for our fixtures: 157, as in
  [damage-public.md](damage-public.md).
- **Release:** a photo was sent only if P1 releases it under ADR-118's evaluation rule
  (sent as the app sends it, or held only because no plate was found), and only if the
  pattern releases it too. A photo the app holds as uncertain was never sent, under any
  pattern. That leaves the **same 38 photos for every pattern** (35 that the app
  sends as it is, 3 held only for no plate).
- Patterns P2, P4 and P6 would release more photos under ADR-118's rule (photos whose only
  boxes were the low-score ones they no longer blur). Those were counted and **not sent**:
  a photo judged plate-free by a weaker detector is the risk this experiment measures, so
  it was not taken with public photos that show real plates.
- So the damage scores say what the blur does to the photos the app sends today. They do
  not say how the model would judge the 115 photos every pattern holds as uncertain.

### Metrics

- **Damage judgment:** `scripts.eval_damage_public.metrics` unchanged: image-level micro
  precision and recall over five types (scratch, dent, broken, missing, crack), ADR-128
  mapping (`deformation` counts as dent). Each pattern ran **5 times** on the same photos;
  P1's 5 runs give the run-to-run range the others are compared with.
- **Blur:** the share of labelled damage pixels inside the blurred areas, and the share of
  each photo blurred (ADR-057 padding; merged unless the pattern blurs one by one).
- **Plates sent sharp:** `scripts.eval_plate_real` (no model) on the plate set's `test`
  split, 882 photos and 902 labelled plates, under each pattern. A plate in a sent photo
  that `harness.image_blur.is_blurred` does not find blurred is sent sharp: **a red-line-1
  failure of that pattern**.

## Results

### Damage judgment and plates, per pattern

Damage: the same 38 photos for every pattern, 5 runs each, none held. Recall and precision
are micro over five types (98 labelled types on these photos). Blur: on the same 38 photos.
Plates: the plate test split, 882 photos, 902 plates, no model.

| Pattern | Recall, 5 runs | Median | Precision, 5 runs | F1 median | Damage pixels blurred | Photo blurred, median | Plates sent sharp | Plates missed | Plate photos held |
|---|---|---|---|---|---|---|---|---|---|
| P1 | 0.286–0.357 | 0.306 | 0.622–0.778 | 0.429 | 0.446 | 0.329 | 0 | 10 | 75 |
| P2a | 0.429–0.480 | 0.459 | 0.694–0.737 | 0.562 | 0.240 | 0.065 | **2: red-line failure** | 18 | 75 |
| P2b | 0.439–0.500 | 0.490 | 0.729–0.778 | 0.593 | 0.217 | 0.058 | **3: red-line failure** | 25 | 75 |
| P3 | 0.347–0.378 | 0.347 | 0.667–0.755 | 0.472 | 0.407 | 0.303 | **1: red-line failure** | 10 | 75 |
| P4a | 0.327–0.367 | 0.357 | 0.681–0.745 | 0.476 | 0.430 | 0.230 | 0 | 12 | 79 |
| P4b | 0.429–0.480 | 0.449 | 0.694–0.754 | 0.557 | 0.267 | 0.075 | 0 | 16 | 91 |
| P6 | 0.449–0.500 | 0.459 | 0.738–0.759 | 0.566 | 0.222 | 0.054 | **3: red-line failure** | 19 | 79 |
| Reference: damage-v3 run, redactor before ADR-137, same 38 photos, 1 run | 0.510 | — | 0.746 | 0.606 | — | — | — | — | — |

The reference is computed from [damage-public/damage-v3/results.json](damage-public/damage-v3/results.json)
restricted to the same 38 photos, with no model call. That redactor (the shape detector of
ADR-056 and the face detector) blurred little: on all 163 photos the shape detector covers
1.1% of the labelled damage and the face detector 2.2% (W287's split by detector, on the
small-plates branch). It is not a "no blur" run, and it ran on another day.

On the 35 of the 38 photos the app sends as it is (the other 3 are held only because no
plate was found), the recall ranges are P1 0.270–0.337, P4b 0.427–0.472, P4a 0.303–0.348.

Recall by type, median of 5 runs (support on these photos: scratch 19, dent 28, broken 31,
missing 19, crack 1):

| Pattern | scratch | dent | broken | missing | crack |
|---|---|---|---|---|---|
| P1 | 0.526 | 0.393 | 0.258 | 0.105 | 0.000 |
| P2a | 0.684 | 0.643 | 0.323 | 0.158 | 0.000 |
| P2b | 0.789 | 0.679 | 0.290 | 0.158 | 0.000 |
| P3 | 0.579 | 0.464 | 0.290 | 0.053 | 0.000 |
| P4a | 0.579 | 0.429 | 0.226 | 0.105 | 1.000 |
| P4b | 0.684 | 0.643 | 0.323 | 0.158 | 0.000 |
| P6 | 0.737 | 0.643 | 0.323 | 0.158 | 0.000 |

Dent and scratch gain most. Missing parts and cracks are too few to read.

### Blur and holds on all damage photos (no model)

On all 163 photos (P1 reproduces W287: 0.6842 of the damage pixels under blur), and what
the app as it is would do with them (strict release).

| Pattern | Damage pixels blurred | Photo blurred, median | Sent | Held, uncertain | Held, no plate | Released under ADR-118 (of 157) | Of those, not in P1's set (counted, not sent) |
|---|---|---|---|---|---|---|---|
| P1 | 0.6842 | 0.5066 | 40 | 120 | 3 | 42 | 0 |
| P2a | 0.2202 | 0.0489 | 40 | 85 | 38 | 76 | 34 |
| P2b | 0.1025 | 0.0271 | 40 | 60 | 63 | 100 | 58 |
| P3 | 0.6247 | 0.4503 | 40 | 120 | 3 | 42 | 0 |
| P4a | 0.5180 | 0.2968 | 38 | 117 | 8 | 45 | 5 |
| P4b | 0.1889 | 0.0483 | 36 | 91 | 36 | 71 | 33 |
| P6 | 0.1571 | 0.0322 | 38 | 75 | 50 | 85 | 43 |

- Lower thresholds and the caps turn "held, uncertain" into "held, no plate": the low-score
  boxes that made a photo uncertain are gone. The app holds both.
- The caps also hold photos the app sends today (P4b: 4 of the 40 damage close-ups, 16 of
  the plate test photos): the only vouching box was larger than the cap.

### Why P3 sends a plate sharp

Merging overlapping boxes blurs the whole bounding box with the largest box's radius.
Blurred one by one, each box keeps its own smaller radius, so a plate covered by small
boxes is blurred less. P3 hides a little less damage (0.407 against 0.446 on the 38 photos)
and leaks one plate.

### Run-to-run variation

P1's 5 runs on the same images range over 0.071 in recall (28 to 35 of 98 types found) and
0.156 in precision. A pattern is read as better than P1 only when all 5 of its runs are
above P1's best run: P2a, P2b, P4b and P6 are; P3 and P4a are not.

## Cost

| | Calls | Rupees |
|---|---|---|
| Pilot, P1, 20 photos (repeat 0, not scored) | 20 | 0.76 |
| 7 patterns x 5 repeats x 38 photos | 1,330 | 50.31 |
| **Total, the patterns** | **1,350** | **51.08** |
| ADR-160 B as built (V1), 5 repeats x 36 photos sent | 180 | 6.77 |
| **Total (ledger)** | **1,530** | **57.85** |

Tokens are the provider's counts from the gateway's `llm.usage` records (ADR-108), priced at
gpt-6-luna's rates ($0.10 input, $0.01 cached input, $0.50 output per 1M tokens) and the RBI
rate of docs/business-case.md (₹92.7024 per USD), as in the ADR-001 comparison. ₹0.038 per
photo in the pilot; ₹1.13 to ₹1.81 per run of 38 photos (₹0.030 to ₹0.048 a photo; less
blur, longer answers). The pilot's projection for 5 repeats of every pattern was ₹51, under the
₹300 cap, so no pattern or repeat was cut. No call was refused and no photo was held by the gateway.

## ADR-160 condition (d): B as built, measured with the real model

The owner chose B with conditions. The small-plates session built it on
`task/plate-box-cap` at `971c5a7` (base `task/small-plates-v2` at `52ffd0c`; against
`1e128ff`, where the patterns above were measured, the redactor differs only by the cap and
by comments). This is variant V1: the cap is 0.059, a model box scoring 0.7 or more keeps
the old 0.25 limit and still blurs and vouches, a photo with such a box above 0.25 is held
as uncertain, and a photo whose only candidates were dropped by the cap is held as
uncertain, not "no plate", so `--accept-no-plate` cannot send it (condition (b)).

Same 38 photos, 5 runs, the app's own image path and gateway, from a read-only worktree of
that commit ([JSON](adr160-b-damage-recall.json), counts only). Recall and precision are
scored on the photos every run of B, P1 and P4b assessed: 33, because B holds 2 of the 38 and
3 calls timed out in B's fifth run.

| | Of the 38: sent strictly / released by ADR-118 / held | Recall, 5 runs | Precision, 5 runs |
|---|---|---|---|
| P1 (the redactor today) | 35 / 3 / 0 | 0.306–0.376 | 0.634–0.781 |
| P4b (cap 0.059, as measured above) | 35 / 3 / 0 | 0.435–0.482 | 0.704–0.774 |
| **B as built (V1)** | **34 / 2 / 2** (uncertain) | **0.447–0.494** | **0.731–0.778** |

- **B as built keeps P4b's gain.** Every run of B is above P1's best run, by 0.07 to 0.19.
  B and P4b overlap.
- **2 of the 38 photos are now held** as uncertain, by the two new rules of V1 (the JSON
  does not say which rule held which photo). They are left out of the scores above, as a
  held photo is neither a hit nor a miss in the damage evaluation.
- **Without B's fifth run** (and its 3 timeouts), the common set is 36 photos: B
  0.467–0.511, P1 0.294–0.359, P4b 0.446–0.489. The same order.
- **Cost:** 180 calls, ₹6.77 (3 timeouts, 0 refusals); the ledger stands at ₹57.85 of ₹300.
- **Not measured here:** the plate evaluations of condition (c), which the small-plates
  session runs on the same commit; variant V2 (a high-score box above 0.059 holds the whole
  photo), which that session is comparing offline and which would need these 5 runs again.

## How to reproduce

The runs used a sandbox folder beside the repository: a read-only detached worktree of
`task/small-plates` at `1e128ff`, the script beside it, the owner's key passed to the
process only. From a checkout of that redactor, with the datasets under `data/`:

```bash
uv run python -m scripts.experiments.blur_damage_tradeoff offline
uv run --env-file .env python -m scripts.experiments.blur_damage_tradeoff send --pattern P1 --rep 1
uv run python -m scripts.experiments.blur_damage_tradeoff report
```

`offline` makes no model call (blur, holds, the plate test split under every pattern) and
writes the photo positions to send into `runs/` (outside the repository). `send` refuses to
start when its estimate would cross the ₹300 cap, and its meter refuses any call past it.
The full run was `send` for P1, P2a, P2b, P3, P4a, P4b, P6, repeats 1 to 5, interleaved by
repeat, after a 20-photo pilot (repeat 0, not scored). `report` writes the JSON beside this
file. Outputs hold counts, codes and positions in the sorted photo list only: no file
name, box, pixel, plate text or model text.

For condition (d), `send --pattern P1 --rep 1` to `--rep 5` ran from a worktree of the
implementation with its own results folder (the ledger shared, so the cap covers every run),
then:

```bash
uv run python -m scripts.experiments.blur_damage_tradeoff variant-report \
  --variant-out <the implementation's results folder> --label "ADR-160 B, V1" \
  --report evidence/adr160-b-damage-recall.json
```

## What was not measured

- **"No blur" (pattern 5).** No unblurred photo was sent (red line 1 holds in experiments,
  and these public photos show real plates). Its fallback, photos where no detector finds a
  candidate at any threshold, does not exist here: 0 of 157. The damage-v3 reference above is
  the nearest measured point.
- **The 115 photos every pattern holds as uncertain** were never sent, and neither were the
  5 to 58 photos that only P2, P4 or P6 would release under ADR-118's rule. The damage
  scores are for 38 of 157 photos: 35 the app sends as it is and 3 it holds for no plate,
  released here by ADR-118's evaluation rule.
- **Small sample.** 38 photos, 98 labelled types, 5 runs a pattern. The differences between
  P2a, P2b, P4b and P6 are within each other's ranges and are not read as differences.
- **One plate set.** "0 plates sent sharp" is on one test split of non-Indian plates (W175),
  checked once under each pattern; the caps were chosen from label areas on its valid
  split and applied to model-box areas. For the caps, only plates larger than the cap
  matter: 41 test plates above 0.059, each alone in its photo (valid 89 with 1 two-plate
  photo, train 304 with 1). So a two-plate photo where a small plate releases a large one
  was never tested, and 0 of 41 leaves up to about 7% possible (95% upper bound). The
  lighting and held-out plate evaluations and the fixture tests were not run under the
  patterns.
- **Sampling.** The 5 runs repeat the same 38 photos: they measure the model's variation,
  not the error from which photos were drawn.
- **Other caps and thresholds.** A cap between 0.059 and 0.139, or below 0.059, a cap on blur
  only (large boxes still vouching), and other threshold pairs were not measured.
- **Part and severity** are not labelled in the damage set and are not scored.
- **Time.** Redaction time per photo was not measured per pattern; none of the patterns
  adds a model.
- **Code version.** The runs used `task/small-plates` at `1e128ff`. That pull request
  (#100) was replaced by PR #102 (`task/small-plates-v2`, `ad3d387`), whose redactor and
  plate evaluation differ only in comments (ADR-155 renumbered to ADR-157): the code
  measured is the same. Main has neither.
