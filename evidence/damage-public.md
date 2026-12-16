# Damage stage on public labelled photos (W57, W95, W142; ADR-118, ADR-128)

**Status: measured on 2026-12-15.** The owner ran the real model; the outputs are
[damage-public/results.json](damage-public/results.json) (one row per photo) and
[damage-public/summary.json](damage-public/summary.json). Every number below is read from
them, or computed from `results.json` where marked.

**Update 2026-12-16 (ADR-128, accepted by the owner):** the low recall has two causes, a mapping and a
prompt; see [Recall diagnosis and damage-v3](#recall-diagnosis-and-damage-v3-adr-128). Under
the new mapping the damage-v2 run scores recall 0.4354 and F1 0.5626 (an evaluation change,
not a better model), below the baseline's 0.5734. With prompt damage-v3 (owner's run,
2026-12-16) it scores **precision 0.7887, recall 0.5359, F1 0.6382**, above the baseline, at
Rs 0.0514 a photo.

**In short (damage-v2 run, ADR-118 mapping):** when the model names a damage type it is
usually right (micro precision 0.81). It names fewer than half the types the dataset labels (micro recall 0.30), so its F1
(0.44) is below a naive "always dent and scratch" answer (0.57). Almost every damaged photo
gets some damage (149 of 152). The app as it is holds 155 of the 157 photos before the
model sees them, because they show no number plate (W150).

## What is measured

- **Photos:** the `test` (41) and `valid` (122) splits of Roboflow's "Car Damages Kaggle
  v1" (CC BY 4.0, <https://universe.roboflow.com/ai-proyect/car-damages-kaggle>). The 6
  valid photos the data generator used for our fixtures (`scripts/datagen/photos.py`) are
  left out, which leaves 157.
- **Path:** the app's own code for one photo. `app.imaging.redact` (default detectors,
  Exif removed, plates and faces blurred), then `app.damage._assess`: the gateway call
  with purpose `damage`, prompt `damage-v2`, model gpt-6-luna, and the reply read into the
  stage's vocabulary. The script has no prompt of its own and calls OpenAI only through the gateway.
- **Strict outcome:** for every photo, whether the app as it is would send it or hold it,
  and why.
- **Evaluated outcome (`--accept-no-plate`, ADR-118):** a photo held only because no plate
  was found is still sent, for this evaluation only. Everything else in `redact` stays the
  same, and an uncertain or failed detection stays held.
- **Ground truth:** the set of damage types in an image's COCO annotations.

  | Dataset class | Stage type |
  |---|---|
  | Scratch | scratch |
  | Dent | dent |
  | Broken part | broken |
  | Missing part | missing |
  | Cracked | crack |
  | Paint chip, Corrosion, Flaking | other (scored apart) |

- **Metrics:** image-level, multi-label precision and recall for each type, a micro
  average over the five mapped types, `other` apart, and an any-damage detection rate. A
  photo held by the redactor or the gateway is counted under `held` with its reason code.
  It is neither a hit nor a miss.

## What is not measured

- **Part and severity:** the dataset labels neither.
- **`deformation`:** under ADR-118 it was counted and not scored. Under ADR-128 it is
  scored as Dent (the dataset's Dent regions include whole crumpled panels); every summary
  keeps both scores.
- **Indian conditions:** the photos are not from Indian roads or Indian vehicles.
- **Label quality:** the dataset's own labels have not been checked.

## Measured so far (no model call)

Strict hold rate of the redactor on the 157 photos, measured 2026-12-15 with
`--fake --accept-no-plate`. These numbers do not depend on the model:

| Strict outcome | Photos |
|---|---|
| sent (plate found) | 2 |
| held `image_plate_not_found` | 150 |
| held `image_detection_uncertain` | 5 |

A claimant's damage close-up with no plate in view is therefore held in the app today and
goes to a person.

**Naive baseline:** the `--fake` stand-in answers "dent, scratch" for every photo. On the
152 photos that were sent it scores micro precision 0.6809 and recall 0.4952 over the five
mapped types (207 TP, 97 FP, 211 FN). The model has to beat this to show it reads the
photo.

## How to reproduce

```bash
uv run --env-file .env python -m scripts.eval_damage_public --accept-no-plate
uv run python -m scripts.eval_damage_public --rescore evidence/damage-public/results.json
```

The first writes to `evidence/damage-public/<prompt version>/` (the damage-v2 run below is
in `evidence/damage-public/` itself). The second re-scores an earlier run with no model
call and writes `rescored.json` beside it.

Options: `--fake` uses the stand-in model (no key, no network), `--limit N`,
`--concurrency N` (default 4), `--dataset PATH` and `--out PATH`. Without `--fake` the
script refuses to start unless `OPENAI_API_KEY` is set.

## Results

Run: model gpt-6-luna, prompt `damage-v2`, 2026-12-15, `--accept-no-plate`, real mode. The
summary records commit 53a2e75, a branch in the owner's checkout whose
`scripts/eval_damage_public.py` is the same file as on main.

| | Photos |
|---|---|
| In the splits | 163 |
| Left out as fixture sources | 6 |
| Evaluated | 157 |
| Sent to the model (calls) | 152 |
| Held by the redactor, `image_detection_uncertain` | 5 |
| Held by the gateway | 0 |

### Damage types (image level, 152 photos sent)

| Type | Support | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|---|
| scratch | 93 | 66 | 21 | 27 | 0.7586 | 0.7097 |
| dent | 114 | 21 | 0 | 93 | 1.0000 | 0.1842 |
| broken | 122 | 29 | 0 | 93 | 1.0000 | 0.2377 |
| missing | 80 | 6 | 5 | 74 | 0.5455 | 0.0750 |
| crack | 9 | 3 | 4 | 6 | 0.4286 | 0.3333 |
| **micro, five types** | 418 | 125 | 30 | 293 | **0.8065** | **0.2990** |
| other (apart) | 77 | 0 | 0 | 77 | — | 0.0000 |

Micro F1 0.4363. Any damage: 149 of 152 photos labelled damaged got at least one damage
type (0.9803). The naive baseline (`--fake`, "dent, scratch" for every photo, same 152
photos) scored micro precision 0.6809, recall 0.4952 and F1 0.5734.

### What the numbers mean (computed from `results.json`)

- **Few types per photo.** The dataset labels 3.26 types per photo on average (every
  annotated region counts), and the model names 1.57. Precision is high and recall is low.
- **Dents come back as `deformation`.** The model named `deformation` on 84 photos, and 67
  of those are labelled Dent. Read as dent, dent precision would be 0.8211 and recall 0.6842
  (78 TP, 17 FP, 36 FN). The five-type micro scores would be precision 0.7948, recall 0.4354
  and F1 0.5626. That is a sensitivity reading, not the approved mapping (ADR-118), so the
  headline stays as measured. It suggests a vocabulary or prompt fix: dent and deformation
  overlap.
- **`other` is never answered.** Paint chip, corrosion and flaking (77 photos) are never
  reported, as `other` or anything else.
- **Missing parts are hardly seen** (recall 0.075). "Missing part" in these labels covers
  small pieces such as trim or lamp covers.
- **The plate-found subset is too small to read:** 2 photos, 3 of 3 types right.

### Calls, tokens and cost (from the gateway's `llm.usage` records)

152 calls answered, 0 retries. 135,280 input tokens (0 cached) and 91,863 output tokens,
which is 890 input and 604 output per photo. At business case 4.1 prices the run cost
**Rs 5.51**, Rs 0.0363 per photo. The load test measured Rs 0.0231 per damage call on the fixture photos
(890 in, 319 out): input matches, and output here is about twice that. The business case now uses this run's figure (section 4.2). Wall time
was not recorded.

### Limits of this measurement

- Public photos, not Indian claim photos. The labels are dense segmentation labels made for
  object detection, so a model that names the main damage is penalised for every small
  region it leaves out.
- One run, no repeat: variance between runs is not measured.
- Part, severity and `deformation` are not scored (no labels).
- The photos were sent only because ADR-118 allows plate-less photos for this evaluation.
  The app sends 2 of the 157.

## Recall diagnosis and damage-v3 (ADR-128)

Decided on 2026-12-16 from the dataset's class list and the **train** split's annotations,
which the evaluation never uses; no evaluated photo was looked at to choose the change.

### Why recall was 0.30

1. **Vocabulary against labels (evaluation mapping).** The stage has `dent` and
   `deformation`; the dataset has only Dent. In train, 375 Dent regions cover more than 5%
   of the photo and 46 more than 15%: whole crumpled doors and quarter panels, which our
   vocabulary calls `deformation`. ADR-118 left `deformation` unscored, so each such answer
   was a missed dent.
2. **The prompt (product).** damage-v2 asks for "each damaged part" with one type and
   defines no type. The labels mark every region: 3.45 classes and 11.3 regions a photo in
   train. The model named 1.57 types a photo. Missing parts in the labels are mostly small
   pieces (median region 1% of the photo), and paint chips, flaking and corrosion (scored as
   `other`) were never answered.

The evaluation script's class mapping (Scratch, Dent, Broken part, Missing part, Cracked)
was checked and is not a cause.

### The damage-v2 run re-scored (no model call)

`uv run python -m scripts.eval_damage_public --rescore evidence/damage-public/results.json`
writes [damage-public/rescored.json](damage-public/rescored.json). Same 152 photos, same
answers; only the mapping differs.

| Micro, five types | Precision | Recall | F1 |
|---|---|---|---|
| ADR-118 mapping (before) | 0.8065 | 0.2990 | 0.4363 |
| ADR-128 mapping (deformation as Dent) | 0.7948 | 0.4354 | 0.5626 |
| Naive baseline (dent and scratch on every photo) | 0.6809 | 0.4952 | 0.5734 |

Per type, ADR-128 mapping (support, TP, FP, FN, precision, recall):

| Type | Support | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|---|
| scratch | 93 | 66 | 21 | 27 | 0.7586 | 0.7097 |
| dent | 114 | 78 | 17 | 36 | 0.8211 | 0.6842 |
| broken | 122 | 29 | 0 | 93 | 1.0000 | 0.2377 |
| missing | 80 | 6 | 5 | 74 | 0.5455 | 0.0750 |
| crack | 9 | 3 | 4 | 6 | 0.4286 | 0.3333 |
| other (apart) | 77 | 0 | 0 | 77 | — | 0.0000 |

Only dent changes between the two mappings (ADR-118: 21 TP, 0 FP, 93 FN, recall 0.1842).
This is an evaluation change: the model's answers are the same.

### damage-v3 (product change), measured on 2026-12-16

`app/damage.py`, prompt `damage-v3`: each damage type is defined in the prompt, and the
model is asked for every distinct damage, one entry per damaged part and type. The
vocabulary, the reply schema, the plate and injection lines and the gateway path do not
change.

Run: the owner ran

```bash
uv run --env-file .env python -m scripts.eval_damage_public --accept-no-plate --dataset "<Car Damages Kaggle folder>"
```

on 2026-12-16 (model gpt-6-luna, real mode, commit 483e80b, `--accept-no-plate`). Outputs:
[damage-public/damage-v3/results.json](damage-public/damage-v3/results.json) and
[damage-public/damage-v3/summary.json](damage-public/damage-v3/summary.json). The same 157
photos: 152 sent, 5 held by the redactor (`image_detection_uncertain`), 0 held by the
gateway; strict app path unchanged (2 sent, 150 `image_plate_not_found`, 5 uncertain).

**Before, after and baseline** (micro over scratch, dent, broken, missing, crack; same 152
photos):

| | Precision | Recall | F1 |
|---|---|---|---|
| damage-v2, ADR-118 mapping (the 2026-12-15 headline) | 0.8065 | 0.2990 | 0.4363 |
| damage-v2, ADR-128 mapping (re-scored, no model call) | 0.7948 | 0.4354 | 0.5626 |
| **damage-v3, ADR-128 mapping** | **0.7887** | **0.5359** | **0.6382** |
| damage-v3, ADR-118 mapping | 0.7788 | 0.3876 | 0.5176 |
| Naive baseline (dent and scratch on every photo) | 0.6809 | 0.4952 | 0.5734 |

From damage-v2 to damage-v3 under the same mapping, recall rises 0.10 and F1 0.076, with
precision 0.006 lower. damage-v3 now beats the photo-blind baseline on F1 (0.6382 against
0.5734) and on precision, and its recall is 0.04 higher.

**Per type, damage-v3, ADR-128 mapping:**

| Type | Support | TP | FP | FN | Precision | Recall | damage-v2 recall |
|---|---|---|---|---|---|---|---|
| scratch | 93 | 76 | 34 | 17 | 0.6909 | 0.8172 | 0.7097 |
| dent | 114 | 84 | 15 | 30 | 0.8485 | 0.7368 | 0.6842 |
| broken | 122 | 50 | 1 | 72 | 0.9804 | 0.4098 | 0.2377 |
| missing | 80 | 12 | 7 | 68 | 0.6316 | 0.1500 | 0.0750 |
| crack | 9 | 2 | 3 | 7 | 0.4000 | 0.2222 | 0.3333 |
| other (apart) | 77 | 2 | 1 | 75 | 0.6667 | 0.0260 | 0.0000 |

Any damage: 150 of 152 damaged photos got at least one type (0.9868). The model named
1.92 types a photo (1.57 with damage-v2; computed from the two `results.json` files); it
named `deformation` on 81 photos.

**Reading it:** the gain is mostly broken (+0.17 recall), scratch (+0.11) and dent (+0.05),
the types the prompt now asks to list beside the main damage. Scratch precision fell
(0.7586 to 0.6909): more scratches named, some unlabelled. Missing parts and paint damage
(`other`) are still rarely named. Crack has 9 labels, too few to read. One run only: the
variance between runs is not measured, and the gain over the baseline (0.065 F1) is of a
size a repeat could move (W177).

**Calls, tokens and cost:** 152 calls answered, 0 retries. 160,360 input tokens (0 cached)
and 136,484 output tokens: 1,055 input and 898 output a photo (damage-v2: 890 and 604).
**Rs 7.81** for the run, **Rs 0.0514 a photo** (damage-v2: Rs 0.0363), at business case 4.1
prices. The business case now uses this figure: ₹0.2130 a claim (was ₹0.1978), ₹3.11 lakh a
year (section 4.2). Wall time was not recorded.

**Adoption (ADR-128):** the owner's condition was that damage-v3 stays only if it beats
damage-v2's 0.5626 F1 under the new mapping and does not raise holds. It scores 0.6382 with
the same 5 holds (all from the redactor, none from the gateway), so damage-v3 stays.
