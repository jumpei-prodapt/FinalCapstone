---
id: ADR-024
title: Ground-truth labels live in a separate SQLAlchemy metadata that the app never creates or reads
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - PLAN.md section 2.5 (ground-truth labels isolated in an evaluation table)
  - app/models.py (EvalBase, EvalClaimLabel)
  - "command: uv run --frozen pytest tests/unit/test_m1_schema.py"
revisit_when: Evaluation needs per-condition or per-field labels in the database, or labels must sit in a separate database
---

## Context

The PDF puts `gt_fraud` and `gt_coverage` on the claims table, marked evaluation only. If
search, tools, prompts or the recommendation could read them, the metrics would measure a
leak instead of the system.

## Options

- Columns on `claims`: as in the PDF; every query on claims can see them.
- A table in the same metadata (`Base`) without foreign keys: the app's `create_all` creates
  it and any model can join it.
- A separate declarative base (`EvalBase`) in the same database: the app's `create_all`
  never creates the table, no business table can hold a foreign key to it, and a test fails
  if any app module other than `app/models.py` names it.
- A separate database: strongest, but metric queries can no longer join claims and labels.

## Decision

A separate declarative base, table `eval_claim_labels` (claim_id, gt_fraud, gt_coverage,
fraud_scenario, label_source), no foreign key in either direction. The evaluation tooling
creates it with `EvalBase.metadata.create_all`.

## Consequences

The README must record the move away from the PDF's claims schema. `gt_coverage` and
`fraud_scenario` are free codes until the data generator fixes their vocabulary. Isolation is
by code structure and tests, not database privileges; production has no labels at all.
