---
id: ADR-047
title: Photos are redacted before the damage stage; a failing or unsure detector, or no plate found, holds the run
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-image-fraud session (S4) on 2026-12-13 ("Hold for a person (Recommended)" for no plate found; detector failure and doubt hold, as stated in the question)
date: 2026-12-13
sources:
  - PLAN.md section 3, image blurring row (faces with OpenCV's detector, plates by text regions; measure the miss rate with synthetic plates; hold when a detector fails or is unsure; zero detections is not proof of safety)
  - PLAN.md 2.1 and 2.3 (blurring before the damage stage; a stage that did not run is not "no problem")
  - tests/fixtures/synthetic/labels/plate_boxes.json (12 fixture photos with a plate box), CL-30418 photo_1.jpg (GPS Exif)
  - "command: tesseract <a 440x364 crop of the CL-30418 photo_1 plate> - --psm 6|7|11 (reads nothing on 2026-12-13, nor on the full photo with --psm 11|12)"
  - "command: uv run pytest tests/harness/test_image_blur.py tests/leakage/test_image_blur.py -k measure (the measure and its thresholds)"
  - harness/image_blur.py (measure, thresholds, miss-rate entry)
revisit_when: The plate detector is chosen and measured, close-up photos without plates are held often enough to need a release path, or the evaluation finds a miss
---

## Context

LEAK-IMAGE-BLUR is in the security gate and has no test yet. The tests are written before
the redactor exists, so the API they drive, how a test makes a detector fail, what counts
as "blurred", and what happens when nothing is found have to be fixed now. On the
fixtures, Tesseract reads nothing even from a clean, enlarged plate, so an OCR re-check
cannot prove a photo is safe.

## Options

What to do when the plate detector finds no plate (the main choice):

1. **Hold the run for a person (recommended).** Fail-closed; close-up photos without a
   plate wait (a release endpoint is P1).
2. Send if an independent OCR re-check finds no plate-like text. Fewer holds, but the
   re-check misses even clean plates on the fixtures.
3. Blur every text-like area and send. No holds; a plate the text detector misses goes
   out.

Measuring "blurred": OCR of the sent image (unreliable, as above) or **the edge energy in
the ground-truth box against the original (chosen)**.

## Decision

Option 1 (owner, 2026-12-13). The contract:

- **Endpoint.** `POST /claims/{claim_id}/damage` (adjuster roles, as extraction). Every
  photo of the claim is redacted, then sent to the model through the gateway
  (`purpose="damage"`, ADR-046), each photo once. 200 `{claim_id, status: "completed",
  photos: [{document_id, damages: [...]}]}`; the model's reply schema is
  `{"damages": [{part, type, severity}]}` (the details are the implementation's).
  Held: 202 `{claim_id, status: "held", reason, photos: []}`. If any photo is held, the
  whole run is held and nothing is sent (no partial run). The claim status does not change.
- **Detectors are a seam** on `app.state`, read on every call like the LLM transport:
  `plate_detector` and `face_detector`, each `detect(image: bytes) -> {"status": "ok" |
  "uncertain", "boxes": [{"box": [x0, y0, x1, y1], "confidence": float}]}` in the pixel
  coordinates of the image given (the original after applying Exif orientation).
  `create_app` builds real defaults lazily (plates: a text-region or plate detector;
  faces: OpenCV's bundled detector, PLAN.md section 3). Tests replace them with
  `tests/support/images.py::ScriptedDetector`.
- **Holds** (reason codes): a detector raises: `image_detector_failed`; a detector
  answers `uncertain`: `image_detection_uncertain`; the plate detector finds no box:
  `image_plate_not_found`. Every box found is blurred, whatever its confidence. No face
  found is not a hold (most damage photos show no person; see Consequences).
- **The redactor** is `app.imaging.redact(image: bytes) -> RedactedImage` (`.jpeg`: the
  bytes to send) with the default detectors, raising `app.imaging.RedactionHeld` (with
  `.reason`). It decodes the photo, applies the Exif orientation, blurs every box and
  re-encodes a JPEG without Exif, XMP or comments. It may scale the photo down; the
  measure compares at the sent size.
- **Blurred** (harness/image_blur.py): the edge energy of the inner 70% of the box, in
  the image as sent, is at most 12% of the original's or at most 2.5 (JPEG noise). On the
  fixtures an unblurred plate keeps about 1.0 of its energy, a Gaussian blur of radius 4
  or more 0.09 or less; a blurred region sits at 1.2 to 1.9 absolute. A fixed small radius
  is not enough for large boxes, so the blur must grow with the box.
- **Miss rate.** `harness.image_blur.miss_rate(cases, redact)` and `python -m
  harness.image_blur` (fixture photos and plate boxes, the app's redactor): photos, boxes,
  sent, held by reason, missed boxes, miss rate over the boxes of sent photos (none when
  nothing was sent), photos that kept metadata. A held photo is not a miss. The test
  requires no miss and no metadata on the fixtures, and at least one photo sent.

## Consequences

- The tests need no model, no OCR and no detector of their own: the measure judges pixels
  against ground truth.
- Close-ups without a plate are held until a person can release them (P1, a weakness). The
  fixture photos all show a plate, so the evaluation's hold rate on real close-ups is
  unknown.
- A face the detector misses goes out: "no face found" is accepted as safe, unlike plates.
  The face miss rate is unmeasured (ADR-048).
- Thresholds are measured on 12 synthetic photos with one plate style; other plates (two
  rows, other fonts, glare) may need the measure revisited.
- Amended by ADR-137 (owner, 2026-12-16): a photo is released only when one of two trained
  plate models (LPD-YuNet, YOLOv9-t) vouches for a plate or agrees with a shape box, so a
  stray box alone now holds the photo; measured on
  real plates (ADR-129), not only the 12 synthetic photos: 2 of 902 still sent sharp (W199).
