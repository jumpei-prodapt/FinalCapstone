---
id: ADR-055
title: OpenCV 4.14 (opencv-python-headless, Apache-2.0) is the image library for plate and face detection, pinned below 5
importance: high
criteria: [red_line_control, external_commitment]
decided_by: human
status: accepted
approved_in: Owner in chat in the image-redaction session (I5) on 2026-12-13 ("OpenCV 4.14, <5 (Recommended)")
date: 2026-12-13
sources:
  - docs/adr/ADR-047-image-redaction.md (default detectors built lazily; faces with OpenCV's bundled detector, PLAN.md section 3)
  - "command: curl -s https://pypi.org/pypi/opencv-python-headless/json (latest 5.1.0.95, 2026-11-17, Apache 2.0, requires numpy>=2; run 2026-12-13)"
  - "command: curl -s https://pypi.org/pypi/opencv-python-headless/4.14.0.94/json (Apache 2.0; cp37-abi3 wheels macosx_13_0_arm64 and manylinux2014_x86_64 and manylinux_2_28_x86_64, 2026-07-29; run 2026-12-13)"
  - "command: uv run --with opencv-python-headless==5.1.0.95 python -c 'import cv2, os; print(os.listdir(cv2.data.haarcascades), hasattr(cv2, \"CascadeClassifier\"))' (5.1.0: no cascade files, no CascadeClassifier; run 2026-12-13 on macOS arm64)"
  - "command: uv run --with opencv-python-headless==4.14.0.94 python -c 'import cv2, os; print(os.listdir(cv2.data.haarcascades))' (4.14.0: frontal and profile face cascades bundled; run 2026-12-13 on macOS arm64)"
  - "command: grep -n '^name = \"numpy\"' -A1 uv.lock (numpy 2.5.5 is already locked, through fastembed)"
revisit_when: A face detector that needs a model file is chosen (YuNet, say), OpenCV 4.x stops getting security releases, or pip-audit reports a finding on it
---

## Context

ADR-047 needs a real plate detector and a real face detector behind the `app.state` seam,
and PLAN.md section 3 names OpenCV's detector for faces. Pillow (already locked) can blur
and re-encode, but has no detector and no contour or morphology tools. A library that
decides what gets blurred is a red-line-1 control, and adding it commits the project to
its licence and its native wheels on both platforms (macOS arm64 for development, Linux
x86_64 for CI).

## Options

1. **opencv-python-headless 4.14.0.94, pinned `>=4.14,<5` (recommended).** Apache-2.0,
   abi3 wheels for both platforms, no GUI libraries (fits CI and a container). Bundles the
   Haar face cascades (frontal, profile), so the face detector needs no model file in the
   repository. Its numpy requirement (>=2) is met by the numpy already locked. About 25 MB
   on macOS arm64 and 58 to 64 MB on Linux x86_64. Costs: a 4.x line while 5.x is
   current; pinning below 5 is a deliberate hold back.
2. opencv-python-headless 5.1.0.95 (latest). Same licence and wheels, but 5.x dropped the
   cascade files and `CascadeClassifier` (checked above): faces would need YuNet
   (`FaceDetectorYN`) and its ONNX model file vendored and verified (a second decision).
3. No new library: plate and face detection on numpy and Pillow alone. No new dependency,
   but a hand-written face detector is not credible, and PLAN.md names OpenCV.
4. A deep-learning detector stack (ultralytics YOLO plate models, say). Better recall on
   real plates, but AGPL-3.0 for ultralytics, torch in the dependencies, and model weights
   to fetch: too heavy and a licence risk for a one-week prototype.

## Decision

Owner, 2026-12-13: option 1. It gives both detectors with nothing to download and keeps the
licence permissive; the hold back to 4.x is the price of the bundled face cascades.

## Consequences

- `cv2` is imported only in `app/imaging` (the detectors), lazily, so importing the app
  and the tests that replace the detectors load no OpenCV.
- `pip-audit` covers it in `make security-core`; a finding on 4.x that 5.x fixes forces
  option 2.
- The submission zip and the CI cache grow by the wheel size above.
