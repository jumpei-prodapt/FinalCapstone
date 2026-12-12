---
id: ADR-026
title: Document content at rest - tokenised page text, keyed-MAC fingerprints, originals encrypted behind an opaque reference
importance: high
criteria: [red_line_control, hard_to_reverse]
decided_by: ai
status: proposed
date: 2026-12-12
sources:
  - PLAN.md section 2.1 (originals stored encrypted in zone A; only tokenised data leaves it)
  - docs/adr/ADR-002-deterministic-tokens.md, docs/adr/ADR-016-idempotency-keys.md
  - app/privacy/tokens.py (Tokenizer.mac, "an unkeyed hash of personal data is guessable")
  - app/models.py (Document, DocumentPage, ExtractedFact)
revisit_when: The human chooses the storage option, or the production store (Azure) is designed
---

## Context

M1 receives emails, transcripts, scans and photos. Red line 1 forbids clear sensitive data
outside the encrypted vault. The task and PLAN 2.1 already fix three points, which the schema
follows: no column holds clear document text (page text and fact values are tokenised); the
duplicate fingerprint is a keyed MAC (`Tokenizer.mac`), not an unkeyed hash; the original is
kept encrypted and the business tables hold only an opaque `documents.storage_ref`.

Still open, and needed by the intake task, not by this schema: where the encrypted original
lives and with which key. The schema works with every option below.

## Options

- **A. Encrypted blob table in the same database** (`document_originals`: document_id,
  ciphertext). Written in the same transaction as the document row, so a document is never
  recorded without its original ("no lost documents"); one store to protect and back up
  (PLAN 3); the existing database leak scan covers it. Costs database size (about 2,100
  photos plus scans).
- **B. Encrypted files on local disk**, `storage_ref` = file name. Small database; but the
  file and the row can drift apart (a crash between the two loses or orphans a document),
  and the folder is a second place to protect and to exclude from the submission zip.
- **C. Reuse `vault_entries`**. No new table; but the vault is keyed by token and built for
  short values, and mixing large blobs into it makes the key and retention rules harder.
- Key: the vault's Fernet key (nothing to add) or a separate document key (a stolen vault key
  then does not open documents; needs a new setting in `app/config.py`).

## Decision

Proposed, waiting for the human. Recommendation: A, with a separate document key from the
settings (Key Vault in production, ADR-019), in production replaced by Azure Blob Storage
with a customer-managed key behind the same `storage_ref`.

## Consequences

Until decided, intake can store `storage_ref` but not the original itself. Any option keeps
`storage_ref` opaque: it never contains content, a name or a plate.
