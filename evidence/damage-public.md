# Damage stage on public labelled photos (W57, W95, W142; ADR-117)

**Status: real results pending the owner's run.** This page will be updated with the
measured numbers once `evidence/damage-public/results.json` and `summary.json` are
committed. Until then, no model-quality number appears here.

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
- **Evaluated outcome (`--accept-no-plate`, ADR-117):** a photo held only because no plate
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

Pending the owner's run: model, date, commit, number of calls, tokens and the cost
estimate will be filled in from `summary.json`.
