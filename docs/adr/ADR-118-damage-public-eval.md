---
id: ADR-118
title: Measure the damage stage on Roboflow's labelled photos, sending plate-less photos for the evaluation only
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
date: 2026-12-15
sources:
  - https://universe.roboflow.com/ai-proyect/car-damages-kaggle (CC BY 4.0, checked 2026-12-15)
  - "command: uv run python -m scripts.eval_damage_public --fake --accept-no-plate (prints the strict hold counts; no key, no network)"
revisit_when: The redactor stops holding photos without a plate, or a labelled set with plates visible is available
approved_in: owner in the damage-public-eval session chat, 2026-12-15 ("B（--accept-no-plate、種類の対応表を含む）を承認する")
---

## Context

The damage stage had no quality measurement (W57, W95), and the public Roboflow set was
barely used (W142). Its `test` and `valid` splits have 163 photos with damage classes, and
6 of them were the source photos for our fixtures, which leaves 157. Run locally through the app's own
redactor (no model call), 150 of the 157 are held as `image_plate_not_found` and 5 as
`image_detection_uncertain`: they are damage close-ups without a plate, and the redactor
never reads "no plate found" as safe (ADR-047). A strict run would send 2 photos.
Two things need deciding: what photos the evaluation sends, and how the dataset's classes
map onto our damage types.

## Options

1. **Strict only.** Report the hold rate and nothing else. It needs no exception to red
   line 1, but it says nothing about damage quality.
2. **Both (recommended).** Each photo goes through the strict path first, which records
   the app's real outcome. For the evaluation only (`--accept-no-plate`), a photo whose
   one problem is "no plate found" is still sent. A script-local wrapper turns the plate
   detector's "ok, no boxes" into a 1-pixel corner box, so `app.imaging.redact` runs
   unchanged: Exif is removed and faces and any plate found are blurred. An uncertain or
   failed detection stays held. The app code does not change. The photos are a public
   CC BY dataset, not claimant data.
3. **Evaluate on our fixtures only.** Those are 3 claims and a handful of photos, too few
   to measure anything.

Mapping: Scratch→scratch, Dent→dent, Broken part→broken, Missing part→missing,
Cracked→crack. Paint chip, Corrosion and Flaking map to other, scored apart from the micro
average. The model's `deformation` has no label to match, so it is counted and not scored.
Part and severity are not labelled, so they are not scored.

## Decision

Option 2 with the mapping above, approved by the owner on 2026-12-15. A strict run alone would send 2 of 157 photos and measure nothing about damage quality. Running both keeps the app's real hold rate measured, and it lets the model's damage types be scored on public CC BY photos that hold no claimant data.

## Consequences

The evaluation measures the model's damage types on 152 photos and the redactor's hold
rate on 157. It does not measure part, severity or Indian road photos, and the dataset's
own labels are unverified. The hold rate exposes a product gap: a claimant's close-up
without a plate is held, so a person has to look at it.

- Amended by ADR-128 (owner, 2026-12-16): `deformation` is scored as the dataset's Dent and
  the prompt damage-v3 asks for every distinct damage; ADR-118's scores stay beside the new
  ones.
