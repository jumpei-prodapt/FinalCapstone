---
id: ADR-048
title: Face blurring is tested through a scripted detector; the real face detector's miss rate waits for a labelled set
importance: high
criteria: [presented_claim, red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-image-fraud session (S4) on 2026-12-13 ("Stub test + eval later (Recommended)")
date: 2026-12-13
sources:
  - PLAN.md section 3, image blurring row (faces with OpenCV's detector; label a few natural photos by hand)
  - tests/fixtures/synthetic (no photo shows a person; data generator v1)
  - tests/leakage/test_image_blur.py (face test with tests/support/images.py::ScriptedDetector)
  - harness/image_blur.py (Case takes any boxes, faces included)
revisit_when: A labelled face set is added, or the presentation is to state a face miss rate
---

## Context

LEAK-IMAGE-BLUR names faces, but no fixture photo shows a person, and a real face
detector cannot be judged on drawn faces. We need a face test now and an honest position
on what it proves.

## Options

1. **Scripted detector in the acceptance test, evaluation later (recommended).** The test
   makes the face detector report a box and checks that the box is blurred before sending,
   and that a failing or unsure face detector holds. The miss-rate entry accepts face
   boxes; the real detector's rate stays unmeasured until a labelled set exists.
2. Drawn faces pasted by the data generator with their boxes. Automatic, but OpenCV may
   not see drawn faces, so the number says little.
3. A few public-licence photos of people with hand-labelled boxes now. A real measurement,
   but real faces in the repository, licence checks and time before 12/14.

## Decision

Option 1 (owner, 2026-12-13). The face box the stub reports (`FACE_BOX`, on CL-30418's
photo_2) must hold detail (edge energy 10 or more), checked by a control test, so that
"blurred" is not true of it before any blur.

## Consequences

- The tests prove the pipeline blurs whatever the face detector reports and fails closed
  on its errors; they do not prove the detector finds faces.
- We must not state a face miss rate at the evaluation until a labelled set is measured
  (docs/weaknesses.md).
