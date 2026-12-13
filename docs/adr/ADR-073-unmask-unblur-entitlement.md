---
id: ADR-073
title: Clear bank details and original photos go only to the claims manager, or to the investigator on a claim with an open case, through an audited action with a purpose code
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-payee-access session on 2026-12-13 ("Manager + inv. on case (Rec.)", the recommended option as stated in the question; after the multi-review, "Yes, apply all" to the clarifications)
date: 2026-12-13
sources:
  - "harness/required.yaml NEG-UNMASK-UNBLUR (unblurred photos and unmasked bank details need the entitlement)"
  - "AGENTS.md red line 1 (unmasking is a UI action for entitled roles and is audited)"
  - "app/privacy/tokens.py Tokenizer.reveal (exists; no route calls it for a user)"
  - "app/models.py DocumentOriginal (the upload, encrypted; no route returns it) and app/imaging redact (ADR-047)"
  - docs/adr/ADR-047-image-redaction.md
revisit_when: A real payment rail needs clear account details (that happens inside the payment adapter, not through this route), or a privacy officer role is added
---

## Context

Every response carries tokens for bank details and no route returns a photo at all,
so nobody can see either today. Investigating a payee change (Q3) needs the account
behind a token, and checking a plate against the registration needs the original photo.
The entitlement must be narrow, explicit and audited, and everyone else must get the
token, the blurred image or a refusal.

## Options

**A. Who is entitled**

1. **The claims manager on any claim, the investigator only on a claim with an open
   investigation (recommended).** The investigator needs it for the case; the manager
   for disputes. Nobody else, including adjusters, parties and the settlement service.
2. The claims manager only. Narrowest, but the investigator then has to ask a manager
   for every case.
3. A new role (privacy or payments officer). Cleanest separation; one more role to
   build and to staff.

**B. How it is asked for**

1. **An explicit POST with a purpose code (recommended)**: `purpose` is
   `fraud_investigation | payment_dispute | regulatory_request`; the response has
   `Cache-Control: no-store`. A GET could be prefetched or cached; a code (not text)
   goes into the audit row.
2. A query flag on the existing GET routes. Easy to call by accident and to cache.

## Decision

A1, B1 (owner, 2026-12-13).

Entitlement is decided per claim, on every request, after the claim lock: the claims
manager always; the investigator only while a case on **that** claim is open (a case
on another claim, or a closed case, does not count). Parties get 403 `role` before the
document or payee is read.

- `POST /claims/{id}/payee/{version}/unmask` `{purpose}` → 200 exactly `{claim_id,
  payee_version, account_number, ifsc, account_holder}` in clear for that version (any
  existing version, open or closed; 404 `payee_version_not_found` otherwise),
  `Cache-Control: no-store`. Audit `payee.unmasked` (reason `purpose:<code>`, target
  `version:N`).
- `POST /documents/{id}/original` `{purpose}` → 200, the photo exactly as uploaded,
  with the media type of the format intake accepted (`image/jpeg` or `image/png`),
  `no-store`. Audit `photo.original_viewed` (reason `purpose:<code>`, target the
  document id). Not a photo: 409 `not_a_photo`, after the entitlement check.
- `purpose` is one of `fraud_investigation | payment_dispute | regulatory_request`;
  missing, unknown or any other field is 422 and the value is not echoed or logged.
- `GET /documents/{id}/image` → 200, the photo blurred by the redactor (ADR-047): plates
  and faces, JPEG without metadata, for staff and for parties who can list it
  (ADR-071). If the redactor holds, 409 `{"detail": "image_held"}` and no image. Not a
  photo: 409 `not_a_photo` for staff (parties: ADR-072's `restricted_document`). The
  original is never served here, to any role.
- Everyone else on the two POST routes: 403 `{"detail": "entitlement"}` (staff) or
  `role` (parties), audited (`payee.unmask` or `photo.original` denied, reason
  `entitlement` or `role`), nothing revealed.
- Every other response (claim, payments, documents, payee change, history) stays
  tokenised for every role, the manager included, before and after an unmask. The
  clear values never reach a log, an audit row or an error. The log event carries the
  actor, the claim and `reason="purpose:<code>"` (`purpose` is not a log field;
  `app/observability.py` allows `reason`).

| Action | Allowed row | Denied row |
|---|---|---|
| unmask | `payee.unmasked` (`purpose:<code>`, `version:N`) | `payee.unmask` (`entitlement` or `role`) |
| original | `photo.original_viewed` (`purpose:<code>`, document id) | `photo.original` (`entitlement` or `role`) |

Requirement id (security): `NEG-UNMASK-UNBLUR`.

## Consequences

- Red line 1's "unmasking is an audited action for entitled roles" becomes testable.
- The investigator's entitlement ends when the case closes; closing a case has no route
  yet, so the tests close it in the database.
- The blurred route runs the redactor per request (slow for many photos); caching the
  redacted image is left for later.
