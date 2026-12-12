---
id: ADR-036
title: Intake schema details - kind mapping, waiting documents without a claim, warnings table, text-layer PDFs as read scans
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
sources:
  - docs/adr/ADR-026-document-content-at-rest.md (option A, accepted)
  - docs/adr/ADR-027-intake-formats-and-linking.md (accepted)
  - app/models.py (Document, DocumentOriginal, DocumentWarning), app/domain.py (IntakeKind)
  - "command: uv run pytest tests/integration/test_m1_schema.py tests/integration/test_intake_storage.py"
revisit_when: Extraction classifies documents (estimate, invoice, police report), or migrations replace create_all
reviewed: false
---

## Context

The M1 schema (PR #7) was written before the intake contract (ADR-027): `documents.claim_id`
was required, there was no link state, warning or perceptual hash, and the API kinds
(`email`, `transcript`, `document`, `photo`, `form`) did not match the schema's source formats.
ADR-026 left the key handling of the originals table to the intake task.

## Options

- Extend the existing tables (nullable `claim_id` with a check that ties it to `link`, a
  warnings table, a hash column), mapping API kinds onto the existing enums.
- A separate inbox table for waiting documents, moved into `documents` when linked: two
  places to scan and to keep consistent, and citations would need both.

## Decision

Extend the tables:

- `documents.claim_id` is nullable; `documents.link` is `attached | needs_review`, checked
  `attached` exactly when a claim is set. `perceptual_hash` only on photos (checked).
  `filename_tokenised` holds the upload's file name only through the free-text tokeniser.
- `document_warnings` (document, code, other claim): codes only, no text.
- API kind to source format: `email` email, `transcript` transcript, `document` scan, `photo`
  photo, `form` json. Document kind: email, call_transcript, other (until classified), photo,
  claim_form.
- A PDF with a text layer is a scan whose text is read (`ocr_status` done, no confidence), so
  the existing rule "only scans have an OCR status" still holds; a scan without Tesseract is
  `pending`, an unreadable one `failed`.
- `document_originals` (storage_ref, document_id, Fernet ciphertext) is written with the row.
  The key is `Settings.document_key` (`DOCUMENT_KEY`, required by `from_env`, must differ from
  the vault key). Settings built in code without it get a random key per process: originals
  then cannot be read after a restart, which fails closed. `storage_ref` is `orig-` and a
  random hex id, never a name or content.
- The same bytes again on the same claim return the stored document (200), as the unique
  fingerprint per claim already requires; under another kind they are refused (409
  `document_exists_with_other_kind`), and a resend fills in pages that could not be read
  before (OCR pending, text withheld). One file and one kind per upload (422 otherwise); an
  empty `claim_id` field counts as absent; a file name over 255 characters is refused.
- One claim per incident is a unique constraint on the claims table (policy token, plate
  token, incident date), so ADR-027's content duplicate also holds under concurrent intake
  (PM decision, 2026-12-12, within ADR-027). `claims.location` is `Text`: a location with
  values replaced by tokens can exceed the form's 200 characters.
- Text is fail-closed per document: if any page cannot be tokenised, no page text is kept
  and the content is not used to link.

## Consequences

No migration: `create_all` builds the new columns, so an existing database must be recreated
(W19). Waiting documents are linked by nobody yet (W22). A document of kind `other` must be
classified before coverage can name it as a missing estimate or police report.
