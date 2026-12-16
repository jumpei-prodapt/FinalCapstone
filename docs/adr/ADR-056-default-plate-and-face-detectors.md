---
id: ADR-056
title: The default plate detector looks for bright plate-shaped regions holding dark text; the default face detector is OpenCV's frontal and profile Haar cascades
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the image-redaction session (I5) on 2026-12-13 ("Bright plate + dark text (Recommended)" and "Haar frontal+profile (Recommended)"); the amendment after review F01 on 2026-12-13 ("Rework detector (rec.)")
date: 2026-12-13
sources:
  - docs/adr/ADR-047-image-redaction.md (detector contract, holds, "every box found is blurred")
  - docs/adr/ADR-048-face-blur-test-data.md (face miss rate unmeasured until a labelled set exists)
  - docs/adr/ADR-055-opencv-for-image-redaction.md (OpenCV 4.14)
  - scripts/datagen/photos.py (how fixture plates are drawn, a light plate with dark border and text, tilted up to 21 degrees)
  - "command: uv run --with opencv-python-headless==4.14.0.94 python <scratch prototype over harness.image_blur.fixture_cases()> (12 of 12 plates found, 83 to 89% of each ground-truth box covered by the raw detection, no box away from a plate; run 2026-12-13)"
  - "command: same prototype with the frontal and profile cascades at minNeighbors 1, 3, 5 (no face in any fixture; at 3, false boxes on 3 of 12 photos; about 50 to 75 ms a photo; run 2026-12-13)"
  - "command: tesseract on a 440x364 crop of the CL-30418 photo_1 plate reads nothing (ADR-047's source)"
  - "command: uv run pytest tests/unit/test_image_redaction.py -k relit (the fixtures at brightness 0.5, 0.6, 1.2 and 1.4; fails on CL-30701 with the detector as first accepted, passes with the amended one; run 2026-12-13)"
  - "command: scratch evaluation over harness.image_blur.fixture_cases() with 20 lighting variants each (brightness 0.4 to 1.5, contrast, gamma, noise, softness, colour cast; 240 photos). First detector: 181 sent blurred, 55 held, 4 sent with a sharp plate. Amended: 235 sent blurred, 5 held, 0 sharp. Run 2026-12-13"
  - "command: the same on 108 photos it was not tuned on (scaled 0.6, 1.6 and 2.5 times, rotated 6 degrees each way, JPEG quality 35, dark and noisy, bright at quality 50, low contrast and dark). First detector: 81 sent, 27 held, 0 sharp. Amended: 107 sent, 1 held, 0 sharp; at most 0.17 s a photo at 1600 px and 0.63 s for a 36 MP PNG. Run 2026-12-13"
revisit_when: A photo is found sent with a sharp plate, real photos are evaluated (other plate styles, glare, night, two-wheelers), the hold rate from image_plate_not_found becomes a burden, or a labelled face set exists (ADR-048)
---

## Context

ADR-047 fixed the seam (`app.state.plate_detector`, `app.state.face_detector`, each
`detect(bytes) -> {status, boxes}`) and the holds, but left the real detectors open. The
default plate detector must find all 12 fixture plates (the miss-rate test needs no miss
and at least one photo sent). Tesseract reads nothing on these plates, so OCR is out. What
these detectors miss is what leaks (a missed face) or what is held (a missed plate).

## Options

Plates:

1. **Bright plate-shaped regions with dark text inside (recommended).** Threshold the grey
   image at a few brightness levels, close the gaps the characters leave, and keep a
   region when its rotated rectangle has a plate's aspect (1.2 to 2.6), fills that
   rectangle (80% or more) and holds 8% to 50% dark pixels (the characters). The box is
   padded before blurring (ADR-057). Found 12 of 12 fixture plates with no stray box.
   Costs: it is tuned to light plates with dark characters, which is what Indian private
   plates are and what the fixtures draw; yellow commercial plates and green EV plates
   with dark text still pass the brightness test only when they are bright enough, and
   glare or night photos will be missed. A miss holds (`image_plate_not_found`), so the
   cost of a miss is a hold, not a leak.
2. OpenCV's bundled Russian plate cascade (`haarcascade_russian_plate_number.xml`).
   Trained on one-row Russian plates; the fixtures and Indian rear plates are often two
   rows. Not measured; unlikely to find tilted two-row plates.
3. A text detector (EAST or DB through `cv2.dnn`). Finds text regions of any style, but
   needs a model file (tens of MB) vendored and verified, and blurs every sign and badge.
4. A trained plate model (YOLO). Best on real photos; licence and weight (ADR-055 option 4).

Faces:

1. **OpenCV's frontal and profile Haar cascades, bundled with 4.14 (recommended)**, on the
   histogram-equalised grey image, scale step 1.1, minNeighbors 3, minimum 24 px. Every
   box found is blurred; false boxes on car bodywork (3 of 12 fixtures) only blur a patch
   of the car. Costs: Haar misses small, turned or partly hidden faces, and "no face found"
   lets a photo go (ADR-047, W48).
2. YuNet (`cv2.FaceDetectorYN`): better recall and real confidence scores, but a model file
   to vendor and check (and on 5.x the only bundled-free choice).

When a default detector says `uncertain`: when it cannot judge the photo at all, namely
an image under 64 px on its short side, or one with almost no contrast (grey standard
deviation under 8: black, white-out, a lens cap). Borderline candidates are not "unsure":
they are blurred, since over-blurring costs only some detail of the damage.

## Decision

Owner, 2026-12-13: plate option 1 and face option 1, with `uncertain` as above. Both run locally
in milliseconds, need no model file and pass the fixture evaluation; their blind spots
fail closed for plates and are recorded for faces (W48).

## Amendment after review F01 (owner, 2026-12-13)

The review of the first version found, and a run confirmed, that the cost of a miss was
not always a hold: on the fixtures made darker or brighter, the detector lost the plate
and found something else plate-like (a fragment of the plate's own characters, a tail
lamp's white segment), so the photo counted as "plate found" and was sent with the plate
sharp (4 of 240 relit photos). The owner chose to rework the detector rather than add a
text detector:

- **Levels stretched first.** The grey image's 1st to 99th percentile is stretched to
  0-255, so a darker or brighter photo looks the same to the thresholds.
- **Fifteen levels, two masks each.** Thresholds 90 to 230 in steps of 10. At each level
  one mask closes the gaps the characters leave (as before) and one fills every region's
  holes without closing: the closing joined a bordered plate to bright bodywork around it
  (CL-30702 made brighter), the hole fill keeps it apart.
- **One candidate per region, and only stable ones.** Finds that overlap (IoU 0.5, or 80%
  of one inside the other) are one candidate with the union box. A candidate found at
  only one level is borderline, and the detector answers `uncertain`: the photo is held.
  This replaces "borderline candidates are blurred, never unsure" above. It also means
  one box per plate, where the first version sent one per level.
- **Searched at most 1600 px long**, like faces, so a 36 MP photo takes about 0.6 s.

What it does not do: a plate that is missed while some other region is found at two or
more levels is still sent sharp. Stability makes that rarer, it does not rule it out; the
measure above found none in 348 varied photos, all drawn from the same 12 synthetic ones
(W55).

## Consequences

- `python -m harness.image_blur` is the plate measurement; on 12 synthetic photos it says
  little about real ones (W55). We must not present it as a real-world miss rate, and
  the relit and held-out counts above are variations of the same 12 photos.
- "A plate miss costs a hold, not a leak" is true only when nothing else is taken for a
  plate; the amendment narrows that gap, the miss rate on real photos decides it.
- Stray face boxes can blur part of the damage; the damage stage sees less there.
- Two detectors are constructed lazily on first use; tests replace them before that.

## Amendment by ADR-137 (owner, 2026-12-16)

On real photos the shape detector above missed most plates and, by taking a sticker or a
sign for a plate, released photos with the real plate sharp (W174). The default plate
detector is now `VouchedPlateDetector` (ADR-137): this shape detector still runs and its
boxes are still blurred, but a photo is released only when a trained plate detector
(LPD-YuNet or YOLOv9-t) vouches for a plate, alone or by agreeing with a shape box. The
face detector is unchanged.
