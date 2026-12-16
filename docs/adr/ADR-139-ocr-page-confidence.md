---
id: ADR-139
title: A scanned page records Tesseract's mean word confidence from the same run (lowest of its images); ADR-041's 0.8 then sends facts from badly read pages to a person, but only 11 of 69 shadowed L2 scans
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the pii-recall-fix session on 2026-12-16 ("ADR-139 は選択肢 1 で承認する", with the title and text stating that L2 sends only 11 of 69 to a person)
date: 2026-12-16
sources:
  - "command: tesseract --version (5.5.5); tesseract - - -l eng tsv txt writes the TSV rows then the plain text to stdout in one run"
  - "command: uv run python -m scripts.datagen.nearreal.measure_ocr (confidence per scan level, before and after, evidence/pii-recall.md)"
  - "command: uv run python -m harness.eval_gate (identical output: the plain text of the committed scan is unchanged)"
  - docs/adr/ADR-041-extraction-review-threshold.md (OCR_REVIEW_THRESHOLD 0.8, waiting for intake to record a confidence)
  - docs/weaknesses.md W198
revisit_when: Real scans are measured, the OCR engine or its settings change, or the share of facts sent to a person is measured with the real model
reviewed: false
---

## Context

ADR-041 sends a fact to a person when its page was read with OCR confidence below 0.8,
but intake never records a confidence (W198), so the rule has never fired. On the
near-real scans, printed fields read 0.957 at L1 and 0.242 at L2: a page with half its
characters wrong goes to extraction like a clean one. What the number means decides how
many facts wait for a person, which is shown at the evaluation, so this is high.

## Options

1. **Mean word confidence from the same Tesseract run** (`tsv` and `txt` renderers
   together): one run per image, the plain text unchanged byte for byte; a page with
   several images takes the lowest. Costs parsing the TSV; buys a number at no extra OCR
   time.
2. **A second Tesseract run for the TSV**: simpler parsing, twice the OCR time per image
   (the intake budget is 180 s per document).
3. **Text from the TSV only**: one run, but the text is rebuilt from words, so prompts on
   the committed scan change and the eval recording goes stale (ADR-090).
4. **Lowest word confidence**: one bad word (a stamp, a signature) sends the whole page.

## Recommendation

Option 1. The threshold stays 0.8 (ADR-041); the decision here is only what the number
is. Words with no confidence (-1) are not counted; a page with no word gets none, as today.

## Decision

Option 1, approved by the owner. One reason: a number at no extra OCR time and with the
text unchanged, so the eval recording stays valid.

## Consequences

Measured on the near-real scans (evidence/pii-recall.md section 3; pages below 0.8 of
documents read):

| Level | Character error rate | Printed fields read | Mean confidence | Below 0.8 (to a person) |
|---|---|---|---|---|
| L0 clean | 0.004 | 0.967 | 0.931 | 0 of 72 |
| L1 mild | 0.038 | 0.957 | 0.901 | 1 of 70 |
| L2 moderate | 0.552 | 0.242 | 0.838 | **11 of 69** |
| L3 severe | 0.592 | 0.129 | 0.582 | 68 of 69 |

- The rule now fires where it matters least for misses and most for noise: almost every
  L3 page goes to a person, but **only 11 of 69 L2 pages do**, although three quarters of
  their printed fields are wrong. The L2 scans lose the half of the page under a spine
  shadow; Tesseract reads no word there, and the words it does read are confident, so a
  mean word confidence cannot see what is missing (W209).
- A page with no confidence passes as before: text-layer pages, and an OCR page where
  Tesseract reported no word confidence. `low_ocr` is false when the confidence is None
  (W209).
- Tesseract's confidence is the engine's own, not calibrated against field accuracy.
- No illumination flattening or deskew is added here (W198 stays partly open).
