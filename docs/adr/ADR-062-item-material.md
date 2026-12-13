---
id: ADR-062
title: An item's material comes from a parts catalogue the claims manager loads; an unknown one is reserved at no depreciation, marked provisional with the amount at stake, and is never fast-tracked
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-recommendation-reserve session on 2026-12-13 ("推奨案のとおり" to the recommended option as stated in the question; the multi-review clarifications approved in the same session ("Approve all four"))
date: 2026-12-13
sources:
  - "tests/fixtures/synthetic/policy/motor_package_2026_1.json (OD-3: 50% rubber, plastic and nylon; 30% fibre; metal by vehicle age)"
  - docs/adr/ADR-051-fraud-check-storage-and-inputs.md (estimate items are matched by a keyed MAC of their normalised name)
  - "PLAN.md 2.2 (the reserve is deterministic, not LLM)"
  - tests/acceptance/test_reserve.py
revisit_when: Estimates arrive with part codes, or adjusters need to classify a line themselves
---

## Context

OD-3's rate depends on what a replaced part is made of, and a garage estimate says only
"rear bumper assembly". The reserve must not be silently too low or too high when the
material is not known. The rule must be deterministic (no model).

## Options

1. **A parts catalogue the claims manager loads (recommended):** `PUT
   /reference/part-materials` with `{version, materials: {item: material}}`, material one
   of `labour, rubber, plastic, nylon, fibre, metal, glass` (anything else 422); 201 new
   version, 200 the same version with the same content again, 409
   `materials_version_exists` for the same version with other content; the latest version
   is used. A sensitive value in an item name or the version is refused (422
   `sensitive_value_in_reference_data`, not echoed, nothing stored), as for the rates.
   Audit `part_materials.loaded` once per new version; a refused load
   `part_materials.load` (denied, `role`). Claims manager only. Items match by the same normalised name as
   the market rates (ADR-051). Reference data, versioned and audited; no per-claim work.
2. An adjuster classifies each line of each claim. Accurate for odd items, but more API,
   and every claim waits for a person.
3. The model classifies the line. Rejected: the reserve is deterministic (PLAN 2.2).

When a line's depreciation cannot be resolved (item not in the catalogue, or a metal part
and the schedule has no first registration date) and zero depreciation does not apply:

1. **Upper bound, provisional, never fast-tracked (recommended):** the line gets no
   depreciation, `material` null (or `metal` with a null rate), its line number is listed
   in `unresolved_lines`, `depreciation_unresolved` gives the most that could still be
   deducted (50% of each such line, rounded half up per line, counted before the IDV cap
   and the deductible, so it is the amount at stake, not a promise that the reserve would
   fall by it), the reserve's status is `provisional`, and the
   recommendation gets `reserve_provisional` (ADR-060). Never under-reserved, and the
   possible over-reserve is a stated figure.
2. Lower bound (50%): never over-reserved, but under-reserving is the worse error for a
   reserve.
3. No reserve until resolved: a claim with one odd line would have none at all.

## Decision

Option 1 and option 1 (owner, 2026-12-13). With zero depreciation the
material does not matter: no line is unresolved and the reserve is `final`.

Requirement id (functional): `RESERVE-MATERIAL-UNKNOWN-PROVISIONAL`.

## Consequences

- A new item name needs a catalogue update by the claims manager before its claim can be
  final; until then the claim goes to standard review with the amount at stake shown.
- A garage that renames items gets every line unresolved (as W50 for the rates).
- No per-claim override yet (W61).
