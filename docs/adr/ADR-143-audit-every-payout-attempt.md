---
id: ADR-143
title: Audit refused payout attempts that today leave no row (a stale approval above all); record replays in the log, not the audit, and define the audit log as state changes plus refusals
importance: high
criteria: [red_line_control]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - "command: PAYMENT_WALK_SEEDS=1 uv run pytest tests/integration/test_payment_random_walk.py (with the ADR-143 entries removed from KNOWN_UNAUDITED: seed 1 fails I4 at step 12)"
  - "app/payments.py approve (the status check raises Conflict payment_not_awaiting_approval before the self_approval and authority_limit checks and before any audit row), _approve (same code on a lost race), propose (an idempotent replay returns with no row, from lookup and from the IntegrityError path; idempotency.Request.lookup raises Conflict idempotency_key_reused_with_different_request inside the transaction), execute and _execute (a paid payment returns PAID with no row, from the status check and from the IntegrityError path)"
  - "app/payees.py _step, _Refused, _refuse (state refusals of the payee steps are audited)"
  - "app/investigations.py open_case and app/fraud/service.py require_citable (signal_not_found 404, signal_already_cited 409, no row)"
  - "app/audit.py module docstring (allowed rows in the business transaction, denials in their own)"
  - "app/monitoring/metrics.py THRESHOLDS['denials'] = Threshold(20, 100): amber at 20 denied rows in the window, red at 100"
  - docs/adr/ADR-015-audit-hash-chain.md
  - docs/adr/ADR-016-idempotency-keys.md
  - docs/business-rules.md (rule P8)
  - evidence/business-logic.md (E27)
revisit_when: The owner decides; or a payout, payee or case route gains a new refusal path
---

## Context

Red line 3 says every payout step is audited, and the assignment asks that unauthorised
attempts be rejected and logged. The randomised order test
(`tests/integration/test_payment_random_walk.py`, invariant I4) checks that every API
call leaves its own audit row, by its actor, for its action. A first run of the walk
(seeds 1-60, 45 steps each, counting instead of failing) found three outcomes with no
row; with the final walk (40 fixed seeds of 60 steps) and no exemption, 37 of the 40
seeds fail I4, and each of the three, left out alone, fails 13 to 32 of them.

| Attempt | Response | Times in the first run |
|---|---|---|
| Approve a payment that is approved, held or paid (by anyone, the requester included) | 409 `payment_not_awaiting_approval` | 154 |
| Re-send a proposal with the same Idempotency-Key and body | 200, the stored payment | 55 |
| Execute a payment that was already paid before the call | 200 `paid` | 25 |

Shortest failing sequence (seed 1, reserve Rs 1.5 lakh), 3 steps after reduction:
`propose manager 5L excess_code` -> `approve senior_b` (allowed, audited) -> `approve
senior_b` again (409, no row). No money moves in any of the three; the ledger, binding,
hold and one-row-per-payment invariants (I1-I3, I7) held in every seed.

**Root cause of the first row.** In `payments.approve` the status check runs before the
`self_approval` and `authority_limit` checks. So the requester, or an approver under the
limit, who presses approve on a payment that is already approved or paid gets 409 and
leaves no row: the refusal closest to "unauthorised attempts are rejected and logged" is
the one not logged. The payee steps do not have this gap: `app/payees.py` audits its
state refusals through `_Refused` and `_refuse`, and the walk saw them written
(approving a change twice: `payee_change_not_pending_approval`, verifying twice:
`payee_change_not_pending_verification`, declining twice: `payee_change_not_open`).
Opening a case twice is not refused at all: a second case opens and is audited.

**Same pattern, not reached by the walk** (read from the code): a proposal key reused
with another body (409, raised inside the transaction); the lost race in `_approve` (409);
the `IntegrityError` replay paths of `propose` and `execute` (a racing resend; same
answer as the replays above); a payment or claim id that does not exist (404, on the
payout, payee and case routes); a case citing a signal of another claim or one already
cited (`signal_not_found` 404, `signal_already_cited` 409); and a body the schema refuses
(422, before any handler).

**How audit writes fail today.** A permitted step writes its row in the business
transaction: if the row cannot be written, the step rolls back (fails closed). A refusal
rolls its transaction back first and then writes the denial in a transaction of its own:
if that write fails the caller gets 500 but the action stays refused; a crash between the
refusal and its row loses the row. This holds for every existing refusal and would hold
for the new ones.

Changing what the payout service writes is a red-line control, so the owner decides.

## Options

1. **Audit every attempt, replays included.** State and not-found refusals become denied
   rows; a replay becomes an allowed row of its own action (`payment.request_replayed`,
   `payment.execute_replayed`), never `payment.requested` or `payment.executed` again.
   Touches the status checks, the `lookup` paths and both `IntegrityError` paths in
   `app/payments.py`, plus `open_case`: more than the first estimate of 30 lines (not
   measured). Costs: a replay, read-only today, becomes a write that takes the audit-head
   lock while the claim lock is held; if that write fails, a replay answers 500 instead of
   the first result, which weakens ADR-016; settlement-service retries add a row each and
   nothing limits them. Buys: the full trail, retries included.
2. **Audit refusals only.** Every refusal above becomes a denied row, written as
   `app/payees.py` already does; replays stay read-only and unaudited (ADR-016). In
   `approve`, the identity and authority checks move before the status check, so a stale
   press by the requester is recorded as `self_approval` and one above the limit as
   `authority_limit`; any other stale press as `payment_not_awaiting_approval`. The
   answer for those two cases changes from 409 to 403.
3. **Change nothing.** Record the gap as W215; the walk keeps all three entries, each
   pointing to W215. No code risk before the freeze; "every step audited" is then true
   only for steps that change state or are refused for role or rule reasons, and the
   stale approval by an unauthorised person stays unlogged.
4. **Option 2, plus replays in the application log, and a written definition.** As 2;
   a replay writes `log_event("payment.request_replayed" | "payment.execute_replayed")`
   with ids only (no write to the database, no lock), and ADR-015's audit log is defined
   as "every state change and every refusal; a replay that changes nothing and returns
   the first result is logged, not audited".

Monitoring: the AI monitoring view turns its `denials` check amber at 20 denied rows in
the window and red at 100 (`app/monitoring/metrics.py`). Options 1, 2 and 4 add one
denied row per stale approval or other refusal listed above; option 1's replay rows are
allowed rows and are not counted. Whether the demo data crosses 20 was not measured.

## Decision

Not decided. Recommendation: **option 4.** It closes the gap that matters (a stale
approval by the requester or an under-limit approver is recorded, under its real reason),
matches the payee steps, keeps replays read-only as ADR-016 promises, and says in one
sentence what the audit log is for, which is what a reviewer will ask. Option 1 is the
stronger reading of "every step audited" but makes retries write under the claim lock.

## Consequences

The walk's `KNOWN_UNAUDITED` list follows the decision, in the same commit as the fix:

| Option | `approve` 409 entry | `propose` replay entry | `execute` paid-replay entry |
|---|---|---|---|
| 1 | removed | removed | removed |
| 2 | removed | kept, pointing to ADR-016 | kept, pointing to ADR-016 |
| 3 | kept, pointing to W215 | kept, pointing to W215 | kept, pointing to W215 |
| 4 | removed | kept, pointing to this ADR's definition (logged, not audited) | same |

With 1, 2 or 4, new direct tests cover each refusal listed under "same pattern" (the walk
does not reach them) and the denial reasons in `approve`. Tests that compare the exact
list of audit actions for a claim would see the new rows; none of the protected tests
does (they check with `in`). Open under every option: a 422 is never audited, and a crash
between a refusal and its row loses the row.
