---
id: ADR-143
title: Audit every payout attempt, including a refused approval of a payment that is no longer awaiting approval and the replay of a proposal or an execution
importance: high
criteria: [red_line_control]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - "command: PAYMENT_WALK_SEEDS=1 uv run pytest tests/integration/test_payment_random_walk.py (with the ADR-143 exemptions removed from KNOWN_UNAUDITED: seed 1 fails I4 at step 12)"
  - "app/payments.py approve (raises Conflict payment_not_awaiting_approval before any audit row), _approve (same code on a lost race), propose (returns an idempotent replay with no row; idempotency.Request.lookup raises Conflict idempotency_key_reused_with_different_request inside the transaction), _execute (returns PAID for a paid payment with no row)"
  - docs/adr/ADR-015-audit-hash-chain.md
  - docs/adr/ADR-016-idempotency-keys.md
  - docs/business-rules.md (rule P8)
revisit_when: The owner decides; or a payout route gains a new refusal path
---

## Context

Red line 3 says every payout step is audited. The randomised order test
(`tests/integration/test_payment_random_walk.py`, invariant I4) checks that every
attempted operation leaves an audit row by its actor. A first run of the walk (seeds 1-60,
45 steps each, counting instead of failing) found three outcomes with no row; with the
final walk (40 fixed seeds of 60 steps) and no exemption, 37 of the 40 seeds fail I4:

| Attempt | Response | Times in the first run |
|---|---|---|
| Approve a payment that is approved, held or paid (by anyone, the requester included) | 409 `payment_not_awaiting_approval` | 154 times |
| Re-send a proposal with the same Idempotency-Key and body | 200, the stored payment | 55 times |
| Execute a payment that is already paid | 200 `paid` | 25 times |

Shortest failing sequence (seed 1, reserve Rs 1.5 lakh), 3 steps after reduction:
`propose manager 5L excess_code` -> `approve senior_b` (allowed, audited) -> `approve
senior_b` again (409, no row). No money moves in any of the three; the ledger, the
approval binding and the hold invariants (I1-I3) held in every seed.

Reading the code shows four more paths with no row that the walk does not reach: a
proposal whose Idempotency-Key was used with a different body (409), the lost race in
`_approve` (409), a payment or claim id that does not exist (404) and a body the schema
refuses (422, before any handler). Every other refusal on these routes is audited
(role, self-approval, authority limit, excess reason, hold, approval required, payee
change pending).

Changing what the payout service writes is a red-line control, so the owner decides.

## Options

1. **Audit every attempt on the payout routes.** A refusal for state or a missing id is
   a denied row with its code (`payment_not_awaiting_approval`,
   `idempotency_key_reused_with_different_request`, `payment_not_found`); a replay is an
   allowed row of its own action (`payment.request_replayed`, `payment.execute_replayed`),
   never `payment.requested` or `payment.executed` again, so counting those still counts
   payments. Costs about 30 lines in `app/payments.py` and two more rows per retry; buys
   a full trail of who pressed approve on a stale payment and who re-sent an execution.
   422 stays unaudited: the body never reaches the service.
2. **Audit refusals only.** The state and not-found refusals become denied rows; replays
   stay as they are, because a replay is the same step sent again, changes nothing and
   returns the stored result (ADR-016). I4 then exempts replays by name. Smaller change;
   the trail does not show retries.
3. **Change nothing.** Record the gap as a weakness; the walk keeps all three outcomes
   on its exemption list. No code risk before the freeze; the red-line wording "every
   step audited" is then only true for steps that change or are refused for role or
   rule reasons.

## Decision

Not decided. Recommendation: option 1. An approval attempt on a payment that is already
approved or paid is exactly the kind of event a reviewer of the payout trail wants to
see, and it is the only refusal on these routes with no row today; recording replays as
their own action keeps payment counts right and makes the invariant simple to state.
Until the owner decides, the walk lists the three observed outcomes in
`KNOWN_UNAUDITED` with this ADR's id, so it stays green and any other unaudited outcome
still fails it.

## Consequences

With option 1: the exemption list in the walk is removed, the I4 invariant holds with no
exceptions on the payout routes, and `evidence/business-logic.md` is updated. Tests that
compare the exact list of audit actions for a claim would see the new rows; none of the
protected tests does (they check with `in`). Open either way: the payee and
investigation routes do not audit a claim id that does not exist (404), and no route
audits a 422.
