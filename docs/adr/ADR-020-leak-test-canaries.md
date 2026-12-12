---
id: ADR-020
title: Leak-test canaries cover every sensitive data class; PAN is synthetic, Aadhaar is a UIDAI test UID
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat on 2026-12-12 (approved together with ADR-015, ADR-016, ADR-017 and ADR-020)
date: 2026-12-12
sources:
  - https://uidai.gov.in/916-developer-section/data-and-downloads-section/11350-testing-data-and-license-keys.html (public test UIDs beginning 9999; checked 2026-12-12)
  - presidio_analyzer/conf/default_recognizers.yaml in presidio-analyzer 2.2.366 (Indian recognisers enabled false; checked 2026-12-12)
  - "command: Verhoeff check of 999941057058 (valid, not a palindrome)"
revisit_when: A new sensitive data class enters the system, or UIDAI withdraws its public test UIDs
---

## Context

Red line 1 tests only see the data classes that have a canary. PAN and Aadhaar, both in the
plan's list, had none, while Presidio's Indian recognisers are disabled by default: a PAN
recogniser left off would have gone unnoticed.

## Options

- Random format-valid values: realistic, but could match a real person's number.
- Values that fail the format or checksum: no collision, but real recognisers ignore them,
  so the tests would not exercise detection.
- A format-valid synthetic PAN, and for Aadhaar a public test UID that UIDAI issues for
  developers (Verhoeff-valid, not a resident's number).

## Decision

The third option: PAN `CNYPC4321K` (holder type P, fifth letter the canary surname's
initial) and Aadhaar `9999 4105 7058`. `eval/canaries.json` lists
`required_data_classes`, and loading fails if any class has no canary.

## Consequences

A class without a canary now fails every leak test at load. No public test range for PAN
was found, so the PAN cannot be proven unissued; it carries no identity in our data. The
undeclared free-text test covers logs, audit details and errors now; storage, responses,
prompts and vectors follow in slice 1 (`LEAK-UNDECLARED-FREE-TEXT`).
