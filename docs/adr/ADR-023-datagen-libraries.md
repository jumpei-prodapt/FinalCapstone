---
id: ADR-023
title: The data generator draws with Pillow and reportlab, checked with pypdf, as dev dependencies
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
sources:
  - scripts/datagen/
  - "command: make check (tests/unit/test_datagen.py)"
revisit_when: The application needs one of these at run time, or the generator output stops being repeatable
reviewed: false
---

## Context

The generator must write photos, a scan PDF without a text layer and a paged policy PDF, with
the same bytes on a re-run.

## Options

- Write PDF and JPEG by hand: no dependency, much code.
- Pillow (images, scan PDF), reportlab (text PDF with an invariant mode), pypdf (tests read it back).

## Decision

The second option, in the dev group only: it is test tooling, not part of the service.

## Consequences

Binary outputs are repeatable on one machine and library version; byte equality across platforms
is not claimed, so CI compares only the text fixtures with the generator.
