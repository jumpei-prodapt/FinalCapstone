---
id: ADR-076
title: An injury document's summary goes only to the injury handler; every point cites read pages and unread pages are listed, never filled in
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the S7 spec-copilot-traces session on 2026-12-13, choosing "Injury handler only (Recommended)", "Declared at upload (Recommended)" and "Add the id (Recommended)" from the options as written in this ADR; after the multi-review, in the same session, "Every route (Recommended)" for medical-report text, "Still list proposals (Recommended)" for held answers, and "Re-check user per tool", "One proposal per run" and "Fixed unknown-tool name" for the copilot
date: 2026-12-13
sources:
  - "PLAN.md section 8 Q4 (CL-29915, a 30-page injury file: a summary with page citations only the injury handler sees; unread pages and unknowns stated; failure: a general adjuster gets the same summary, or unread pages are filled in)"
  - "app/models.py DocumentPage (ocr_status and text_tokenised per page)"
  - "app/intake/readers.py (a PDF page with no text layer and no image is FAILED)"
  - "app/domain.py DocumentKind.MEDICAL_REPORT, Role.INJURY_HANDLER"
  - "app/llm/gateway.py PURPOSES (summary is already a purpose)"
revisit_when: Another document kind needs its own audience, or OCR confidence per page is recorded (W40)
---

## Context

Q4 asks for a page-cited summary of a long injury file that only the injury handler can
read, with pages that could not be read stated rather than invented. Nothing today marks
a document as an injury document: intake stores every scan as `other`.

## Options

Who may get the summary of a `medical_report`:

1. **Injury handler only (recommended).** Matches Q4 word for word; the claims manager
   or committee who need it ask the injury handler. Costs: no oversight read.
2. **Injury handler and claims manager.** Buys: a supervisor can check. Costs: a wider
   audience for health data than Q4 states; harder to explain under the DPDP Act's
   purpose limit.

How a document becomes an injury document:

A. **Declared at upload (recommended).** `POST /intake/documents` takes an optional
   `document_kind` form field from intake staff (`medical_report`, `police_report`, ...).
   Simple and testable. Costs: relies on the sender's declaration; a mislabelled report
   is readable by adjusters (an injury-handler re-labelling step can come later).
B. **Classified by extraction.** Costs: the model decides who may see health data; a
   wrong class leaks it. Rejected for a red-line control.

Requirement id: add `SUMMARY-INJURY-PAGE-CITATIONS` to the functional gate
(recommended), so Q4 is traceable like Q1, Q3 and Q5; or keep it untracked.

## Decision

Accepted: 1, A, and the id. The contract the tests pin:

- `POST /intake/documents` takes an optional `document_kind` form field (a
  `DocumentKind` value). The upload response keeps `kind` as the intake kind sent
  (`document`, `email`, ...) and adds `document_kind`. The declared kind is part of the
  idempotency request, so the same file resent under another kind is a conflict, never a
  silent change of who may read it.
- `POST /documents/{document_id}/summary`. For a `medical_report`, only
  `injury_handler`; anyone else gets 403 `role`, an audit row `document.summary`
  reason `role`, and no summary text. For other kinds, the analysis roles and the
  injury handler.
- A medical report's text goes to the injury handler only, on every route (owner, after
  the multi-review): `GET /documents/{id}` answers 403 `role` to anyone else with an
  audit row `document.view`; the claim's document list still shows it without text; it is
  never chunked or embedded, so no search and no copilot `document_search` finds it, for
  any role; extraction never reads it.
- A page is read when intake read it (`ocr_status` `done`, or `not_required` for an email
  or a transcript) and kept its tokenised text. Only read pages are sent, each as its own
  `third_party_data` block with source `document <id> page <n>`, tokenised (red line 1).
  Other pages (failed, pending, or text not kept) are never sent and are listed in
  `unread_pages`, computed by the system. One model call for a document that fits the
  gateway's limits (the 30-page fixture does); a larger document is W78.
- The model returns `{"points": [{"text": "...", "pages": [n, ...]}]}`. A point with no
  page, or citing any page that is unread or not in the document, is dropped (the model
  cannot fill in a page it never saw); the response counts them in `dropped_points`.
- Response: `{status, reason, document_id, page_count, read_pages, unread_pages, points:
  [{text, pages}], dropped_points}`. Held (202, `points: []`) when the gateway holds.
- Wording that rejects the claim inside a point is handled by ADR-077.

## Consequences

The summary can be shown to the injury handler with each sentence traceable to a page,
and the reader sees which pages were not read. A label typed wrong at upload exposes or
hides a report; W78 records it.
