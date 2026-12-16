---
id: ADR-155
title: An investigator can dismiss a fraud signal or close a case as cleared with a fixed reason code; the fraud check runs inside every payout execution and an open signal (not a payee-change one) holds it
importance: high
criteria: [red_line_control, spec_change, narrows_high_decision, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the fraud-lifecycle session on 2026-12-17 ("推奨案で承認"; a payee-change signal does not hold, no run before a recommendation, a check at every execution, two pull requests)'
date: 2026-12-16
sources:
  - docs/adr/ADR-049-fraud-signals.md (option 1, accepted; a signal is a candidate, an investigator's case holds payment; revisit_when "a signal should hold payment on its own")
  - docs/adr/ADR-145-shared-account-and-phone-signal.md (revisit_when "a route to dismiss a signal or close a case exists"), ADR-060 (an open signal gives refer_to_investigation), ADR-066 (read_seq), ADR-070 (payee change workflow)
  - docs/weaknesses.md W51, W71, W216, W226; docs/threat-model.md DF-5; evidence/shared-accounts.md
  - "command: grep -n 'open_investigation' app/payments.py app/payees.py (an open case holds execution and blocks a payee approval; nothing else reads a signal)"
  - "command: grep -n 'fraud-check\\|run_check' app/*.py app/*/*.py (the check runs only from POST /claims/{id}/fraud-check)"
  - "command: grep -rn 'InvestigationStatus.CLOSED' app (no code path closes a case)"
  - "command: sed -n 225,260p app/recommendation.py (every uncited signal of every check counts as open)"
  - "command: uv run pytest tests/acceptance/test_payee_change.py tests/acceptance/test_recommendation.py (with the first proposal, holding on every code and running before a recommendation, 4 and 5 of these failed on 2026-12-16; with the decision below all pass)"
  - "Independent review of the first proposal (6a94bca) by the PM's decision advisor (Fable), relayed by the PM on 2026-12-16: advice, not approval"
revisit_when: An investigator queue or SLA exists (time from signal to decision is measured), a workbench screen for dismissal is built, real claims show how often a dismissal is reopened by unrelated new documents, or a case outcome other than "cleared" must be recorded in the system
---

## Context

Two weaknesses on the panel's top list come from the same gap. **W51:** the fraud rules run
only when a person calls `POST /claims/{id}/fraud-check`, and a signal holds nothing until an
investigator opens a case, so a claim nobody checked can be paid with a photo-reuse or
inflation candidate standing. **W226:** nothing takes a signal back: no route dismisses a
signal or closes a case, and the recommendation counts every uncited signal as open, so an
honest family that shares an account (ADR-145) is `refer_to_investigation` for good.

This changes when money is held (red line 3) and narrows ADR-049 ("a signal is a candidate;
only a case holds payment"), so it is high. Red line 2 is untouched: nothing here rejects a
claim, and the recommendation stays one of the three values.

## Options

### 1. Where the check runs on its own

- **A. Inside every payout execution (decided).** Execution already locks the claim and
  re-reads state right before money moves (T03). After the open-case check, the open payee
  change check and the approval check, the rules run in the same transaction and the hold
  decision reads what they found on the state about to be paid. The check runs every time,
  so there is one rule and no "is it current" logic; its audit rows come last, after the
  approval and its approver were read (lock order). A check that raises is rolled back to a
  savepoint and the payment is held with `fraud_check_failed`, audited, no exception text.
- B. Also before a recommendation. Rejected after review: a missing or stale check already
  keeps a claim off `fast_track` (ADR-060), and running it first would hide that state; five
  protected tests of RECOMMEND-UNCHECKED-NOT-FAST-TRACK failed with it.
- C. On every input, or a background job. Sooner signals, but hooks in code other sessions
  own, and a job not yet run is the same gap at the moment of payment.

### 2. What an open signal holds

- **A. Execution only, as an open case does (decided), and not for a payee-change signal.**
  An open signal of any other code holds with `open_fraud_signal` (payment `held`, audited
  `payment.held`). Approval is not refused (an open case does not refuse it either). A
  `payee_change_before_settlement` signal holds nothing: its control is the payee workflow
  (ADR-070: out-of-band check, a second approver, the voided payout approved again), and
  holding on it stopped every verified change from paying (four protected tests of
  PAYEE-CHANGE-OOB-TWO-APPROVERS and Q3 failed). It still refers the claim to investigation.
- B. Also refuse approval while a signal is open. Earlier feedback, but it changes the
  approval step and the protected FRAUD-SIGNAL-TO-HOLD test.

### 3. What a dismissal covers, and when a signal opens again

A signal is **open** when no case cites it and no dismissal covers it, whichever check
stored it (owner, 2026-12-13: a candidate a later check no longer raises stays open). Each
check stores its candidates again, so a dismissal must cover the copies and must not cover
new evidence.

- **A. Same code, no new linked claim, no new own input of the kind the rule reads
  (decided).** A dismissal of signal S covers a signal T on the same claim when T has S's
  code, every claim T links to is one S linked to, and between the two checks' read points
  no input arrived on this claim of the kind T's rule reads: a document for `photo_reuse`,
  an estimate for `inflated_estimate`, a payee change for `payee_change_before_settlement`
  and `shared_bank_account`, nothing for `shared_phone`; any input for other codes. A third
  claim on the same account opens it again; the same family re-checked stays dismissed.
- B. Same code and links only: a second payee change or a new estimate would stay dismissed.
- C. Only the row dismissed: every re-run opens it again; W226 stays.

### 4. Who dismisses, and how

`POST /claims/{claim_id}/fraud-signals/{signal_id}/dismissal` and
`POST /claims/{claim_id}/investigations/{case_id}/closure`, body `{reason_code}` from a
fixed list (`known_relationship`, `verified_with_claimant`, `evidence_explained`,
`insufficient_evidence`; no free text, red line 1). Investigator role only (403 `role`,
audited, before the claim is read). Separation of duties, read under the claim lock: refused
(403 `separation_of_duties`, audited) if the caller requested or approved a payout on the
claim, or requested, verified or approved a payee change on it. A signal a case cites is
closed with its case (409 `signal_cited`); a signal already covered gives 409
`signal_not_open`. Closing a case writes a dismissal of the signal it cites, and the claim
goes back to `in_review` when no other case is open. Closing means "cleared": a case that
finds fraud stays open, its payouts stay held, and the next step is a person's (red line 2).
A second person confirming a dismissal (four eyes) is not built (W292).

### 5. Delivery

Two pull requests: first dismissal and closure (W226, no change to `app/payments.py`), then
the execution hold (W51). If the first is not green by Thu 2026-12-17 10:00 IST, the hold is
left out and W51 stays open.

## Decision

1A, 2A, 3A, 4 and 5 as above (revised after the review). The owner approved them in this
session's chat on 2026-12-17. The first pull request ships 3A and 4 (W226); the second ships
1A and 2A (W51).

## Consequences

- W226: an investigator clears an honest family with a reason code; the claim can reach
  `fast_track` again; a new linked claim opens it again. `app/recommendation.py` reads open
  signals through `app/fraud/lifecycle.py`, one definition of open for both pull requests.
- W51 (second pull request): no execution pays past a holding candidate the rules raise on
  the state being paid; a recommendation still reads stored checks only.
- Left open: no four eyes on a dismissal (W292); approval is not refused and a payee-change
  signal never holds (W293); the duty check is one way (W294); no check at intake, no
  screen for dismissal, noisy reopening of `photo_reuse`, rates do not reopen inflation
  (W295); the cost of a check inside every execution is unmeasured (W296).
