---
id: ADR-030
title: A few modified Roboflow photos (CC BY 4.0) are committed as test fixtures, with attribution
importance: high
criteria: [external_commitment]
decided_by: human
status: accepted
approved_in: Owner in chat on 2026-12-12 ("Keep them", about pull request 8)
date: 2026-12-12
sources:
  - https://universe.roboflow.com/ai-proyect/car-damages-kaggle (CC BY 4.0; checked 2026-12-12)
  - tests/fixtures/synthetic/ATTRIBUTION.md
revisit_when: More dataset images are to be committed, or the dataset's licence changes
---

## Context

Tests need damage photos, CI has no dataset, and the README kept the datasets out of git and the
submission zip.

## Options

- Commit a few modified copies with attribution: realistic tests; we take on the licence terms.
- Draw stand-in pictures: no licence duty, but nothing realistic to blur or assess.

## Decision

Commit the modified copies, attributed in the same folder. The datasets themselves stay out.

## Consequences

The submission zip carries these photos, so `ATTRIBUTION.md` must travel with them.
