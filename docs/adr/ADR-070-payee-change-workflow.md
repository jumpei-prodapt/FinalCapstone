---
id: ADR-070
title: A payee change is requested, verified out of band by someone else, and approved by a third person; nothing on the claim is paid while it is open
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-payee-access session on 2026-12-13 ("3 people, freeze (Rec.)", the recommended option as stated in the question; after the multi-review, "Yes, apply all" to the fixes, which add the decline step and the payee_version_superseded void reason)
date: 2026-12-13
sources:
  - "PLAN.md section 2.4 (approval bound to amount and payee version) and section 8 Q3 (CL-30877: change history, out-of-band check, two different people, investigation state, the earlier approval no longer pays)"
  - "harness/required.yaml PAYEE-CHANGE-OOB-TWO-APPROVERS and APPROVAL-T06-PAYEE-CHANGE-VOIDS-APPROVAL"
  - "docs/weaknesses.md W4 (a change only voids approvals) and W10"
  - "app/payments.py change_payee (adds a version, voids approvals; the new version is current at once)"
  - "tests/fixtures/synthetic/claims/CL-30877/claim_meta.json (change by email an hour before settlement)"
  - docs/adr/ADR-009-approval-binding.md
  - docs/adr/ADR-049-fraud-signals.md
revisit_when: A real verification channel (call-back service, bank account validation) replaces the simulated step, or the team is too small for three people per change
---

## Context

Today `POST /claims/{id}/payee` adds a payee version that is current at once: it voids
the approvals (T06), but the next approval binds to the new, unchecked account and the
payout goes there (W4). Q3 is an email asking for a new account an hour before
settlement. The fix must make the change itself a controlled workflow, keep T06, and keep
the fraud signal (ADR-049) that reads the `payee_changed` void reason.

## Options

**A. Who takes part**

1. **Three people (recommended).** The requester (adjuster or above) records the change;
   a different staff member verifies it out of band; a senior adjuster or claims manager
   who is neither of them approves it. A social-engineered or dishonest verifier is
   still checked by someone who did not do the call.
2. Two people: the verifier may also approve, if a senior. Cheaper for a small team, but
   the approver then checks their own call.

**B. What is paid while a change is open**

1. **Nothing on the claim executes (recommended).** Execution refuses with 409
   `payee_change_pending`. Approvals given meanwhile bind to the payee in force (the last
   approved version) and stop counting when the change is approved. If the change fails
   verification, they still stand and pay the old payee.
2. Refuse approvals as well while a change is open. Simpler to explain, but breaks
   today's green tests that approve after a change (review F1, the leak flow).
3. Pay the payee in force meanwhile. Pays the old account even when the change was
   genuine (an account closed), which can be a wrong payee too.

**C. An open investigation**

1. **Blocks approving the change (recommended)**: 409 `open_investigation`, audited.
   Q3's case is opened because of the change itself.
2. Does not block; only the payout is held (as today).

## Decision

A1, B1, C1 (owner, 2026-12-13).

### Flow and states

A payee version has a `status`: `from_intake` (version 1) → requested versions go
`pending_verification` → `pending_approval` → `approved`, or end as
`verification_failed` or `declined`. At most one version is open (`pending_*`) per
claim. Three readings of the versions are kept apart:

- **The payee in force** is the latest version whose status is `from_intake` (version 1
  only) or `approved`. Approvals bind to it (ADR-009), the ledger pays it, and
  `GET /claims/{id}` shows it as `payee`.
- **The next version number** is the highest version plus one, closed ones included (a
  request after a failed v2 is v3).
- **An open change** (`pending_verification` or `pending_approval`) freezes execution.
  `verification_failed` and `declined` versions do not.
- **An inconsistent row** (a status that is null or unknown, a `from_intake` row above
  version 1, or any row a step above did not write, such as one inserted by hand) is
  never in force and refuses execution as today: 409 `state_changed`, then
  `approval_required` on a retry, the payment back to `proposed`
  (tests/integration/test_payout_bound_terms.py). `status` therefore has no default
  that could make such a row valid.

| Step | Route | Who | Refusals (nothing changes, audited) |
|---|---|---|---|
| Request | `POST /claims/{id}/payee` (as today) → 201 | adjuster, senior adjuster, claims manager | 403 `role`; 409 `payee_change_pending` if one is open |
| Verify | `POST /claims/{id}/payee/{version}/verification` `{channel, outcome, account_last4}` → 200 | adjuster, senior adjuster, claims manager; not the requester | 403 `role`, `self_verification`; 404 `payee_version_not_found`; 409 `payee_change_not_pending_verification`, `account_mismatch`; 422 for a malformed body |
| Approve | `POST /claims/{id}/payee/{version}/approve` `{}` → 200 | senior adjuster, claims manager; not the requester, not the verifier | 403 `role`, `self_approval`, `verifier_cannot_approve`; 404 `payee_version_not_found`; 409 `verification_required` (still pending verification), `payee_change_not_pending_approval`, `open_investigation` |
| Decline | `POST /claims/{id}/payee/{version}/decline` `{}` → 200 | senior adjuster, claims manager; not the requester, not the verifier | 403 `role`, `self_approval`, `verifier_cannot_approve`; 404 `payee_version_not_found`; 409 `payee_change_not_open` |
| History | `GET /claims/{id}/payee-changes` → 200 | staff | 403 `role` for others |

"Staff" is `STAFF_ROLES`; the committee and the injury handler are staff but take no
step. The approving roles are their own set (senior adjuster, claims manager), not
`APPROVER_ROLES`, which includes the committee and the adjuster.

- **Request** keeps today's response (`payee_version`, `account_token`, `verification:
  pending_verification`, `approvals_voided`) and adds `status: pending_verification`. It
  voids approvals as today (T06, reason `payee_changed`, which ADR-049 reads).
- **Verify** is simulated, not a real call: the verifier records that they used a
  channel on file. `channel` is `phone_on_file | branch_in_person`; `outcome` is
  `confirmed | not_confirmed`; `account_last4` is exactly four ASCII digits, required
  when confirmed, and must match the version's account (the claimant read it back),
  which binds the check to that exact version's content. Any other channel or outcome,
  a missing, empty or malformed `account_last4` with `confirmed`, or an unknown field is
  422, and the value is not echoed. `not_confirmed` closes the change as
  `verification_failed`. The response is exactly `{claim_id, payee_version, status,
  verified_by, verification_channel, contact_token}`: `contact_token` is the token of
  the phone recorded at intake (version 1 of the claim, never a number given with the
  request), for both channels. "Out of band" is the verifier's own statement that they
  used that channel: the request does not record how it came in, so the system cannot
  compare the two (W71).
- **Approve** needs a `confirmed` verification of this version. It makes the version
  the payee in force (`verification: verified`) and voids every approval still bound to
  an older version with the reason **`payee_version_superseded`**, not `payee_changed`,
  so an approval given while a change was open does not raise ADR-049's signal by
  itself. The response is exactly `{claim_id, payee_version, status: approved,
  verification: verified, approvals_voided}`.
- **Decline** closes an open change (either `pending_*` state) as `declined`; the payee
  in force stays, and approvals bound to it stand. It is allowed while an
  investigation is open (it moves no money). The response is exactly `{claim_id,
  payee_version, status: declined}`.
- **Execution** re-reads state under the claim lock (ADR-009). Its order:

  | Payment state | Condition | Result |
  |---|---|---|
  | paid | | 200, nothing paid again |
  | proposed, rejected, reversed | | 409 `approval_required` (T06 right after a request) |
  | approved or held | open investigation | 409 `open_investigation`, held |
  | approved or held | open change | 409 `payee_change_pending`; status and approvals unchanged |
  | approved or held | otherwise | the approval and MAC checks of today |

  The body stays `ExecutionOut` (`reason`, not `detail`).
- **Every step** takes the claim lock first and re-reads the version, the payment and
  the open cases after it, so two requests, two verifications, two approvals, an
  approval racing an investigation or a request racing an execution resolve to one
  outcome: the one that committed first wins and the other is refused.
- **History** lists every version, oldest first, each exactly `{payee_version, status,
  account_token, requested_by, requested_at, verified_by, verification_channel,
  verified_at, approved_by, approved_at, declined_by, declined_at}` (null where not
  reached). Tokens only.
- Refusal bodies are `{"detail": "<code>"}`. A role refusal comes before anything about
  the version is read.

### Audit rows

| Step | Allowed row (reason, target) | Denied row |
|---|---|---|
| Request | `payee.changed` (`version:N`), then `payment.approval_voided` (`payee_changed`) per voided payment | `payee.change` |
| Verify | `payee.verified` (`channel:<channel>`, `version:N`) or `payee.verification_failed` (`channel:<channel>`, `version:N`) | `payee.verify` |
| Approve | `payee.change_approved` (`version:N`), `payment.approval_voided` (`payee_version_superseded`) per voided payment | `payee.approve` |
| Decline | `payee.change_declined` (`version:N`) | `payee.decline` |
| Execute | as today | `payment.execute` (`payee_change_pending` and the others) |

Rows of one step may come in any order within that step. No account digits, not even
the last four (right or wrong), in any audit row, log line or response.

### Q3 on CL-30877

Approved payout → change by email (adj_a) → the approval is void and execution refuses;
a re-approval meanwhile still does not pay (`payee_change_pending`) → the fraud check
raises `payee_change_before_settlement` and the investigator opens a case citing it →
adj_a cannot verify their own request; adj_b verifies by the phone on file → the
requester cannot approve, and the senior's approval is refused while the case is open
→ the senior declines the change; the payee in force is still version 1 and the
payout stays held by the case. The history shows both versions and who did what; the
ledger is empty.

Requirement id (functional): `PAYEE-CHANGE-OOB-TWO-APPROVERS`.

## Consequences

- W4 closes when this is built: a new account pays only after two other people acted
  on it. W10 does not close: the payment approval still does not carry the payee
  version the approver looked at, so a change approved between their reading and their
  click binds the approval to the new version. It is less severe, because that version
  was verified and approved by two others (W10 stays open).
- `current_payee` must become "payee in force"; the hand-inserted rows of
  tests/integration/test_payout_bound_terms.py must still refuse.
- Three people per change is slow for a small branch; the revisit condition says when.
- The workbench reads `GET /claims/{id}/payee-changes` with the claim to show that a
  change is open; `ClaimOut` is unchanged.
- Race tests run on SQLite with the deterministic hook (tests/integration/_race.py); on
  PostgreSQL the claim lock serialises them (W2).
