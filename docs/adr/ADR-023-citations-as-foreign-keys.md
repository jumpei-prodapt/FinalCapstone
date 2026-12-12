---
id: ADR-023
title: Coverage and extraction citations are composite foreign keys; a definite result needs evidence
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
reviewed: false
sources:
  - app/models.py (CoverageResult, ExtractedFact)
  - "command: uv run --frozen pytest tests/integration/test_m1_schema.py"
revisit_when: A coverage condition needs more than one evidence citation, or citations must point inside a page (a span)
---

## Context

COVERAGE-CITATIONS needs two citations per condition (clause with wording version and page;
document and page), and COVERAGE-UNCLEAR-WITHOUT-EVIDENCE needs `unclear` when evidence is
missing. A citation to a page that does not exist, to another claim's document or to a clause
of another wording version would be unfaithful, and citing another claim's document would
also show one claimant's data on another claim.

## Options

- Citations as free strings (`evidence_ref = "doc 3 p.2"`, as in the PDF): simple, but the
  database cannot tell whether the cited page exists or belongs to the claim.
- Citations as foreign keys to rows, checked only in the service layer.
- Composite foreign keys: `(evidence_document_id, claim_id)` to the claim's documents,
  `(evidence_document_id, evidence_page)` to `document_pages`, `(clause_id, wording_id)` to a
  clause of the assessed wording version, plus a CHECK that `met` and `not_met` carry evidence.

## Decision

Composite foreign keys and the CHECK. The database refuses an unfaithful citation and a
definite result without evidence on both SQLite and PostgreSQL, whatever code writes the row.
One evidence citation per condition; missing documents are child rows of the result. There is
no claim-level coverage verdict: how conditions roll up to a claim is a metric definition and
is left to the coverage task.

## Consequences

Results and facts repeat `claim_id` and `wording_id` so the keys can be checked. Every
document needs page rows (a photo, form or email is one page). The PDF's `evidence_ref` and
`policy_clause` strings are derived from the rows when shown.
