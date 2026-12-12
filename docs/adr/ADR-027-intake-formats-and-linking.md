---
id: ADR-027
title: Non-JSON formats arrive as one multipart upload with a stated kind and are linked to a claim by claim id or by content; a document never opens a claim
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat with the PM session on 2026-12-12 ("推奨どおりで承認", option 2); confirmed by the owner in this session the same day
date: 2026-12-12
sources:
  - The assignment PDF, Requirement 1 (multi-format intake, "the same claim submitted twice must not create two claims") and Operational Resilience (OCR unavailable means documents queued, claims pending, not failed); kept locally, read 2026-12-12
  - PLAN.md 2.5 (the two kinds of duplicate) and 2.2 (duplicate checks are deterministic, no LLM)
  - tests/acceptance/test_intake_formats.py, tests/acceptance/test_intake_duplicates.py
  - "command: uv run --frozen python -c 'import python_multipart' (fails on main on 2026-12-12: FastAPI needs the python-multipart package to read form data)"
  - "command: which tesseract (not found on 2026-12-12; OCR cannot run in the test loop yet)"
revisit_when: Extraction (LLM) can fill a claim from an email or transcript, or a channel needs to open claims without a person (catastrophe mode)
---

## Context

M1 needs intake of emails and transcripts (EML and text), damage photos (JPG) and police
reports, estimates and invoices (PDF and scanned images) next to the JSON web form, and
both kinds of duplicate in PLAN.md 2.5. The acceptance tests are written first, so the
API they use has to be fixed now. It has to work without an OCR engine or an LLM in the
test loop, and the matching has to be deterministic.

## Options

1. One route per format (`POST /claims/email`, `/claims/photo` ...), the format inferred
   from the content type. Simple to read, but a JPEG can be a photo or a scanned estimate,
   and every new format adds a route.
2. One upload route for every non-JSON format, the sender stating the kind; the claim
   given by the sender when it knows it, or found from the content. Recommended.
3. Every document opens a claim (FNOL by any channel) and duplicates are merged later.
   Matches the "four formats, one claim" wording most literally, but a claim opened from
   an email has no incident date, type or estimate until extraction exists, and merging
   claims afterwards is harder than not splitting them.

## Decision (proposed)

Option 2. The contract the tests use:

- `POST /intake/documents`, multipart/form-data: `kind` (`email` = message/rfc822 or text,
  `transcript` = text/plain, `document` = PDF, JPEG or PNG: police reports, estimates,
  invoices and scans, whose text comes from the PDF text layer or else OCR, `photo` =
  JPEG), `file`, optional `claim_id`. Header `Idempotency-Key` required (400 without);
  same key and same body replays (200, same `document_id`), same key with another body is
  409 `idempotency_key_reused_with_different_request`. Intake roles only. Unknown kind 422;
  a `claim_id` that does not exist 404 `claim_not_found`, nothing stored.
- Response 201: `document_id`, `kind`, `claim_id` (or null), `link` (`attached` |
  `needs_review`), `warnings` (list of `{code, claim_id}`).
- Linking, deterministic, in this order: the `claim_id` the sender gave; else the content:
  claims whose policy number and registration appear in the text (compared as tokens),
  and among them the one whose incident date appears in the text (day first: "1 December
  2026", "1st of December 2026", "01/12/2026"). Exactly one such claim: `attached`.
  Otherwise (two candidates, no date, no match): `needs_review`, linked to nothing.
- A document never opens a claim; claims are opened by the form (`POST /claims`).
- `POST /claims`, in this order: idempotent replay; a claim id that exists is 409
  `claim_exists` (unchanged); the same policy number, registration and incident date as a
  claim is a content duplicate: 200 `{claim_id: <existing>, status, created: false}`, and
  the submission is kept on that claim as a document of kind `form`; otherwise a new claim.
- The same picture (a perceptual match, not bytes: a re-saved copy counts) already on
  another claim: the photo is attached where the sender put it, both claims stay, and the
  response carries the warning `{code: photo_reused, claim_id: <other claim>}`, also shown
  by `GET /documents/{id}`.
- Reads: `GET /claims` (the claims, at least `claim_id` and `status`),
  `GET /claims/{claim_id}/documents`, `GET /documents/{document_id}` (with `text`: the
  document's readable text, tokenised; an email's subject and body; null for a photo).
- Originals are kept encrypted (Zone A). Tokenised text is what the API returns.

## Consequences

The tests need neither OCR nor an LLM: scans and photos are linked by the claim id the
sender gives, emails and transcripts by identifiers the recognisers find (ADR-028). The
implementation adds python-multipart, a PDF text reader and a perceptual hash (and Pillow).
An email or a call that is the first report of an accident waits for a person, who opens
the claim; there is no endpoint yet to link a waiting document (docs/weaknesses.md). A
report without a policy number, or with a date in another form, also waits. Existing tests
that file a second claim for the same car on another date keep passing, because the date
differs.

Follow-up decided with the approval (2026-12-12): in wave 1 the intake implementation (I2)
adds an acceptance test that links a scan sent without a claim id by its OCR text, and CI
installs Tesseract (a .github change, so a Spec-Change). An API for a person to open a claim
from, or link, a waiting document is P1.
