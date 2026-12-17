---
id: ADR-167
title: A document whose text intake withheld (review F06) counts as unread, derived on read from the stored pages with no schema change; it shows the warning text_withheld, is audited with codes only, and keeps the claim off fast_track
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the withheld-text-unread session on 2026-12-17. First asked to choose between A (a stored warning code), B (a new OCR status) and C (a boolean column), answered "案A 警告コード (推奨)"; then shown option D from the independent advisor review relayed by the PM (derive on read, no schema change; A breaks an existing database), answered "案Dで"; then asked whether to bump the rules version to v5 in the same pull request (a protected-path change), answered "v5 に上げる (推奨)"'
date: 2026-12-17
sources:
  - "app/intake/documents.py _tokenised_pages (fail closed per document, review F06: no page text is kept when any page cannot be tokenised)"
  - "app/intake/readers.py read (email and transcript always give PageText(text, not_required); only a photo gives PageText(None, not_required))"
  - "app/copilot/summary.py (unread pages derived the same way: a read page with no or blank text)"
  - "app/models.py _db_enum (native enum with create_constraint; create_all never alters an existing type)"
  - "command: env -u TEST_DATABASE_URL uv run pytest -q tests/integration/test_withheld_text_unread.py (a transcript with one U+200B: on main fast_track / all_checks_clear with no warning; now standard_review / document_unread, warning text_withheld, one audit row)"
  - "command: uv run python -m harness.eval_gate (output identical to origin/main 7809e71)"
  - docs/adr/ADR-154-fast-track-guards-unread-documents-and-claimant-identity.md
  - "docs/weaknesses.md W112, W320 (plan B: 56 of 120 medical documents stored with no text through F06)"
revisit_when: Intake tokenises page by page (one bad page withholds only itself), or a reader starts giving a non-photo page with no text on purpose
reviewed: true
---

## Context

When a page of a document cannot be tokenised, intake keeps no page text (fail closed,
review F06). The document's OCR status stays `done` or `not_required`, and ADR-154's
guard reads only the OCR status, so the document counted as read. On 2026-12-17 a design
review found, and the PM reproduced, a clear claim staying `fast_track` /
`all_checks_clear` after a transcript with one zero-width space was attached. Nothing told
the uploader and no audit row recorded it. Plan B stores 56 of 120 medical documents and
5 of 320 transcripts this way.

## Options

- **A. A stored warning code `text_withheld` on `document_warnings`.** Visible and
  explicit, but `other_claim_id` must become nullable and the native Postgres enum gains a
  value. There is no migration tool and `create_all` never alters an existing type, so on
  a kept database (Postgres, or SQLite with KEEP=1) the insert fails and the whole upload
  with it; the owner does not want the demo database recreated. It also misses documents
  already stored without text unless backfilled.
- **B. A new OCR status `withheld`.** `READ_OCR` would exclude it with no query change,
  but every reader of `ocr_status` meets a new value, and it is an enum change too.
- **C. A boolean column on `documents`.** A schema change as well, and invisible without
  a separate warning.
- **D. Derive it on read from what is stored** (chosen). A text intake always gives its
  page text and a scan page read by OCR has text; only a photo's page has none. So: the
  document is not a photo and has a page read (`done` or `not_required`) whose stored text
  is NULL or blank. The copilot summary already derives unread pages this way.

## Decision

D, because it needs no schema change, works on databases already kept, and covers
documents stored before this record at once. The rule lives in `app/withheld.py` and is
used by the recommendation (`document_unread`, evidence `{type: document, id,
ocr_status, text: withheld}`) and by the document views (a warning
`{code: text_withheld, claim_id: null}`, derived, not stored). Intake writes the audit row
`document.text_withheld` (reason `text_withheld`, no text) when it stores, or rereads into,
a withheld document. A resend whose text now tokenises fills the pages (review F08), and
the warning and reason go with no further write. Never a rejection.

Invariants, each pinned by `tests/integration/test_withheld_text_unread.py`: photos are
excluded; a transcript with a zero-width space is withheld; a read page with no stored
text is withheld (no backfill needed); a blank transcript counts as withheld (the safe
direction: it says nothing either); a resend that tokenises clears it; a readable
document still fast-tracks.

## Consequences

- The fail-closed path of red line 1 now also fails closed in the recommendation: no
  clear text is kept, and the claim waits for a person.
- Plan B claims with a withheld medical report or transcript (about 56 + 5 documents) no
  longer fast-track. No presented number is a plan-B recommendation count; the eval gate
  output is identical to main.
- The rules version is `recommendation-v5`, as ADR-154 asks for each rule change; the
  protected helper `tests/support/recommendation.py` asserts it (a `Spec-Change:` commit,
  owner approved in chat; W328 fixed).
- A blank page in a read document now counts as unread; a reader that ever gives a
  non-photo page with no text on purpose must revisit this rule.
- Extraction and coverage still complete over the other documents without naming the
  withheld one (as W112).
- `web/` and `ui/` do not show document warnings yet; the warning is in the API.
