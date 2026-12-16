---
id: ADR-041
title: An extracted fact goes to a person when the model's confidence is below 0.8, when the confidence is unusable, or when OCR read its page with confidence below 0.8
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the I4 extraction-coverage session on 2026-12-13 (0.8, as recommended)
date: 2026-12-13
sources:
  - docs/adr/ADR-034-extraction-coverage-api.md (the threshold is set by the implementation between 0.6 and 0.9; an unusable confidence is never accepted unreviewed; low OCR confidence sends facts to review)
  - The assignment PDF, Requirement 2 (low-confidence fields to a human); kept locally, read 2026-12-12
  - tests/acceptance/test_extraction_and_coverage.py (0.35 to review, 0.97 not; missing, "very high" and 1.7 never accepted)
  - "command: grep -n ocr_confidence app/intake/readers.py (2026-12-13: intake never sets it, so the OCR rule has no effect yet; W40)"
revisit_when: The evaluation with the real model (PLAN.md 7.2) gives the share of facts sent to review and the error rate of the facts let through, or intake starts recording OCR confidence
---

## Context

ADR-034 leaves the review threshold to the implementation, between 0.6 and 0.9. It
decides how much adjuster work extraction makes and how many model mistakes pass
without a person, so it is a threshold in the sense of the decision criteria.

## Options

1. **0.8 (recommended).** The middle of the allowed range: a field the model calls
   uncertain goes to a person; well-read fields from clean emails and text-layer PDFs
   pass. The value is not calibrated yet: model confidences are not probabilities.
2. 0.7: fewer reviews, more model mistakes accepted unchecked.
3. 0.9: safer, but most facts from OCR or a real model may wait for a person.

## Decision

0.8, for both rules in `app/extraction.py`: `REVIEW_THRESHOLD` (the model's confidence)
and `OCR_REVIEW_THRESHOLD` (a page's OCR confidence, when intake records one). A
confidence that is missing, not a number (a string, a boolean) or outside 0 to 1 is not
used: the fact is kept with confidence 0 and goes to review, so a person still sees it.

## Consequences

- Review routing works now; whether 0.8 is the right point is measured later (the
  evaluation set with the real model), not assumed.
- The OCR rule waits for intake to record a page confidence (W198; W40 at the time).
- Amended by ADR-139 (owner, 2026-12-16): intake records each scanned page's OCR
  confidence, so the 0.8 rule now fires; it catches only 11 of 69 shadowed L2 scans (W209).
