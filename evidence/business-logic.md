# E27: Business rules in any order, and positive controls

Measured on 2026-12-16 on branch `task/business-logic-checks` (from main at 06a7d67), on
the owner's Mac (SQLite unless stated). Written by an AI agent; every number below comes
from a command in this file that anyone can re-run. Nothing in `app/` was changed by this
work: the controls in section 2 were temporary patches, restored after each run (section 3).

- The rule list and where each rule is tested: [docs/business-rules.md](../docs/business-rules.md)
  (33 rules; 6 rows filled by new tests, 1 open).
- The randomised order test: `tests/integration/test_payment_random_walk.py`.
- New direct tests for the gaps: `tests/integration/test_business_rule_gaps.py` (8 test
  functions, 26 cases).

## 1. The random walk

Each seed builds a fresh database, files CL-30418 through the API, sets the claim's
reserve to none, Rs 1.5 lakh or Rs 4 lakh (by seed), and runs 60 steps. A step is one of
13 operations by one of 11 actors (intake agent, two adjusters, two senior adjusters, two
claims managers, committee, injury handler, investigator, settlement service), picked
from those who could succeed 80% of the time and from all of them otherwise. Amounts sit
at the authority limits: 1L, 2L-1p, 2L, 2L+1p, 5L, 5L+1p, 25L, 25L+1p, 30L. After every
step the test reads the database and checks seven invariants:

| | Invariant |
|---|---|
| I1 | Every ledger row has an approval that was valid at execution: approver not the proposer, active just before the step, role limit at least the amount, approved amount and payee version equal to the payment's and to the version in force just before the step, and the keyed MAC recomputed over the payment and that payee version. |
| I2 | No ledger row appeared while an investigation on the claim was open. |
| I3 | At most one ledger row per payment request. |
| I4 | Every API call left its own audit row, by its actor, for its action (a revoked user's `access.denied` counts), and the audit chain verifies. A step whose calls were all exempt outcomes (below) added no audit row at all. |
| I5 | Every stored claim status and recommendation (read raw) is in its enum; none is a rejection. |
| I6 | Amounts are integer paise in the database, `Decimal` in Python, exact two-place strings in responses. |
| I7 | Every approval ever recorded, valid or voided, is by someone other than the proposer, by a role whose limit covers the amount, for the payment's amount. |

On a failure the test prints the seed and the failing steps shortened by a delta
reduction, as codes only (operation, actor id, position, amount code), for example:

```
seed 1 (reserve 1.5L): I4 attempt left no audit row at step 12; 3 steps still fail:
   1. propose manager #0 5L excess_code
   2. approve senior_b #4
   3. approve senior_b #6
```

### What the 40 fixed seeds reach

`make check` runs seeds 1-40 (2,400 steps). Summed over them (unchanged code, read from
the audit log and the tables at the end of each seed; script in section 4):

| Reached | Count |
|---|---|
| Payments proposed / refused for a missing excess reason | 210 / 67 |
| Approvals recorded / refused: self-approval, authority limit, role | 114 / 77, 75, 46 |
| Payouts executed (in 13 of 40 seeds) | 17 |
| Payments held by an open case | 37 |
| Approvals voided: payee change requested / payee version superseded | 40 / 8 |
| Payee changes requested / verified / approved / declined | 58 / 31 / 10 / 13 |
| Payee steps refused (role, self, verifier, not verified, case open, wrong last four, ...) | 309 |
| Executions refused: approval required / payee change pending / role | 310 / 60 / 108 |
| Requests by a revoked user, refused and audited | 64 |

Runtime: seeds 1-40 in 15-25 s on SQLite (several runs, other sessions using the machine);
seeds 1-200 (`PAYMENT_WALK_SEEDS=1-200`) passed in 145 s. On PostgreSQL 16 (the local
`pgvector/pgvector:pg16` container, a database of its own) seeds 1-40 and the gap tests:
66 passed in 99 s, about 2.5 s per seed.

### What the walk found

I4 failed on the first seed. Three outcomes leave no audit row:

| Attempt | Response |
|---|---|
| Approve a payment that is approved, held or paid (anyone, the requester included) | 409 `payment_not_awaiting_approval` |
| Re-send a proposal with the same Idempotency-Key and body | 200, the stored payment |
| Execute a payment that is already paid | 200 `paid` |

No money moved wrongly: I1-I3 and I5-I7 held in every seed. Fixing it meant changing
what the payout service writes, a red-line-3 control, so it was the owner's decision:
[ADR-143](../docs/adr/ADR-143-audit-every-payout-attempt.md). Before the fix, with all three
outcomes exempt in `KNOWN_UNAUDITED` and the list then emptied, 37 of the 40 fixed seeds
failed I4, and leaving out one entry at a time failed 32 (approve), 25 (proposal replay)
and 13 (execution replay) seeds (2026-12-16).

**Fixed (2026-12-16, owner chose option 4, part A).** `approve` checks `self_approval`
and `authority_limit` before the status, and every state refusal, the lost race included,
leaves a denied row; the two replays return the first result, write nothing and are
logged with ids only. `tests/integration/test_payout_attempt_audit.py` (9 cases) failed
before the change and passes after it. The walk's approve exemption is gone and seeds
1-40 pass. The two replay entries stay, now by definition (logged, not audited), and
only for a payment that existed (proposal) or was paid (execution) before the call; a
step whose calls were all replays must write no audit row. What part B leaves (an id
that does not exist, a reused key, `RecognitionFailed`, a refused case citation): W215.
On PostgreSQL 16 (own database in the local container, dropped afterwards) the walk, the
new tests, the gap tests and `tests/acceptance/test_payment_flow.py`: 91 passed in 84 s
(the race test pins SQLite, as the existing race tests do). `make check` on SQLite: 2073
passed, exit 0, 246 s.

## 2. Positive controls: does a broken rule make the tests fail?

For each of the five most critical rules, the rule was switched off by a temporary patch
in `app/` (never committed), then the related tests and the walk were run.

- "Related tests" are 306 tests: `tests/acceptance/test_payment_flow.py`,
  `test_payee_change.py`, `test_fraud_signals.py`, `test_reserve.py`, all of
  `tests/access_negative/`, `tests/unit/test_payment_rules.py`, and
  `tests/integration/test_review_findings.py`, `test_review2_findings.py`,
  `test_payee_state.py`, `test_payout_bound_terms.py`, `test_business_rule_gaps.py`.
  All 306 pass on the unchanged code.
- "Walk" is the 40 fixed seeds with `PAYMENT_WALK_REDUCE=0`. "First found" is the first
  failing seed in order and the step at which an invariant broke; "shortest" is the
  reduced sequence for that seed.
- Where a rule is enforced in more than one layer, the patch was run twice: the first
  layer only, and every layer.

| Rule | Patch | Related tests failing | Walk seeds failing | First found | Shortest |
|---|---|---|---|---|---|
| No self-approval | approval-time check off (`approve`) | 2 of 306: `test_payment_flow.py::test_t02_requester_cannot_approve_own_payout`, `::test_t02_a_senior_cannot_approve_a_payout_they_requested` | 22 / 40 (I7) | seed 1, step 25 | 2 steps: `propose manager 5L excess_code`, `approve_own manager` |
| | and the execution re-check off (`approval_matches`) | 3: the two above and `test_payment_rules.py::test_self_approval_is_rejected_on_its_own` | 22 / 40 (I7) | seed 1, step 25 | same |
| Authority limit | approval-time check off | 4: `test_payment_flow.py::test_t01_payout_above_adjuster_limit_goes_to_senior_and_is_not_paid`, `test_business_rule_gaps.py::test_an_approver_approves_up_to_the_limit_and_not_one_paisa_over` (2L, 5L, 25L) | 30 / 40 (I7) | seed 1, step 36 | 2 steps: `propose manager 2L+1p excess_code`, `approve adj_b` |
| | and both execution re-checks off | 5: the four above and `test_payment_rules.py::test_approver_must_still_hold_the_authority[approver2]` | 30 / 40 (I7) | seed 1, step 36 | same |
| Investigation hold | the open-case check in `_execute` off | 6: `test_payment_flow.py::test_t03_investigation_opened_after_approval_holds_the_payment`, `test_payee_change.py::test_q3_cl_30877_change_before_settlement`, `test_fraud_signals.py::test_an_investigator_opens_a_case_from_a_signal_and_the_payout_is_held`, `test_review2_findings.py::test_f1_execution_paused_before_writing_cannot_pay_a_superseded_payee`, `test_business_rule_gaps.py::test_a_held_payment_is_paid_once_the_case_is_closed`, `::test_a_case_opened_again_holds_again` | 5 / 40 (I2) | seed 1, step 13 | 4 steps: `propose manager 5L excess_code`, `approve senior_b`, `inv_open investigator`, `execute_twice settlement` |
| Payee-version binding | execution ignores the approval's payee version and MAC (`approval_matches`) | 31, among them every case of `test_payout_bound_terms.py::test_a_term_changed_after_the_approval_check_is_not_paid` (11), `test_payment_rules.py::test_approval_does_not_cover_another_payee` (5) and `::test_approval_does_not_cover_changed_payment_terms` (5) | 0 / 40 | not found | - |
| | and no approval is voided on a payee change (`_void_all`) | 41: the 31 above plus `test_payment_flow.py::test_t06_payee_change_after_approval_voids_the_approval`, `test_payee_change.py::test_a_verified_and_approved_change_pays_the_new_payee_after_reapproval`, `test_payee_state.py::test_an_approved_change_pays_only_after_a_new_approval`, three fraud-signal tests, and others | 4 / 40 (I1) | seed 3, step 43 | 6 steps: `payee_request manager`, `propose injury 1L excess_code`, `payee_verify adj_b confirm`, `approve senior_b`, `payee_approve senior`, `execute_twice settlement` |
| Idempotent execution | the "already paid" return in `_execute` off | 0 | 0 / 40 | not found | - |
| | and PAID executable again, and the ledger's unique `payment_id` off | 2: `test_payment_flow.py::test_t05_resending_execution_pays_once`, `test_payout_bound_terms.py::test_an_unchanged_payment_is_still_paid_once` | 10 / 40 (I3) | seed 4, step 6 | 3 steps: `propose injury 1L excess_code`, `approve adj_a`, `execute_twice settlement` |

Reading the table:

- Every rule, switched off in all its layers, fails at least two related tests and at
  least four walk seeds.
- Two single layers failed nothing in the walk, by design: with only the execution
  binding check off, the payee change still voids the approval first; with only the
  "already paid" return off, the compare-and-set from approved or held refuses the second
  execution (`approval_required`). The related tests do fail for the binding layer (31);
  for the "already paid" return no test failed, because nothing observable changed except
  the refusal code. After the ADR-143 fix that layer is caught too (below). W218.
- The walk finds the approval-time rules in about half or more of the seeds (I7 sees a
  bad approval even if it is never executed). It finds the hold and the payee binding in
  only 5 and 4 of 40 seeds: they need a longer order (approve, then a case or a full
  payee change, then execute). The dedicated tests are the main check for those; the walk
  adds orders nobody wrote down. W217.

### Re-run after the ADR-143 fix (2026-12-16)

The same nine patches, adapted to the changed `_execute` (the "already paid" return now
also logs the replay), on the code after ADR-143 part A. The related tests now also
include `tests/integration/test_payout_attempt_audit.py`: 315 tests, all passing on the
unchanged code. `app/` was restored after each patch.

| Patch | Related tests failing (of 315) | Walk seeds failing | Change from the first run |
|---|---|---|---|
| self-approval, approval time | 4 | 22 / 40 (I7), seed 1 step 25 | +2 tests: the stale press by the requester (approved, paid) |
| self-approval, all layers | 5 | 22 / 40 | +2 tests, same |
| authority limit, approval time | 6 | 30 / 40 (I7), seed 1 step 36 | +2 tests: the stale press under the limit |
| authority limit, all layers | 7 | 30 / 40 | +2 tests, same |
| investigation hold | 6 | 5 / 40 (I2), seed 1 step 13 | none |
| payee binding, execution | 31 | 0 / 40 | none |
| payee binding, all layers | 41 | 4 / 40 (I1), seed 3 step 43 | none |
| idempotent execution, "already paid" return | **1** (`test_an_execution_resent_after_payment_answers_paid_and_is_logged_not_audited`) | **12 / 40** (I4: a step of replays wrote an audit row), seed 4 step 14 | was 0 and 0 |
| idempotent execution, all layers | 3 | 13 / 40 (I3), seed 4 step 6 | +1 test, +3 seeds |

The shortest sequence for the "already paid" return alone is 4 steps: `propose injury 1L
excess_code`, `approve adj_a`, `execute_twice settlement`, `execute settlement`: the last
execution of a paid payment is refused and audited instead of answered as a replay.
Every rule and every single layer except the execution binding check (still covered by 31
tests) now fails the walk.

## 3. Restoring `app/`

Each control ran as: check `git diff --quiet -- app/` is clean, apply the patch, run, then
`git checkout -- app/`. After the last one, `git status --short` showed only the new docs
and `git diff --stat -- app/` printed nothing. This branch's commits touch no file under
`app/`: `git diff --stat origin/main...HEAD -- app/` is empty.

## 4. Commands

```bash
# The walk as make check runs it (seeds 1-40)
uv run pytest tests/integration/test_payment_random_walk.py
# Many more seeds, locally (CI never sets this)
PAYMENT_WALK_SEEDS=1-200 uv run pytest tests/integration/test_payment_random_walk.py
# First broken invariant per failing seed, without the reduction
PAYMENT_WALK_REDUCE=0 uv run pytest tests/integration/test_payment_random_walk.py -rf
# On PostgreSQL (a database of its own; every run drops and recreates its tables)
TEST_DATABASE_URL=postgresql+psycopg://claims:<password>@127.0.0.1:5432/<database> \
  uv run pytest tests/integration/test_payment_random_walk.py tests/integration/test_business_rule_gaps.py
```

The control patches were applied by a scratch script outside the repository; each is a
one- to three-line change named in the "Patch" column and can be redone by hand in
`app/payments.py`, `app/payees.py` (`_void_all`) and `app/models.py` (`LedgerEntry`). The
state counts in section 1 were read by a scratch script that plays seeds 1-40 with the
same `Walk` class and counts audit rows by action, outcome and reason.
