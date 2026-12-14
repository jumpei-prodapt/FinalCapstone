---
id: ADR-089
title: Reading a case's notes is audited; an investigator asking for an unknown case gets 404
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-078-investigation-notes.md (the notes contract)
  - "command: uv run pytest tests/access_negative/test_fraud_notes.py tests/integration/test_copilot_service.py -k 'notes or case' -q"
revisit_when: Notes get edits, deletions or attachments
reviewed: false
---

## Context

ADR-078 fixes who reads and writes notes and that they never reach a model. Two details
were left: whether a read is audited, and what an investigator gets for an unknown case.

## Options

Auditing reads: (1) audit each read (chosen) or (2) audit writes only. Notes hold
suspicions about people; who read them matters as much as who wrote them.

## Decision

- An allowed read writes `investigation.notes_viewed` (target the case id, the claim's
  id); a write writes `investigation.note_added` (target the note id).
- The role is checked first (403 `role` for everyone else, whatever the case id); an
  investigator asking for a case that does not exist gets 404 `case_not_found`.
- A note is tokenised with the claim's known values and the recognisers
  (`tokenise_free_text`, stage `investigation.note`); a text that cannot be tokenised is
  refused (422) and nothing is stored.

## Consequences

The audit log shows every reading of a case's notes. Notes cannot be edited or deleted.
