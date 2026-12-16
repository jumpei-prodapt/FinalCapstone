---
id: ADR-129
title: Measure plate detection and blur on Roboflow's Vehicle Registration Plates test split (CC BY 4.0), with no model call
importance: high
criteria: [external_commitment, presented_claim, red_line_control]
decided_by: human
status: accepted
date: 2026-12-16
sources:
  - https://huggingface.co/datasets/keremberke/license-plate-object-detection (README.dataset.txt states the licence as CC BY 4.0; Roboflow export "Vehicle Registration Plates v1, original-images", no augmentation; revision a51194c; data/test.zip sha256 8fbc65b333765e9883ba0a86a767c87875c6e1a420ff9eb6c411ed9e58155026; checked 2026-12-16)
  - https://universe.roboflow.com/augmented-startups/vehicle-registration-plates-trudk (the source project named in the card; checked 2026-12-16)
  - https://data.mendeley.com/datasets/sxrnr7hwtk/1 (NPDS, Indian plates, CC BY 4.0 by the public API's data_licence field, 1.23 GB zip; the file download answers a Cloudflare browser challenge to scripts; checked 2026-12-16)
  - https://huggingface.co/datasets/Dataclusterlabspvtltd/indian-number-plates-dataset (cc-by-nc-nd-4.0; checked 2026-12-16)
  - https://huggingface.co/datasets/witvix/indian-truck-license-plates-sample (cc-by-nc-4.0, gated; checked 2026-12-16)
  - "command: uv run python -m scripts.eval_plate_real (882 photos, 902 labelled plates; counts only; no model call)"
revisit_when: The owner downloads NPDS (or another Indian set with a usable licence), the plate detector changes, or a photo is found sent with a readable plate
approved_in: owner in the real-image-eval session chat, 2026-12-16 ("両方承認する", ADR-128 and ADR-129)
---

## Context

The plate detector (ADR-056) and blur (ADR-057) were tuned and measured on 12 synthetic
photos with one drawn plate (W55, W56, W145). Red line 1 says photos reach a model only
blurred; a plate the detector misses while it finds some other region is sent sharp. We
need real photos with plate boxes, under a licence that allows this use, without sending
anything to a model.

## Options

1. **Roboflow "Vehicle Registration Plates" test split via Hugging Face (recommended).**
   CC BY 4.0, 882 photos and 902 plate boxes, original images (no resize, no
   augmentation), downloadable without an account. Plates from many countries (European,
   Israeli, Vietnamese and others seen), not Indian ones.
2. **NPDS (Mendeley Data), Indian plates, CC BY 4.0.** The right plates, but every image
   is stretched to 640x640 and augmented (flips, 90-degree turns, shear, noise), and the
   download needs a browser: scripts get a Cloudflare challenge, which we do not get
   around. The owner can download it by hand; the same script then measures it.
3. **Indian sets on Hugging Face or Kaggle** (Data Cluster Labs, Witvix trucks, others):
   non-commercial or no-derivative licences, gated forms, or no licence stated.

## Decision

Owner, 2026-12-16: option 1 now, and option 2 if the owner downloads NPDS. Option 1 is the only
set that is real, licensed for the use and reachable without an account or a challenge.
Only aggregate counts are committed (`evidence/plates-real/summary.json`); no image,
file name, box or plate text. Attribution: Augmented Startups, Roboflow Universe, CC BY 4.0.

How it is measured (`scripts/eval_plate_real.py`): every photo through
`app.imaging.redact` with the default detectors; a plate is found when 90% of its
labelled box lies in the areas the redactor blurs for the plate detector's boxes; a plate
in a sent photo is checked with the LEAK-IMAGE-BLUR measure (`harness.image_blur`).
Conditions come from the pixels (mean grey under 70 for dark; box width; width over
height), as the set labels no night, angle or vehicle type.

## Consequences

- The redactor now has a measured miss rate on real plates (W174), and the number is not
  for Indian plates (W175).
- The set's plates are often the photo's subject, larger than in a claim photo of a
  damaged panel; some photos may have plates nobody labelled.
