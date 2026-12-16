---
id: ADR-137
title: A photo is released only when a trained plate detector vouches for a plate (LPD-YuNet and YOLOv9-t beside the shape detector); every candidate of the three is blurred
importance: high
criteria: [red_line_control, presented_claim, external_commitment]
decided_by: human
status: accepted
approved_in: Owner in chat in the plate-leak-fix session on 2026-12-16 ("①+② 両モデル", after asking whether other models were measured and why ① alone was recommended)
date: 2026-12-16
sources:
  - docs/adr/ADR-047-image-redaction.md (holds; zero detections is never proof of safety)
  - docs/adr/ADR-056-default-plate-and-face-detectors.md (the shape detector and its amendment after review F01)
  - docs/adr/ADR-129-real-plate-evaluation-set.md (the set; train and valid splits for tuning, the test split measured once)
  - https://huggingface.co/opencv/license_plate_detection_yunet (OpenCV Zoo mirror, revision 962e8d8; LICENSE Apache-2.0; README says trained on Chinese plates; license_plate_detection_lpd_yunet_2023mar.onnx 4,146,213 bytes, sha256 6d4978a7…d039c7; checked 2026-12-16)
  - https://github.com/ankandrew/open-image-models (MIT, repository at f22000e; release "assets" yolo-v9-t-640-license-plates-end2end.onnx 7,835,770 bytes, sha256 c3c1026c…40c076; the README gives no training data; the predecessor project LocalizadorPatentes names Romanian and OpenALPR sets and says the YOLOv9 models use "more data"; checked 2026-12-16)
  - "command: curl -s https://pypi.org/pypi/open-image-models/json (0.6.0, licence MIT; checked 2026-12-16)"
  - "command: grep -n 'name = \"onnxruntime\"' -A2 uv.lock (onnxruntime 1.32.0, already locked through fastembed, cp313 wheels for macOS arm64 and manylinux x86_64/aarch64)"
  - "command: .venv/bin/python -c 'import cv2; cv2.dnn.readNet(\"…yolo-v9-t-640…onnx\")' (fails: OpenCV 4.14 has no NonMaxSuppression layer, so YOLOv9-t needs ONNX Runtime; run 2026-12-16)"
  - "command: tesseract 5.5.5 --psm 11 on the 392 valid photos the ADR-056 redactor releases, plate-pattern tokens, OMP_THREAD_LIMIT=1: 0 of 42 photos with a sharp plate flagged, 0 of 350 others; median 0.70 s a photo (scratch spike, 2026-12-16)"
  - "command: scratch spike over the valid split, detections cached once and release rules scored offline (inner 70% of each labelled box covered by the padded blur areas); grids in Options (2026-12-16)"
  - "command: uv run python -m scripts.eval_plate_real --dataset data/plates-vrp/valid (after: 6 plates sent sharp, 174 of 1,765 photos held, miss rate 0.0228; before: 46, 1,373, 0.7739; 2026-12-16)"
  - "command: uv run python -m scripts.eval_plate_real (test split, measured once after the choice) and --plate-detector shape --out evidence/plates-real/before-adr137 (before); evidence/plates-real.md"
revisit_when: Any photo is found sent with a readable plate; an Indian plate set (NPDS) is measured (W175); the YOLOv9-t training data or licence question is answered (W200); the hold rate becomes a burden for adjusters (W150); a detector with better recall and a clean provenance is found
---

## Context

W174 measured the shape detector of ADR-056 on 882 real photos: it finds 186 of 902
plates, holds 79.6% of the photos, and releases 18 photos with a sharp plate (21 plates),
because it took a sticker or a sign for the plate and the hold rule of ADR-047 only holds
when nothing at all is found. That breaks red line 1. The fix decides what may leave the
system, so it is high importance. Tuning used the set's valid split (the train split
checked the chosen rule once); the test split (W174's 882 photos) was measured once,
after the owner's choice.

## Options

Valid split, 1,765 photos, 1,840 labelled plates, from cached detections scored offline.
"Sharp" is a labelled plate in a released photo whose inner 70% is not covered by a blur
area (the LEAK-IMAGE-BLUR box); "blurred" is the share of a released photo that is
blurred (damage hidden from the model). Today on the same split: **47 sharp plates in 43
photos, 77.8% held, miss rate 0.773, blurred median 0.058.** Latency is one photo on one
thread, uncontended, on the development laptop (Apple silicon).

**(a) A plate-likeness check on each box of the shape detector; hold when no box is
convincingly a plate.** Even a perfect check (an oracle that knows which boxes touch a
labelled plate) gives **7 sharp plates, 79.9% held**: a photo whose first plate is found
still leaks a second plate the detector never saw, and the 78% hold rate stays. A real
check would do worse (stickers and signs carry text too). No dependency, about 10 ms.

**(b) A post-redaction check: OCR the redacted photo, hold when plate-like text is
readable.** Tesseract 5.5.5 (already used by intake, W158) flagged **0 of the 42
released photos that carry a sharp plate**: on whole photos it does not read plates at
these sizes, as ADR-047 found on the fixtures. 0.70 s a photo. Rejected.

**(c1) LPD-YuNet** (OpenCV Zoo, Apache-2.0, 4.1 MB, trained on Chinese plates so not on
this set; runs through `cv2.dnn` in the OpenCV already locked, no new package). Misses
7.7% of plates at 640 px. Beside the shape detector (rule below with LPD-YuNet only):
**12 sharp plates in 12 photos, 26.6% held, blurred median 0.079**, 0.19 s a photo.
Higher scales (960, 1280 px) find more plates, but their low-score boxes merge into blur
areas covering most of the photo (median 0.3 to 0.8): not usable.

**(c2) YOLOv9-t 640, end-to-end** (open-image-models, weights published under MIT,
7.8 MB; needs ONNX Runtime, already locked through fastembed, now a direct dependency).
Misses 3.5% of plates. Beside the shape detector (release from 0.8, blur from 0.05):
**8 sharp plates in 3 photos, 16.0% held, blurred median 0.068**, 0.21 s a photo. Two
doubts: its training data is not published and may include this public Roboflow set, so
its numbers here may be optimistic; and it was trained with YOLOv9 code that is GPL-3.0,
so the MIT label on the weights needs a legal reading before production use. It scores
one synthetic demo plate (CL-30613) at 0.09, so alone it would hold that demo photo.

**(d) Both models beside the shape detector (chosen).** Valid: **10 sharp plates in 5
photos, 9.9% held, miss rate 0.023, blurred median 0.088**, about 0.4 s a photo.

YOLO plate models trained with Ultralytics code (AGPL-3.0) were not measured.

## Decision

The owner chose (d) on 2026-12-16 ("①+② 両モデル"). The agent had recommended (c1)
alone, for its clean provenance; the owner weighed the hold rate (26.6% against 9.9% on
valid, W150) and fewer leaking photos (12 against 5) as worth the YOLOv9-t doubts, which
are recorded (W200).

`app.imaging.detectors.VouchedPlateDetector` is the default plate detector:

- **All three run on every photo.** Every shape-detector box is blurred, and every model
  box with a plate's geometry (width over height 0.5 to 10, at most a quarter of the
  photo): LPD-YuNet from 0.1, YOLOv9-t from 0.05. Both models see the photo at 640 px on
  its long side.
- **Release only when a plate is vouched for:** a model box at **0.7** or more, or a
  shape box that a model box at **0.2** or more overlaps (two independent detectors
  agree; this keeps the synthetic demo plates releasable).
- Otherwise: candidates nobody vouches for answer `uncertain` (held as
  `image_detection_uncertain`); no candidate at all answers no box (held as
  `image_plate_not_found`); the shape detector unsure still holds (ADR-056).
- The model files are committed under `app/imaging/models/` with their licences and
  pinned SHA-256; a missing or different file raises, and the redactor holds the photo
  (`image_detector_failed`). ONNX Runtime runs with one thread per call and its
  telemetry off.

The detector contract of ADR-047 and the redactor are unchanged.

## Consequences

- Before and after on the test split are in `evidence/plates-real.md`; the target of 0
  sharp plates is not reached. The residual is plates no detector sees (W199).
- Lighting variants of the fixtures (`scripts/eval_plate_lighting.py`): relit 230 sent
  blurred, 10 held, 0 sharp (was 235, 5, 0); held-out 106, 2, 0 (was 107, 1, 0). All 12
  fixture photos are still sent with the plate blurred.
- More of a released photo is blurred (median 0.058 to 0.088 on valid): some damage near
  plate-like regions is hidden from the damage stage (W201).
- Latency per photo rises by about 0.4 s on one thread; a 30-photo claim adds about 12 s
  on one core (W201).
- 12 MB of model files in the repository; no setup step for the panel's zip.
- Neither model was trained on Indian plates (W175).
