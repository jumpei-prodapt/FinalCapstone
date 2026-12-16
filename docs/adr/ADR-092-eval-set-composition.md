---
id: ADR-092
title: What the gated evaluation set holds - one database per claim, two document packs per generator claim, text formats only (no scans, no photos)
importance: high
criteria: [presented_claim, spec_change]
decided_by: human
status: accepted
date: 2026-12-13
approved_in: Owner in chat in the spec-eval-gate session on 2026-12-13, choosing "As proposed (recommended)" from the options as written in this ADR
sources:
  - "app/intake/forms.py duplicate rule: a second form with the same policy, registration and incident date is linked to the first (claim.duplicate_linked, same_incident)"
  - ".github/workflows/ci.yml: Tesseract is installed in the security job only, not in ai-quality"
  - "scripts/datagen/claims.py (10 claims, every claimant the canary identity)"
  - "command: uv run python -m harness.eval_cases --check"
revisit_when: Scanned-document accuracy is needed as a presented number, the damage stage gets evaluation cases, or the generator grows past 10 claims
---

## Context

The generator (data gen v1) has 10 claims, and each task needs at least 30 cases. Every
generated claimant is the canary identity, so two packs of the same claim look like one
incident to intake. CL-30418's scan needs OCR, which the ai-quality job does not install,
and OCR output changes between Tesseract versions, which would change the prompt and make
the recording stale (ADR-090).

## Options

1. **As proposed (chosen).** Each claim runs in its own fresh database, so each case is
   judged alone. Each generator claim is run twice, with the estimate and the claimant's
   email, and with the estimate alone (labels unchanged: the generator's labels do not
   depend on the pack); CL-30418 once more with the generator's own email and transcript.
   Ten hand-checked claims (eval/hand_checked.json) add the edge cases. Formats: email,
   transcript, PDF with a text layer. Photos are not uploaded. Costs: scanned-document
   accuracy and the damage stage are not measured; the generator's packs repeat facts.
2. **Include scans.** Install Tesseract in the ai-quality job (a workflow change) and add
   CL-30418's scan. Buys a scanned-format number; costs a recording tied to one OCR
   version.

## Decision

Option 1: the recording stays reproducible and the CI job stays as it is.

## Consequences

- 31 claims: 48 extraction cases (153 labelled fields), 31 coverage cases (21 unclear,
  5 met, 5 not_met), 45 citation cases. `python -m harness.eval_cases --check` keeps
  eval/cases.json in step with its sources.
- Scanned PDFs, photos and the damage stage are outside the gate (docs/weaknesses.md).
- The same-photo edge case (CL-30502) is checked at claim level only: the coverage answer
  must not change because a photo is reused.
- Amended by ADR-104 (owner, 2026-12-14): the set grew to 53 claims, with 92 extraction,
  53 coverage and 92 citation cases (`eval/cases.json`), adding wordings and perils
  beyond collision; the figures above are the record of the first set.
