---
id: ADR-004
title: OCR (Tesseract) and embeddings run locally; vectors of tokenised chunks live in PostgreSQL with pgvector
importance: high
criteria: [red_line_control, external_commitment]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-llm-coverage session on 2026-12-12 (everything local, pgvector; as recommended)
date: 2026-12-12
sources:
  - PLAN.md 2.1 (OCR local, embeddings checked), section 3 (PostgreSQL 16 + pgvector; local sentence-transformers-class model; Tesseract)
  - docs/adr/ADR-019-production-platform-azure.md (only OpenAI's India inference leaves our boundary)
  - docs/adr/ADR-014-sqlite-fast-loop.md (SQLite in make check, PostgreSQL in CI)
  - docker-compose.yml and .github/workflows/ci.yml (image pgvector/pgvector:pg16)
  - "command: tesseract --version (tesseract 5.5.5 on the owner's Mac, 2026-12-12)"
  - "command: tesseract stdin stdout < a page rendered by Pillow with the CL-30418 policy number, registration and date (all read correctly, 2026-12-12)"
revisit_when: OCR accuracy on the generated scans misses the extraction target, a local embedding model cannot run in the CI time budget, or the vector count outgrows one PostgreSQL instance
---

## Context

Raw documents hold clear personal data. An external OCR or embedding API would be another
place that data goes. The leak tests for vectors (LEAK-VECTOR) need to know where chunks
and their metadata are stored, and CI needs OCR to test scans linked by their content
(ADR-027 follow-up).

## Options

- OCR: **Tesseract, local (recommended)**; PaddleOCR (better on noisy scans, heavier, Python
  3.13 support uncertain); a cloud OCR API (Azure Document Intelligence: best quality, but
  raw documents leave zone A).
- Embeddings: **a small local model (recommended)**; a hosted embedding API (no model to
  run, but tokenised text leaves for one more provider and search stops when it is down).
- Vector store: **PostgreSQL with pgvector (recommended)**, one database to protect and
  back up, same transaction as the documents; a separate store (Qdrant): one more system
  holding claim text.

## Decision

- OCR runs in-process with Tesseract on the original inside zone A; its text is tokenised
  before it is stored (ADR-026, ADR-028). CI installs `tesseract-ocr` in the jobs that
  run tests; developers install it locally (`brew install tesseract`).
- Embeddings are computed locally by a small model with **384 dimensions**, and only from
  tokenised text, through the gateway's checks (ADR-003). Which model and library (for
  example bge-small-en-v1.5 through fastembed, or all-MiniLM-L6-v2 through
  sentence-transformers) is the implementation's decision, recorded in its own ADR after
  the wheels and licences are checked by running them.
- Chunks live in a table in the main database: claim id, document id, page number, chunk
  number, tokenised text, embedding (pgvector `vector(384)` on PostgreSQL; JSON or bytes on
  SQLite, searched by brute force in the fast loop), model version. The leak tests scan
  every row of every table, so chunk text and metadata are covered.
- In tests the embedder is a deterministic fake (ADR-003); the real model runs in the
  evaluation and the demo.

## Consequences

- Nothing but OpenAI's inference leaves our boundary (ADR-019).
- OCR quality on the generated low-quality scans is weak (the low-confidence variant reads
  as noise), so a page with low OCR confidence must send its facts to review.
- The embedding model adds a download and memory to the demo image; CI avoids it with
  the fake.
- SQLite search is brute force: fine for the test loop, not a performance measurement.
