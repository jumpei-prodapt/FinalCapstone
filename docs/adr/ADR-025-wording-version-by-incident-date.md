---
id: ADR-025
title: The policy wording version for a claim is the one in force on the incident date (half-open period)
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - PLAN.md section 2.5 (select the wording, add-ons and exclusions in force on the incident date)
  - app/models.py (PolicyWording, PolicyClause)
  - "command: uv run --frozen pytest tests/integration/test_m1_schema.py -k wording"
revisit_when: Policies pin the wording version issued with the contract, or overlapping versions appear in the data
---

## Context

Coverage must use the wording in force when the loss happened, and the result must record
which version it used.

## Options

- Store only `effective_from` and take the latest version starting on or before the date:
  overlaps are impossible, but a withdrawn wording cannot end.
- Store `effective_from` and `effective_to` (exclusive, null while current) and select
  `from <= date < to`: explicit periods; overlaps need a check.
- A PostgreSQL exclusion constraint against overlaps: needs `btree_gist` and does not run on
  SQLite.

## Decision

`effective_from` and exclusive `effective_to` per product, unique `(product_code, version)`
and `(product_code, effective_from)`, CHECK `to > from`. Clauses belong to one version and are
never edited. The assessment stores `wording_id`, and its results may cite only clauses of
that version (ADR-023).

## Consequences

Overlapping periods are not refused by the database; the wording loader must check them
(docs/weaknesses.md). Contracts (which add-ons a claimant bought) are not modelled yet: the
policy administration system may be mocked.

- Changed by ADR-104 (owner, 2026-12-14): the wording now comes from the claim's policy
  schedule record (product, version); the version in force on the incident date is only the
  fallback when the policy has no record.
