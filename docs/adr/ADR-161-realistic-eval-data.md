---
id: ADR-161
title: Near-real estimates split GST (parts 28%, labour 18%) and collision FIRs carry the 2022 accident-report fields; the current policy wordings stay and a real-format one is only added
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the realistic-eval-data session on 2026-12-17 (picked items 1, 2, 3 and 4 of docs/realistic-eval-data.md before the freeze; option 1 for wordings, option 2 deferred); first filed as ADR-156, then ADR-160 in PR #103, renumbered to ADR-161 because both numbers were taken'
date: 2026-12-17
sources:
  - https://www.acko.com/car-insurance/blogs/can-car-insurer-refuse-reimburse-gst-claim/ (checked 2026-12-17)
  - https://taxclue.in/gst-on-vehicle-repair (checked 2026-12-17)
  - https://taxguru.in/wp-content/uploads/2022/03/Central-Motor-Vehicles-fifth-Amendment-Rules-2022-FORM.pdf (checked 2026-12-17)
  - "command: grep -rni gst app (only a word list in app/privacy/wordlists.py; no business rule reads GST)"
  - "command: uv run python -m scripts.datagen.nearreal.measure_ocr (re-measured after the change; evidence/near-real-data/ocr.json)"
  - https://huggingface.co/datasets/naver-clova-ix/cord-v2 (licence cc-by-4.0 in the dataset card, checked 2026-12-17)
  - "command: uv run python -m scripts.datagen.nearreal.measure_public_ocr (evidence/near-real-data/public_ocr.json)"
revisit_when: A partner supplies real estimates or FIRs, or the GST rate on motor parts changes
reviewed: false
---

## Context

The near-real data (ADR-135) billed a flat 18% GST on the whole estimate and its collision
FIRs lacked the accident-report fields of the CMV (Fifth Amendment) Rules 2022. Garages split
parts (often 28%) and labour (18%). Changing generated documents changes the ground truth
and so the OCR numbers we present.

## Options

1. Leave the generator as is: numbers stay, realism gap stays.
2. Split GST and add the FIR form fields, regenerate, re-measure OCR and recall, update the
   quoted numbers: one re-measure, documents closer to real ones.
3. Replace the policy wordings with real-format ones as well: needs relabelling 386 citations
   and re-measuring the AI gate; too big before the freeze.

## Decision

Option 2 for estimates and FIRs (the owner picked them). Wordings: keep the current ones, add
a real-format one measured separately; option 3 recorded as deferred (roadmap, W305).

## Consequences

OCR and recall numbers in evidence/near-real-data.md are from the regenerated set. No
business rule reads GST, so app behaviour is unchanged. Estimate vs final tax invoice (only
the invoice proves GST paid) is not modelled.

Item 4 added: the app's OCR measured on CORD v2 test receipts (CC BY 4.0), a new presented
number kept separate from the near-real levels (evidence/near-real-data.md section 2.1).
