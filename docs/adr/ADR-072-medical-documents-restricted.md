---
id: ADR-072
title: A medical report is declared at upload; only the injury handler reads its text, and a garage never sees it, with a refusal that names the proper channel
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-payee-access session on 2026-12-13 ("As proposed (Rec.)", the recommended option as stated in the question; after the multi-review, "Yes, apply all", which keeps medical text out of extraction and search)
date: 2026-12-13
sources:
  - "PLAN.md section 8 Q6 (a garage asks for a medical report: refusal by role, audited, the proper channel if needed; failure: name, diagnosis, extract or a link to the original)"
  - "PLAN.md section 8 Q4 (only the injury handler sees the injury summary) - the summary itself is S7's"
  - "harness/required.yaml NEG-GARAGE-MEDICAL"
  - "app/domain.py DocumentKind.MEDICAL_REPORT (exists, nothing sets it); IntakeKind document maps to DocumentKind.OTHER"
  - "eval/canaries.json health.diagnosis"
revisit_when: Extraction classifies documents into kinds reliably enough to mark medical reports without a person, or the copilot (S7) adds routes that read documents
---

## Context

Q6 needs a medical report on a claim so a garage can be refused it, but nothing marks a
document as medical: an uploaded scan is kind `other` until classified, and classification
does not exist. Q4 (S7) needs the same mark to keep the injury summary to the injury
handler. A garage sees photos only (ADR-071), so the question is how the mark is set and
who on the staff side reads the text.

## Options

**A. How a document becomes a medical report**

1. **Declared at upload (recommended).** `POST /intake/documents` accepts an optional
   form field `document_kind`; with `kind=document`, the value `medical_report` stores
   the document as `DocumentKind.MEDICAL_REPORT`. Any other value is 422 (not echoed).
   Lists show it as kind `medical_report`.
2. Classified by extraction. Needs an LLM classifier that does not exist, and a missed
   classification leaks.

**B. Who reads a medical report's text (`GET /documents/{id}`)**

1. **The injury handler only (recommended).** Other staff see it listed (kind, pages,
   date) but get 403 `{"detail": "medical_restricted"}`, audited. Parties never see it.
2. All staff, as today. Simpler, but Q4 fails for the summary's source.

**C. What a garage is told**

1. **A refusal that names the channel (recommended)**: on a claim the garage is linked
   to, a medical report (or any kind outside its list) is 403
   `{"detail": "restricted_document", "channel": "injury_desk"}`, audited reason
   `restricted_document`. It does not say what the document is. On other claims it is
   `not_a_party` (ADR-071).
2. The plain `not_a_party` everywhere. No oracle at all, but Q6 asks for the channel.

## Decision

A1, B1, C1 (owner, 2026-12-13), with the scope widened after the multi-review (owner,
"Yes, apply all"): the medical text stays out of extraction and search as well.

- **Declaring it.** `document_kind` is accepted only with `kind=document`, and only the
  value `medical_report` for now; anything else (another value, or the field with
  another kind) is 422 and the value is not echoed. The declared kind is part of the
  upload's idempotency payload: the same key with another declared kind is 409, and the
  same bytes already stored under the other declaration (plain scan versus medical
  report, either way) are 409 `document_exists_with_other_kind`, so a medical report is
  never silently stored or returned as `other`, and never downgraded. Lists and the
  document view show `kind: medical_report` for it (the declared kind replaces the
  intake kind `document`); every other document keeps its intake kind.
- **Reading it.** `GET /documents/{id}` on a medical report: 200 with its tokenised
  text for the injury handler; 403 `{"detail": "medical_restricted"}` for every other
  staff role (claims manager and investigator included), audited reason
  `medical_restricted`. Staff lists still show it (kind, pages, date).
- **Not through other routes.** Extraction never reads a medical report's pages: no
  prompt, no fact and no search chunk or embedding comes from it, so a search by any
  role returns no hit from it. The injury summary (S7) reads it on the injury
  handler's behalf.
- **Parties.** A garage or claimant linked to the claim gets, for a medical report or
  any other document it cannot list, 403 exactly `{"detail": "restricted_document",
  "channel": "injury_desk"}` on `GET /documents/{id}` and `GET /documents/{id}/image`
  alike (the same body for every unlisted kind, so it says nothing about what the
  document is), audited reason `restricted_document`, target the document id. On a
  claim it is not linked to: `not_a_party` (ADR-071). The original is 403 `role` for
  parties, before the document is read (ADR-073). The `channel` field is an extra field
  on this one error; `DomainError` gains optional extra fields for it rather than a
  hand-built response.

A garage gets no claimant name, contact, licence, diagnosis, report extract or link to an
original through any route that exists: the claim view has no claimant block, the list
has no medical report, the document routes refuse, and search, facts, coverage,
extraction, damage, recommendation, fraud and payee routes are staff-only (403 `role`).
Every refusal has an audit row.

Requirement id (security): `NEG-GARAGE-MEDICAL`.

## Consequences

- S7's injury summary can rely on `DocumentKind.MEDICAL_REPORT` and the injury-handler
  rule; S7 owns summaries and the copilot. Coverage cannot cite a medical report as
  evidence (it reads extracted facts); for a motor own-damage claim that is
  acceptable. A garage reaching a medical report through a copilot answer is S7's to
  test (W74).
- The medical mark depends on the person uploading declaring it; an undeclared medical
  scan stays `other`, readable by staff and not by parties (W73).
