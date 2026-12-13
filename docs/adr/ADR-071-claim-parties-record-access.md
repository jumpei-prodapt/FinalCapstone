---
id: ADR-071
title: Claimants and garages see only claims staff linked them to, through narrow read-only views; any other id is refused the same way and audited
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-payee-access session on 2026-12-13 ("Explicit link, 403 (Rec.)", the recommended option as stated in the question; after the multi-review, "Yes, apply all" to the clarifications)
date: 2026-12-13
sources:
  - "harness/required.yaml NEG-IDOR (a claimant or garage cannot open another claim by changing the claim id)"
  - "PLAN.md section 5 Day 2 (each negative family: refused, no protected data or side effect, audited; legitimate use still works)"
  - "app/main.py (every record route requires STAFF_ROLES; claimant and garage roles exist but reach nothing)"
  - "app/models.py User (no link between a user and a claim or a garage)"
  - "tests/integration/test_review2_findings.py test_f5 (a garage on CL-99999 gets 403 and an audit row)"
revisit_when: Real sign-in (SSO, OTP) gives claimants and garages identities of their own, or garages are paid directly (cashless repair)
---

## Context

The claimant and garage roles exist, but no route lets them in, so "cannot open
another claim" holds only because they can open nothing. NEG-IDOR needs the legitimate
path to work too. Nothing ties a user to a claim, so ownership has to be modelled first.

## Options

**A. How a party is tied to a claim**

1. **An explicit link made by staff (recommended).** `POST /claims/{id}/parties`
   `{username, relation: claimant | garage}` by an intake agent, adjuster or above; the
   user must exist, be active and hold the matching role. Deny by default: no link, no
   access. Audited `claim.party_linked`.
2. Derived: a claimant whose contact token matches the claim's, a garage whose
   `garage_id` is on an estimate. No extra step, but a shared phone (every fixture claim
   shares the canary one) or a typed garage id would grant access.

**B. Which routes**

1. **The existing routes, with a party view (recommended).** A party gets a narrow
   response model on the same paths, so the IDOR test is the natural one (change the id
   in `/claims/{id}`).
2. Separate portal routes (`/me/claims/...`). Cleaner models, but the staff routes
   still have to refuse parties, so there are two surfaces to test.

**C. How a refusal looks**

1. **403 `{"detail": "not_a_party"}`, identical for another party's id and an id that
   does not exist (recommended)**, so the answer is no oracle, and today's 403 for a
   garage on CL-99999 stays. A denied audit row names the actor, the action, reason
   `not_a_party` and the probed id.
2. 404 for both. Also no oracle, but changes today's green 403 tests.

## Decision

A1, B1, C1 (owner, 2026-12-13).

What a party may do, all read-only. Any write by a party (a link, a payee change or
any step of it, a payment proposal, approval or execution, an investigation, an upload,
an estimate, an unmask or an original) is 403 `{"detail": "role"}` on its own claim as
on any other, audited, and changes nothing.

| Route | Claimant (own linked claim) | Garage (linked claim) |
|---|---|---|
| `GET /claims` | only linked claims, each exactly `{claim_id, status}` | same |
| `GET /claims/{id}` | exactly `{claim_id, status, incident_date, reported_date, incident_type}` | same |
| `GET /claims/{id}/documents` | the documents stored as claim form, email, call transcript or photo, shown with their intake kind (`form`, `email`, `transcript`, `photo`) | photos only |
| `GET /documents/{id}` | exactly `{document_id, kind, received_at, page_count}` for a listed document; no text | same, photos only |
| `GET /documents/{id}/image` | the blurred image (ADR-073) of a photo it can list | same |
| `GET /claims/{id}/payments`, `GET /payments/{id}` | each exactly `{payment_id, claim_id, amount, currency, status, executed}` | 403 `{"detail": "role"}` for its own, another's or a missing id alike, decided before anything about the payment is read (a garage is not the payee here) |
| everything else (facts, coverage, search, extraction, damage, estimates, fraud, recommendation, investigations, payee changes and their history, unmask, original) | 403 `role` | 403 `role` |

A scan (`document`) and a medical report are never listed to a party; asking for one
on a linked claim is refused as in ADR-072, with the same body for every unlisted kind.

A refusal's audit row is `outcome: denied`, the actor, the route's action
(`claim.list`, `claim.view`, `document.view`, `photo.view`, `payment.view`), reason
`not_a_party` (or `role`, `restricted_document`), and the probed id: as `claim_id` on a
`/claims/{id}/...` route, as `target_id` on `/documents/{id}...` and `/payments/{id}`.

A link is `POST /claims/{id}/parties` `{username, relation}` by an intake agent,
adjuster, senior adjuster or claims manager (anyone else: 403 `role`). It answers 201
exactly `{claim_id, username, relation}`, or 200 with the same body if the link exists.
A user whose role does not match the relation (staff included) is 409
`party_role_mismatch`, an unknown user 404 `user_not_found`, a revoked user 409
`user_inactive`; nothing is stored then, and each refusal is a denied
`claim.party_link` row (target the username). A link made is an allowed
`claim.party_linked` row (target the username).

The party views never carry tokens, reserves, approvers, warnings (a `photo_reused`
warning names another claim) or free text.

Requirement id (security): `NEG-IDOR`.

## Consequences

- Claimants and garages can see their own claim's progress, which the demo needs.
- Staff must link parties; there is no self-service sign-up or consent capture (W72).
- `GET /claims` for staff is unchanged.
