# Damage stage on public labelled photos (W57, W95, W142; ADR-118)

**Status: measured on 2026-12-15.** The owner ran the real model; the outputs are
[damage-public/results.json](damage-public/results.json) (one row per photo) and
[damage-public/summary.json](damage-public/summary.json). Every number below is read from
them, or computed from `results.json` where marked.

**In short:** when the model names a damage type it is usually right (micro precision
0.81). It names fewer than half the types the dataset labels (micro recall 0.30), so its F1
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
- **`deformation`:** the stage can name it but no dataset label matches it, so it is
  counted and not scored.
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
```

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
