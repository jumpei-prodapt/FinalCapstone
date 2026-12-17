---
id: ADR-157
title: Small rows of text a text detector finds (PP-OCRv3) are blurred too, so small plates no plate model sees are not sent sharp; they never release a photo
importance: high
criteria: [red_line_control, presented_claim, external_commitment]
decided_by: human
status: accepted
date: 2026-12-17
approved_in: Owner in chat in the small-plates session on 2026-12-17. Asked whether to adopt plate models on tiles, the owner chose "文字検出も試す" (try a text detector too, including downloading it); asked to choose between text detection alone and text detection with tiles, the owner chose "① 文字検出のみ" (text detection alone). The agent had recommended text with tiles, for fewer misses. First recorded as ADR-155 (commit 75e8f51); renumbered ADR-157 by the PM on 2026-12-17 because ADR-155 belongs to another branch; the decision is unchanged.
sources:
  - docs/adr/ADR-137-plate-release-rule-second-detector.md (the release rule; every candidate blurred)
  - docs/adr/ADR-047-image-redaction.md (zero detections is never proof of safety)
  - docs/adr/ADR-129-real-plate-evaluation-set.md (train and valid splits for tuning, the test split measured after the choice)
  - https://huggingface.co/opencv/text_detection_ppocr (OpenCV Zoo, revision c299e81; LICENSE Apache-2.0, PaddlePaddle Authors; README names the source en_PP-OCRv3_det; text_detection_en_ppocrv3_2023may.onnx 2,423,490 bytes, sha256 03f550c6…366587; checked 2026-12-17)
  - "command: uv run python -m scripts.eval_plate_real (after), --plate-detector adr137 --out evidence/plates-real/before-adr157 (before), --plate-detector tiles-and-text --out evidence/plates-real/tiles-and-text (the option not chosen); evidence/plates-real.md"
  - "command: uv run python -m scripts.eval_blur_damage [--plate-detector adr137 | tiles-and-text] (labelled damage under the blur, 163 close-ups)"
  - "command: scratch spike over the train split's 453 photos with a plate under 40 px and the whole valid split, detections cached once and the passes scored offline (inner 70% of each labelled box covered, as in ADR-137); grids below (2026-12-16 and 2026-12-17)"
revisit_when: Any photo is found sent with a readable plate; an Indian plate set is measured (W175); latency becomes a burden (then tiles are the measured alternative, W201); damage hidden by the blur is measured with the damage model (W287)
---

## Context

W199: after ADR-137 the redactor still sent 2 of 902 test plates sharp, both under 40 px
wide. Measured on 2026-12-16 with the plate models on tiles at up to 3.5 times the
scale: neither LPD-YuNet nor YOLOv9-t finds either plate (one is a red two-row plate with
light characters). The earlier "hits" were boxes hundreds of pixels wide that only
overlapped the plate. So no plate detector closes W199; a different signal is needed.
This decides what the redactor blurs (red line 1), so it is high importance.

## Options

Train split: the 453 photos with a labelled plate under 40 px (566 such plates; "sharp" is
a labelled plate in a released photo whose inner 70% is not blurred). Valid split: all
1,765 photos, for the cost ("blurred" is the mean share of a released photo that is
blurred). Every option only adds blurred boxes at most 8% of the photo's width (plates
under 40 px on the set's usual 472 px photos); none of them vouches for a plate, so the
set of released photos does not change. Before (ADR-137): **train 19 sharp, valid 6
sharp, valid blurred 0.1453.** Valid's 6 are plates 6 to 14 px wide, a 73 px plate 90%
covered, and a close-up plate larger than a quarter of the photo: no option here moves
them.

**(a) Both plate models again on a 2 x 2 grid of overlapping tiles** (each 62.5% of the
photo, about 1.6 times the scale; floors 0.1 and 0.05 as on the whole photo). Train 13,
valid 6, blurred 0.1484. About 0.55 s more a photo (YOLOv9-t on four tiles is most of it).
LPD-YuNet alone on tiles, or at 1024 or 1280 px on the whole photo: train 18 to 19.

**(b) A text detector: PP-OCRv3 (English, DB) from OpenCV Zoo, at 1024 px on the long
side; every row of text at most 8% of the photo's width is blurred.** Train 15, valid 6,
blurred 0.1472. At 736 px (the model card's size): train 18. Without the width cap: valid
blurred 0.2005 (badges, signs, stickers). Runs in the OpenCV already used, no new
package; Apache-2.0; 2.4 MB.

**(c) (a) and (b) together.** Train 9, valid 6, blurred 0.1502; about 0.6 s more a photo.

**(d) A model-free text-row heuristic (MSER clusters).** On the two W199 plates: misses
the red plate and marks 120 text-like rows in the other photo. Rejected.

**(e) Nothing; W199 stays a recorded residual.**

Then, on the test split (882 photos, 902 plates), measured after the choices were fixed
on train and valid (none of the numbers below changed a parameter):

| | ADR-137 | (a) tiles | (b) text | (c) text + tiles |
|---|---|---|---|---|
| Plates sent sharp | 2 | 2 | **0** | **0** |
| Plates missed (< 90% blurred) | 14 | 8 | 10 | 5 |
| … under 40 px wide (57) | 6 | 3 | 3 | 1 |
| Photos held | 75 | 75 | 75 | 75 |
| Blurred share of a sent photo, mean | 0.1433 | 0.1465 | 0.1449 | 0.1481 |
| Redaction s a photo, median, quiet (first 150 photos) | 0.209 | 0.823 * | 0.347 | 0.870 |

\* From an earlier quiet run of the same 150 photos, in which ADR-137 took 0.266 s; the
other three columns are one run, one variant after another, on the development laptop
(Apple silicon), one photo at a time, face detector and re-encode included.

## Decision

The owner chose **(b)** on 2026-12-17 ("① 文字検出のみ"). The agent had recommended (c)
for its fewer misses on every split (train 9 against 15; test 5 against 10); the owner
weighed that both reach 0 sharp plates on test and that (b) costs 0.14 s a photo against
0.66 s.

`VouchedPlateDetector` (ADR-137) gains a small-plate pass, on by default
(`small_plates=False` turns it off):

- **PP-OCRv3 text detection** on the whole photo at 1024 px on the long side (sides
  rounded to multiples of 32), with the model card's post-processing (binary 0.3,
  polygon 0.5, unclip 2.0). Every row it reports whose bounding box is at most **8% of
  the photo's width** is blurred like any other plate box (ADR-057).
- **These boxes never vouch for a plate.** A photo is released only by ADR-137's rule; the
  pass adds blur and cannot release a photo that rule would hold.
- The model file is committed under `app/imaging/models/` with its licence and pinned
  SHA-256; a missing or different file raises, and the redactor holds the photo
  (`image_detector_failed`).
- The tile pass of (a) stays in the code as an option (`tiles=True`), off, so (c) can be
  re-measured: `uv run python -m scripts.eval_plate_real --plate-detector tiles-and-text`.

The detector contract of ADR-047 and the redactor are unchanged.

## Consequences

- On the test split no labelled plate is sent sharp (2 before), and misses fall from 14
  to 10; holds do not change. Zero on this set is not proof of safety: on the train
  split's small-plate photos 15 plates in released photos are still not fully blurred
  (coverage measure): 10 under 20 px wide, 5 from 24 to 41 px (W199).
- Any small row of text is blurred: badges, stickers, signs. Photos with a blur box away
  from every labelled plate rise from 598 to 656 of 882; the blurred share of a sent
  photo rises by 0.002 (mean). On 163 labelled damage close-ups the share of damage
  pixels inside the blur moves from 0.6838 to 0.6842 (W201). That this share is so high
  under ADR-137 is a separate finding (W287).
- Redaction is about 0.14 s slower a photo (median 0.209 s to 0.347 s, quiet, first 150
  test photos); a 30-photo claim takes about 4 s more (W201).
- On larger photos it costs more: on the 163 damage close-ups the plate detector's time
  a photo went from median 0.223 s to 0.707 s (p95 0.249 to 1.37 s, max 0.402 to 2.11 s;
  that run was not kept quiet), `blur-on-damage/adr137.json` against `default.json` (W201).
- A photo whose only candidates are text rows is now held as uncertain rather than as
  "no plate found": on the 163 damage close-ups 3 holds move from image_plate_not_found to
  image_detection_uncertain; 40 photos are sent either way.
- A third model file (2.4 MB) is committed; English text detection, not trained on
  Indian plates (W175).
- If the leaks come back with Indian or night photos, (c) is measured and ready (`tiles=True`).
