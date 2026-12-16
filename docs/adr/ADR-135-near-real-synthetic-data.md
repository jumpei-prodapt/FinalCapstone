---
id: ADR-135
title: Make the synthetic data near-real with a local generator and measure OCR and recall on it offline
importance: high
criteria: [presented_claim, red_line_control]
decided_by: human
status: accepted
date: 2026-12-16
sources:
  - "command: uv run python -m scripts.datagen.nearreal (writes data/near_real/: 160 claims, seed 20261216)"
  - "command: uv run python -m scripts.datagen.nearreal.measure_ocr (evidence/near-real-data/ocr.json)"
  - "command: uv run python -m scripts.datagen.nearreal.measure_recall (evidence/near-real-data/recall.json)"
  - "command: tesseract --version (5.5.5 on the machine that measured; the app's OCR)"
  - https://www.rfc-editor.org/rfc/rfc2606 (reserved example domains for the email addresses, checked 2026-12-16)
  - "https://uidai.gov.in/ (Aadhaar is 12 digits with a Verhoeff check digit, checked 2026-12-16)"
  - https://parivahan.gov.in/ (Sarathi licence and plate formats, BH series, checked 2026-12-16)
revisit_when: Real (consented, de-identified) claim documents become available, or the recognisers change
reviewed: false
approved_in: owner in the near-real-data session chat, 2026-12-16 ("ADR-135 と ADR-136 の承認"; ADR-136 option 2, also relayed by the PM session as "案 2 で承認")
---

## Context

The committed synthetic data is too clean to say how the system does on production-like
input (W144 clean scan, W146 one set of estimate lines, W147 sparse wording, W148 canary
values only, W162 template wording). The owner wants accuracy on data close to production
before the presentation. Which values look realistic, how scans are degraded and how recall
is counted are definitions behind numbers that will be shown, and recall is red-line-1
evidence, so this is high.

## Options

1. **A local generator, no model** (scripts/datagen/nearreal): realistic synthetic values
   from published formats and seeded random draws, written the ways people write them;
   scans rendered and degraded at four stated levels; estimate lines per peril from a rate
   table with workshop spellings and units; a dense wording laid out by a layout engine;
   emails from a grammar of registers and shapes. Costs our time; buys reproducible bytes,
   no key, no value leaving the machine. Variety is bounded by what we wrote.
2. **A model writes the wording** (through app/llm/gateway.py, placeholders only, values
   filled locally). Buys more varied prose; costs an owner run before generation, output
   that is not reproducible byte for byte, and one more thing to check for leaks. The
   grammar already gives 12 register/shape combinations.
3. **Public scanned documents** (real invoices or FIRs). Real degradation, but real
   personal data, licences unclear, no labels. Rejected.

## Decision

Option 1. Reproducibility and no data leaving the machine decided it; the model can still
be added for prose later (W162 stays partly open). Definitions behind the numbers:

- **Values** (W148): names from eleven Indian naming traditions in several patterns
  (initials, single names, Singh/Kaur, Mohd.), six address layouts, mobiles in eight
  writings, plates (incl. BH series, three-letter series, missing zero padding), 17-character
  VINs with Indian maker codes, IFSC, account lengths per bank, PAN, Verhoeff-valid Aadhaar,
  licences, UPI, five policy-number layouts. Email domains are RFC 2606 example domains.
  Values live only under git-ignored data/; the repository commits counts, value shapes
  (letters as A, digits as 9) and a small sample written with the canary identity.
- **Scan levels**: L0 clean render, L1 mild (1° skew, light blur, stamp in the margin, 30%
  of filled-in values handwritten), L2 moderate (2.5°, faded, stamp over text, spine shadow,
  one fold, 112 dpi, JPEG 55, 60% handwritten), L3 severe (4°, contrast 0.5, stamp over the
  values, two folds, 82 dpi, JPEG 35, all values handwritten). Handwriting is simulated by
  per-glyph jitter of Vera Oblique, portable but cleaner than real handwriting.
- **OCR metrics**: character error rate on whitespace-normalised text; a field is read when
  the OCR text holds the printed value ignoring case and spaces.
- **Recall**: each value in one sentence through the real pipeline
  (tokenise_for_measurement_only), undeclared (recognisers only) and declared (the claim's
  canonical value as a known value), as written and with one or two OCR-like misreads.
  `leaked` = half or more of the value's letters and digits left in clear; `partly_masked`
  is reported apart; `refused` (fail closed) is not a leak. The sentences were written for
  this measurement, apart from the recognisers.

## Consequences

- W144, W146, W147, W148 and W162 get measured numbers; the protected leakage tests and
  canaries are unchanged (canaries stay the leak proof, ADR-020).
- The numbers are on synthetic data made realistic, not production data, and must be shown
  so. Our grammar and layouts bound the variety; real handwriting, real stamps and
  photographed (not scanned) documents are not covered.
- Recall misses found here are reported, not fixed in this change (a follow-up touches the
  recognisers, a red-line control).
