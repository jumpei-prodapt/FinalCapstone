---
id: ADR-042
title: The gateway's check treats the system's own record ids (lower-case canonical UUID v4) like tokens, so the document id the model cites as evidence is not held as a policy number
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the I4 extraction-coverage session on 2026-12-13 ("Allow canonical UUIDv4", as recommended)
date: 2026-12-13
sources:
  - docs/adr/ADR-034-extraction-coverage-api.md (evidence is {document_id, page}; the model returns document ids)
  - docs/adr/ADR-003-llm-gateway-boundary.md and ADR-031 (the reference shape in app/privacy/recognisers.py reads a code in three or more parts with nine or more digits as a policy number)
  - "command: python -c over 300 uuid4 strings with app.privacy.scan.clear_value_findings (2026-12-13, before the change): 300 of 300 flagged policy.number, bare, in a source label and in a JSON reply"
  - "command: uv run python -m tests.integration.gateway_measure (2026-12-13, after the change): held 0 of 19 clauses, 0 of 36 tokenised documents, 0 of 47 prompts; the raw-document controls still flagged"
  - tests/unit/test_extraction_coverage_checks.py (uuid4 ids pass; upper case, version 1, wrong variant, glued or longer references are still held; a value beside an id is still found)
revisit_when: Record ids stop being uuid4, a leak test finds a value disguised as a record id, or the gateway gains a per-call list of the ids it may see
---

## Context

Coverage evidence is `{document_id, page}`, and document ids are UUIDs. The reference
shape of the recognisers (ADR-031) reads every UUID as a policy number, so the gateway
held every coverage reply that cited evidence (and every prompt that labelled a page with
its document id). The acceptance tests' fake model cites real document ids, so the
coverage check could not complete at all.

## Options

1. **Blank canonical UUID v4 ids in the gateway's view, like tokens (recommended).**
   Exactly lower-case `8-4-4-4-12` hex, version 4, variant 8 to b, not glued to other
   letters, digits or hyphens. Intake keeps tokenising UUID-like text inside documents
   (it runs the recognisers, not this check), so a clear UUID reaches a prompt only from
   our own code or a model reply. Residual risk: a value hidden inside a UUID-shaped
   string (digits in its groups) reaches the model unseen (W40).
2. Alias documents in prompts (D1, D2) and map them back. The gateway stays as it is,
   but a reply that cites a real UUID is still held, so the protected tests as written
   stay red; a spec change would be needed.

## Decision

Option 1 (`app.privacy.scan.SYSTEM_ID`, applied in the gateway's checked view after
tokens are blanked). Intake's recognisers are unchanged.

## Consequences

- Coverage replies with evidence and prompts with page labels pass the check; nothing
  else that was held before passes now (the measurement above, and the unit tests).
- An unknown or another claim's document id passes the gateway too; the coverage stage
  then refuses it as evidence (ADR-034), which is the layer that knows the claim.
