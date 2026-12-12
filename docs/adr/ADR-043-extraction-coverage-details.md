---
id: ADR-043
title: Extraction and coverage runs are all or nothing, re-runs replace unreviewed facts, and unclear conditions name the catalogue's evidence kinds the claim lacks
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-034-extraction-coverage-api.md (the contract these details fill in)
  - docs/adr/ADR-004-local-ocr-and-embeddings.md (chunks with pgvector on PostgreSQL, brute force on SQLite)
  - "command: uv run pytest tests/integration/test_extraction_coverage_service.py tests/integration/test_m1_end_to_end.py"
revisit_when: Extraction moves to the job queue, people start confirming facts (a review endpoint), or a second incident type gets a catalogue
reviewed: false
---

## Context

ADR-034 fixes the routes and the checks, but leaves details that change what is stored
and what a person sees: what a partly held run keeps, what a re-run does to earlier
facts, which documents an unclear condition asks for, and how search ranks.

## Options

- Held runs: keep the facts of the calls that went through (more work saved), or **keep
  nothing (chosen)**: the response is `facts: []`, as ADR-034's held shape says, and a
  run is easy to reason about. Indexing is part of the run, so a refused embedding holds
  it too.
- Re-runs: add facts each time (duplicates), or **replace the model's facts that no
  person has confirmed or corrected (chosen)**; reviewed facts stay.
- Missing documents: every kind the claim lacks (long, unhelpful lists), or **the kinds
  the catalogue names as evidence for that condition (chosen)**: damage, a photo or a
  repair estimate; period, the policy schedule; licence, a driving licence. Without
  document classification, an uploaded estimate is `other`, so `repair_estimate` is
  listed as missing until classification exists (ADR-034 says the same of licences).

## Decision

As chosen above, and also:

- A fact needs a field code (`[a-z][a-z0-9_]{0,63}`), a value of at most 500 characters
  (a JSON boolean is kept as `true` or `false`) and a page that is a text page of its
  document, otherwise it is dropped.
- The write of a completed extraction run takes the claim's lock (`claims.lock_claim`,
  as payments do), so runs on one claim are written one at a time.
- A rationale is stored with its result (`coverage_results.rationale`), so the stored
  assessment reads the same as the run. It is not shown when the system changed the
  model's answer (a met or not_met downgraded to unclear), when it is empty or over 1,000
  characters, or when, read as a person sees it and in any case, it says reject, deny,
  denial, decline, repudiate or refuse in any form.
- Evidence may be any existing page of a document attached to the claim, a photo
  included. Evidence of the wrong type (a page given as text) fails the reply's schema and
  holds the whole run (`llm_output_invalid`): fail closed, rather than guess.
- An incident type without a catalogue gets the general conditions (period, licence) all
  unclear, without a model call; its assessment records `none` as model and prompt version.
- Search answers 202 `held` when the query cannot be embedded. PostgreSQL ranks chunks by
  pgvector's cosine distance (`<=>`), SQLite by brute force, ties by chunk id; there is no
  vector index yet.
- Loading a wording takes a PostgreSQL advisory lock per product before its overlap check.
- Every run, hold and search writes an audit event with codes only: `extraction.*`,
  `coverage.*` and `search.*` (`completed` or `held`; denials `<stage>.run`).

## Consequences

- A single false positive in one document holds the whole claim's extraction (W42).
- Concurrent runs on one claim wait for each other at the write, not during model calls.
