---
id: ADR-159
title: No other plate model is adopted before the freeze; a quick survey of stronger models is recorded as the outlook for reducing the redactor's detector stack
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-17
sources:
  - docs/adr/ADR-137-plate-release-rule-second-detector.md (the models measured, LPD-YuNet, YOLOv9-t, Tesseract as a post-check; Ultralytics models not measured)
  - https://pypi.org/p/open-image-models (model table, yolo-v9-t at 640/512/416/384/256 px and yolo-v9-s-608, mAP50-95 0.758 for t-640 and 0.772 for s-608; checked 2026-12-17)
  - https://arxiv.org/abs/2202.06934 (SAHI, slicing aided hyper inference for small objects; evaluated on aerial sets, not plates; checked 2026-12-17)
  - https://arxiv.org/pdf/2608.23923 (ROI-gated SAHI, tiling cost grows with the number of tiles; checked 2026-12-17)
  - https://huggingface.co/Garon16/rtdetr_r50vd_russia_plate_detector (RT-DETR plate detector, Apache-2.0, Russian plates, no ONNX file seen; checked 2026-12-17)
  - https://mixpeek.com/model/autolane/rfdetr-alpr (RF-DETR plate detector listed as Apache-2.0 with ONNX; secondary listing; checked 2026-12-17)
  - https://huggingface.co/miraclenote78/kr-plate-detector (RTMDet-tiny, Korean plates, Apache-2.0, ONNX; checked 2026-12-17)
  - https://data.mendeley.com/datasets/sxrnr7hwtk/1 (NPDS / IURS, 19,309 Indian images, COCO; checked 2026-12-17)
  - https://arxiv.org/pdf/2111.06054 (Indian Licence Plate Dataset in the wild, 16,192 images, 4-point labels; checked 2026-12-17)
  - https://arxiv.org/pdf/2211.13194 (YOLOv7 on Indian commercial plates, F1 0.95 reported by the authors; checked 2026-12-17)
  - evidence/detectors-single-vs-stack.md, evidence/detectors-leave-one-out.json, evidence/no-lpd-damage-recall.md (measured after this decision, 2026-12-17)
revisit_when: After the presentation; an Indian plate set with a usable licence is in hand (W175); the masking-versus-damage trade-off is measured in the sandbox (W201, W287); or the YOLOv9-t provenance question (W200) is answered
reviewed: false
---

## Context

After ADR-137 and ADR-157, a photo passes through four detectors for plates: the shape
detector (ADR-056), LPD-YuNet, YOLOv9-t and the PP-OCRv3 text detector (small rows of
text only). The owner asked on 2026-12-17 whether part of this is excessive, and whether a
stronger model would let us use fewer. The models measured so far are only those in
ADR-137 (LPD-YuNet, YOLOv9-t; Tesseract as a post-check, rejected). This is a quick desk
survey (web search, 2026-12-17); **no candidate below was downloaded or measured.**

A second reason to look: on 163 damage close-ups, the two plate models' low-score boxes
blur 47.5% of a photo (median) and cover 67.5% of the labelled damage pixels; the shape
detector covers 1.1% and faces 2.2% (`evidence/plates-real/blur-on-damage/by-detector.json`,
W287). A detector with fewer stray boxes would hide less damage.

## Options

1. **Keep the current stack for the freeze.** Measured: 0 plates sent sharp on the test
   split (evidence/plates-real.md). Costs: several models to keep and license-check, and
   the damage hidden by the models' low-score boxes (W201, W287).
2. **A larger model from the same family** (open-image-models `yolo-v9-s-608`, mAP50-95
   0.772 against 0.758 for the t-640 we use, by the project's own table). Same provenance
   doubt as W200; small gain on paper; 608 px input, so no help for small plates.
3. **A transformer detector fine-tuned on plates** (RT-DETR, RF-DETR, RTMDet; Apache-2.0
   checkpoints exist for Russian and Korean plates, one RF-DETR listing with ONNX). None
   trained on Indian plates; licences and ONNX export need checking on primary pages;
   heavier than YOLOv9-t on CPU.
4. **Slicing as a library practice (SAHI).** The same idea as ADR-157's optional tiles;
   evaluated on aerial images, not plates; cost grows with the number of tiles.
5. **Fine-tune one detector on Indian plates** (NPDS/IURS 19,309 images; the "in the
   wild" set 16,192 images; a YOLOv7 paper on Indian commercial plates reports F1 0.95).
   Most likely to replace several detectors with one and to give confident boxes (fewer
   low-score boxes on damage), and it answers W175. Needs a training run, a licence
   reading of the data and a fresh measurement. Not possible before the freeze.

## Decision

Option 1 for the freeze; options 5 then 3 are the outlook, written as "not measured". The
one reason: the red-line number is measured only for the current stack, and no candidate
can be measured with the same discipline (tune on train/valid, test once) before
2026-12-17 20:00 IST. The masking-versus-damage trade-off is to be measured in the
sandbox with several patterns first (requested of the PM on 2026-12-17), and a model
change should be judged on both sides of that trade-off.

## Consequences

- No code change.
- The candidates' numbers above are the authors' or listings' own, on other data; none
  may be presented as our measurement.
- Follow-up: download one Apache-2.0 candidate and the NPDS set, check both licences on
  the primary pages, and run `scripts/eval_plate_real.py`, `scripts/eval_blur_damage.py`
  and the sandbox damage evaluation with it beside the current stack.

## Measured since (2026-12-17, does not change the decision)

The trade-off this ADR asked for was measured on redactor `1e128ff`
([detectors-single-vs-stack.md](../../evidence/detectors-single-vs-stack.md),
[no-lpd-damage-recall.md](../../evidence/no-lpd-damage-recall.md)):

- **The damage blur is LPD-YuNet's.** On the 163 damage close-ups LPD-YuNet alone hides
  66.2% of the labelled damage, YOLOv9-t alone 9.0%, the stack 68.4%. Without LPD-YuNet
  the stack hides 9.2%, and damage recall with the model rises from 0.325 (P1) to 0.506
  median (0.470-0.530, 5 runs).
- **No detector is safe alone**, and removing LPD-YuNet is not a safe drop-in: test still
  0 photos sharp, but on valid 2 photos the stack blurs are sent sharp (ADR-160 (c) fails).
- **What this means for the outlook.** The choice inside the current stack is between
  YOLOv9-t, which has the open provenance and licence doubt (W200) but costs little
  damage, and LPD-YuNet, which has clean provenance but hides most of the damage. That
  strengthens option 5: one detector trained on Indian plates with confident boxes could
  remove both the provenance doubt and the damage blur. Short of that, the next step is to
  narrow LPD-YuNet's role (for example, only to vouch, or only its high-score boxes) and
  check per photo that the 2 valid photos stay blurred: a red-line change, by a new high
  ADR after the presentation (W304).
