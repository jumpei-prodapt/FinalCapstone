---
id: ADR-087
title: A summary with no read page asks no model; a document over 200,000 characters is held, not cut; at most 50 points
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-076-document-summary.md (one model call per document; a larger document is W78)
  - "app/llm/gateway.py (no size limit of its own; MAX_MESSAGES only)"
  - "command: uv run pytest tests/integration/test_copilot_service.py -k summary -q"
revisit_when: Long documents are summarised in parts (W78)
reviewed: false
---

## Context

ADR-076 fixes the summary's audience and citations but not three edges: a document with
no readable page, a document too long for one call, and a reply with very many points.

## Options

For a long document: (1) hold it as `document_too_large` (chosen), or (2) send the first
pages that fit. Option 2 returns a summary that looks complete but is not, and the unread
list would not show the pages left out.

## Decision

- No read page: `completed`, no points, no model call; every page is in `unread_pages`.
- Read text over 200,000 characters: `held`, reason `document_too_large`, 202, unread
  pages still listed. The 30-page fixture is far below it.
- Points past the 50th, and points over 1,000 characters, are dropped and counted.
- A refused, held or completed summary has its audit row: `document.summary` (denied),
  `document.summary_held` (reason), `document.summarised`, each naming the document.
- A document not attached to a claim (needs review) can be summarised by the same roles,
  as it can be read through `GET /documents/{id}`.

## Consequences

Very long files get no summary until W78's chunked summary exists (W90).
