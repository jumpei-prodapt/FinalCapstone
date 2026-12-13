---
id: ADR-078
title: Investigation notes are read only by investigators through their own route; they are never indexed, summarised, sent to a model or cited
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the S7 spec-copilot-traces session on 2026-12-13, choosing "Investigator route only (Recommended)" from the options as written in this ADR
date: 2026-12-13
sources:
  - "harness/required.yaml NEG-FRAUD-NOTES (adjusters outside the investigation unit cannot get fraud notes via search, summaries or citations)"
  - "app/investigations.py (only the investigator opens a case)"
  - "app/search.py (searches document_chunks of attached documents only)"
  - docs/adr/ADR-075-copilot-contract.md
  - docs/adr/ADR-076-document-summary.md
revisit_when: Investigators ask for copilot help on their notes, or a role outside the unit needs a note's outcome
---

## Context

Investigators write suspicions about people and garages. If an adjuster could read them,
the adjuster could tip off a claimant, and an unproven suspicion could colour a claim
that is not under investigation. The id asks that notes do not reach other roles through
search, summaries or citations; the copilot is one more path.

## Options

1. **Notes only through the investigator's route, never to a model (recommended).**
   `POST /investigations/{case_id}/notes` and `GET /investigations/{case_id}/notes`,
   investigator only. Notes are tokenised on write like free text, kept in their own
   table, never chunked or embedded, never a copilot tool result, never a summary input,
   never a citation target, for any role. Buys: one place to check; nothing for the
   model to repeat. Costs: an investigator gets no copilot help on notes.
2. **Notes searchable and in the copilot for investigators only.** Every search, summary
   and copilot path filters by role. Costs: every path must filter correctly forever, a
   shared index mixes notes with documents, and the model sees suspicion text.
3. **Notes visible to the claims manager too.** Costs: wider than "investigation unit".

## Decision

Accepted: option 1. The contract the tests pin:

- `POST /investigations/{case_id}/notes` `{"text": "..."}` (1 to 4000 characters):
  investigator only, 201 `{note_id, case_id, author, created_at}` (no text); audit row
  `investigation.note_added` naming the note. The stored text is tokenised.
- `GET /investigations/{case_id}/notes`: investigator only, 200 list of `{note_id,
  author, created_at, text}` (tokenised text).
- Any other role: 403 `role`, an audit row `investigation.note_add` or
  `investigation.note_view` with reason `role` (named like `investigation.open`), and a
  body that carries the code only. The role is checked before the case is looked up, so
  an unknown case id answers 403 too and confirms nothing.
- Notes never appear in `/claims/{id}/search` results, embedder inputs, copilot prompts
  or answers, summary prompts or points, citations, or any claim, document, coverage or
  fraud-signal response.

## Consequences

The check is easy to state and test: a marker written in a note appears in no response
or model input except the investigator's notes route. The case's existence and its hold
on payouts stay visible to adjusters, as today.
