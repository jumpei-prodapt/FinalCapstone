# Plate detection and blur on real photos (W55, W56, W145, W150, W174, W199, W287, W288; ADR-129, ADR-137, ADR-155)

**Status: measured on 2026-12-17, offline (no call to a language model).** Outputs:
[plates-real/summary.json](plates-real/summary.json) (after ADR-155, the app's default
today), [plates-real/before-adr155/summary.json](plates-real/before-adr155/summary.json)
(ADR-137 alone, the default before),
[plates-real/tiles-and-text/summary.json](plates-real/tiles-and-text/summary.json) (the
option not chosen), [plates-real/before-adr137/summary.json](plates-real/before-adr137/summary.json)
(the shape detector of ADR-056 alone) and [plates-real/blur-on-damage/](plates-real/blur-on-damage/)
(labelled damage under the blur). Counts and rates only: no image, file name, box or plate
text is committed.

**In short:** on 882 real photos with 902 labelled plates (the test split), the redactor
of ADR-155 sends **no plate sharp**, against **2 plates in 2 photos** with ADR-137 and
21 in 18 photos with the shape detector alone. It holds the same **75 photos (8.5%)** as
ADR-137 and misses **10 plates (1.1%)** against 14. The two plates ADR-137 sent sharp
(under 40 px wide) are now found by a text detector; no plate model sees them. Zero here
is one public, non-Indian set: on the train split's small-plate photos 15 plates are still
not fully blurred (W288). The cost is about 0.14 s more per photo and slightly more of
each photo blurred.

## ADR-155: small rows of text blurred too (test split, 882 photos, 902 plates)

| | ADR-137 (before) | **ADR-155: text rows (after, default)** | Text rows and plate models on tiles (not chosen) |
|---|---|---|---|
| Photos released | 807 | 807 | 807 |
| **Plates sent sharp** | **2** (2 photos) | **0** | **0** |
| Plates missed (< 90% of the box blurred) | 14 (miss rate 0.0155) | 10 (0.0111) | 5 (0.0055) |
| … under 40 px wide (57 plates) | 6 (0.1053) | 3 (0.0526) | 1 (0.0175) |
| … 40 to 79 px (252) | 5 | 4 | 1 |
| Mean coverage of a plate box | 0.9863 | 0.9919 | 0.9967 |
| Photos held | 75 (71 uncertain, 4 no plate) | 75 (73, 2) | 75 (75, 0) |
| Photos with a blur box that touches no labelled plate | 598 | 656 | 689 |
| Blurred share of a sent photo, median / mean / p90 | 0.1091 / 0.1433 / 0.2907 | 0.1110 / 0.1449 / 0.2907 | 0.1156 / 0.1481 / 0.2938 |
| Redaction s a photo, median / p95, quiet (first 150 photos, one at a time) | 0.209 / 0.456 | 0.347 / 0.620 | 0.870 / 1.354 |

The plate models alone on tiles (ADR-155 option (a)) were measured on the same split too:
2 plates still sent sharp, 8 missed; median 0.823 s a photo in an earlier quiet run in
which ADR-137 took 0.266 s. Its summary file was overwritten by the next run and is not
kept.

Commands (no key, no model call; the splits are under `data/plates-vrp/`, git-ignored, see
ADR-129):

    uv run python -m scripts.eval_plate_real                                  # after ADR-155
    uv run python -m scripts.eval_plate_real --plate-detector adr137 \
        --out evidence/plates-real/before-adr155                               # before
    uv run python -m scripts.eval_plate_real --plate-detector tiles-and-text \
        --out evidence/plates-real/tiles-and-text                              # not chosen
    uv run python -m scripts.eval_plate_real --plate-detector VARIANT --limit 150 --out DIR  # timing

The full runs went two at a time on the development laptop (Apple silicon, 8 cores), so
their own `redact_seconds` are inflated; the timing row above is the quiet run of the first
150 photos, one variant after another, face detector and re-encode included.

**What changed (ADR-155).** A text detector (PP-OCRv3, English, from OpenCV Zoo,
Apache-2.0) runs on the whole photo at 1024 px; each row of text at most 8% of the photo's
width is blurred like a plate box. These boxes never vouch for a plate, so the set of
released photos is ADR-137's. The choice was made on the train and valid splits (grids in
ADR-155); the test split was measured after the options were fixed, and the owner chose
between them on these numbers.

**Labelled damage under the blur** (163 damage close-ups, Car Damages Kaggle v1 test and
valid, CC BY 4.0; `uv run python -m scripts.eval_blur_damage [--plate-detector adr137]`):

| | ADR-137 | ADR-155 |
|---|---|---|
| Blurred share of a photo, median / p90 | 0.5008 / 0.9656 | 0.5066 / 0.9656 |
| Damage pixels inside the blur, all 163 photos | 0.6838 | 0.6842 |
| … the 40 photos the app would send as it is | 0.5501 | 0.5511 |
| Photos with half their damage or more hidden | 115 | 116 |

ADR-155 adds almost nothing here; that ADR-137 already blurs half of each close-up is a
separate finding (W287).

**Other checks after ADR-155:** the 12 fixture photos are all sent with the plate blurred
(`uv run python -m harness.image_blur`: 12 sent, 0 held, 0 missed); lighting variants
(`uv run python -m scripts.eval_plate_lighting`): relit 230 sent blurred, 10 held, 0
sharp; held-out 106, 2, 0 (as with ADR-137).

**Residual (W288).** On the train split's 453 photos with a plate under 40 px, 15 plates
in released photos are not fully blurred (inner 70% of the box; 19 with ADR-137): 10 under
20 px wide, 5 from 24 to 41 px. On valid, 6 (as with ADR-137): plates 6 to 14 px wide, one
73 px plate 90% covered, and a close-up plate larger than a quarter of the photo. Neither
detector was trained on Indian plates.

# Before ADR-155: ADR-137 against the shape detector (2026-12-16)

The rest of this page is the record of ADR-137, as measured on 2026-12-16. Its "after"
numbers are reproduced today by `--plate-detector adr137` (re-run on 2026-12-17 into
`before-adr155/`, the same counts); its output was `plates-real/summary.json` then.

## Before and after (test split, 882 photos, 902 plates)

| | Before (ADR-056 shape detector) | After (ADR-137) |
|---|---|---|
| Photos released | 180 | 807 |
| **Released with a sharp plate** | **18** (10.0% of released) | **2** (0.25% of released) |
| **Plates sent sharp** | **21** (2.3%) | **2** (0.22%) |
| Photos held | 702 (79.6%) | 75 (8.5%) |
| … `image_plate_not_found` | 659 | 4 |
| … `image_detection_uncertain` | 43 | 71 |
| Plates found (≥ 90% of the box blurred) | 186 | 888 |
| **Miss rate** | **0.7938** | **0.0155** |
| Mean coverage of a plate box | 0.2075 | 0.9863 |
| Photos with a box that touches no labelled plate | 39 | 598 |
| Redaction time a photo, median / p95 / max (s) | 0.057 / 0.261 / 0.871 | 0.394 / 0.907 / 1.701 |

Commands (no key, no model call; the test split is under `data/plates-vrp/test`,
git-ignored, see ADR-129):

    uv run python -m scripts.eval_plate_real --plate-detector adr137 \
        --out evidence/plates-real/before-adr155                       # after (6 min 44 s then)
    uv run python -m scripts.eval_plate_real --plate-detector shape \
        --out evidence/plates-real/before-adr137                       # before (1 min 26 s)

The two ran at the same time on the development laptop (Apple silicon, 8 cores), one
photo at a time each; the redaction time includes the face detector and the re-encode.
The "before" numbers are those W174 reported, re-measured after a fix to the script's
coverage count (below); they did not change on this split.

### By condition (plates)

| Condition | Plates | Miss rate before | Miss rate after | Sent sharp before | Sent sharp after |
|---|---|---|---|---|---|
| Dark photo (mean grey < 70) | 100 | 0.9900 | 0.0000 | 4 | 0 |
| Not dark | 802 | 0.7693 | 0.0175 | 17 | 2 |
| Width under 40 px | 57 | 0.8421 | 0.1053 | 6 | 2 |
| Width 40 to 79 px | 252 | 0.7222 | 0.0198 | 6 | 0 |
| Width 80 to 159 px | 569 | 0.8295 | 0.0018 | 7 | 0 |
| Width 160 px and up | 24 | 0.5833 | 0.0833 | 2 | 0 |
| Shape under 2 (two-row, square, or at an angle) | 385 | 0.5481 | 0.0208 | 5 | 2 |
| Shape 2 to 3 | 172 | 0.9535 | 0.0174 | 7 | 0 |
| Shape 3 and up (one-row plates) | 345 | 0.9884 | 0.0087 | 9 | 0 |

## What changed (ADR-137)

The shape detector of ADR-056 still runs and its boxes are still blurred. Two trained
plate detectors run beside it on the photo at 640 px: LPD-YuNet (OpenCV Zoo, Apache-2.0)
and YOLOv9-t (open-image-models, MIT weights). Every model box with a plate's geometry is
blurred (LPD-YuNet from 0.1, YOLOv9-t from 0.05). A photo is released only when a plate
is vouched for: a model box at 0.7 or more, or a shape box that a model box at 0.2 or more
overlaps. Candidates nobody vouches for hold the photo as `image_detection_uncertain`;
that is what stops W174's leak (a sticker taken for a plate no longer releases a photo).

## How the rule was chosen (tuning discipline)

- **Valid split** (1,765 photos, 1,840 plates): every option and threshold was tuned
  here, from detections cached once and scored offline; the grids are in ADR-137. The
  chosen rule through the real redactor: 6 plates sent sharp (before 46), 174 photos held
  (9.9%; before 1,373, 77.8%), miss rate 0.0228 (before 0.7739). Command:
  `uv run python -m scripts.eval_plate_real --dataset data/plates-vrp/valid`.
- **Train split** (6,176 photos, 6,413 plates): the chosen rule checked once with the
  production detector, not tuned: 10.7% held, miss rate 0.024, about 25 plates in 23 of
  5,517 released photos not covered (coverage of the inner box, not the edge-energy
  measure; scratch check, 2026-12-16).
- **Test split**: measured once, after the owner's decision (table above).

The downloads: `train.zip` (sha256 `d44bf42f…db14`) and `valid.zip` (`2ec44d2f…0fe0c01`)
from the same Hugging Face revision a51194c as the test split.

## The residual (W199)

Both plates left sharp are under 40 px wide; neither detector reports anything there. By
eye, locally: one (23 x 13 px, the second labelled plate of its photo) is not readable;
the other (34 x 44 px, a red two-row plate, light characters on red) is partly readable
when enlarged. Nothing in the system catches them today. The miss rate rises for small
plates (0.105 under 40 px) and both detectors were trained on dark-on-light plates.

## Costs

- **Holds** fall from 79.6% to 8.5% of photos: most photos with a plate in view now reach
  the damage stage (W150). Close-ups with no plate in view are still held (`image_plate_not_found`,
  or `image_detection_uncertain` when a model sees something it cannot vouch for).
- **More is blurred.** 598 photos now have a box away from any labelled plate (39
  before): low-score model boxes on lamps, grilles and badges. On valid the blurred share
  of a released photo rose from a median of 0.058 to 0.088 (p90 0.20): some damage near
  such regions is hidden from the model (W201).
- **Latency** rises from a median of 0.057 s to 0.394 s a photo (p95 0.907 s). A 30-photo
  claim takes about 12 s of redaction on one core (W201).

## Other checks

- The 12 fixture photos (the demo's): all sent, every plate blurred
  (`uv run python -m harness.image_blur`: 12 sent, 0 held, 0 missed).
- Lighting variants (`uv run python -m scripts.eval_plate_lighting`): relit 230 sent
  blurred, 10 held, 0 sharp (before 235, 5, 0); held-out 106, 2, 0 (before 107, 1, 0).
- A drawn photo where the shape detector takes a sticker for the plate and misses a long
  one-row plate: before, sent with the plate sharp; after, held
  (`tests/unit/test_plate_release_rule.py`).
- **Script fix:** `coverage()` in `scripts/eval_plate_real.py` cut its buffer when a blur
  area lay on the plate's rows but left of it (a slice stop below 0 counts from the end),
  so some fully blurred plates read as partly covered. It changed found counts only, never
  the sent-sharp count (that uses the edge-energy measure). Fixed, with a regression test.

## What is not measured

- **Indian plates** (W175): neither model was trained on them; the set is not Indian.
- **Possible overlap with YOLOv9-t's training data** (W200): its training set is not
  published and may include this public Roboflow set, so the "after" numbers may be
  optimistic. LPD-YuNet was trained on Chinese plates (no overlap).
- **Readability after blur**: the edge-energy measure, not a reader (W56).
- **Unlabelled plates**, **night, angle and two-wheelers** as labelled conditions (W178).
- **Faces:** the face detector ran (as in the app) but faces are not labelled here.
