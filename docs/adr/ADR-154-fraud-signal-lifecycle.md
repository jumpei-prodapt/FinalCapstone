---
id: ADR-154
title: The fraud check runs on its own before a recommendation and inside payout execution, an open signal holds execution, and an investigator can dismiss a signal or close a case with a fixed reason code
importance: high
criteria: [red_line_control, spec_change, narrows_high_decision, presented_claim]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - docs/adr/ADR-049-fraud-signals.md (option 1, accepted; a signal is a candidate, an investigator's case holds payment; revisit_when "a signal should hold payment on its own")
  - docs/adr/ADR-145-shared-account-and-phone-signal.md (revisit_when "a route to dismiss a signal or close a case exists"), ADR-060 (an open signal gives refer_to_investigation), ADR-066 (read_seq), ADR-070 (payee change workflow)
  - docs/weaknesses.md W51, W71, W216, W226; docs/threat-model.md DF-5; evidence/shared-accounts.md
  - "command: grep -n 'open_investigation' app/payments.py app/payees.py (an open case holds execution and blocks a payee approval; nothing else reads a signal)"
  - "command: grep -n 'fraud-check\\|run_check' app/*.py app/*/*.py (the check runs only from POST /claims/{id}/fraud-check)"
  - "command: grep -rn 'InvestigationStatus.CLOSED' app (no code path closes a case)"
  - "command: sed -n 225,260p app/recommendation.py (every uncited signal of every check counts as open)"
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

- **A. Inside payout execution, plus before a recommendation (recommended).** Execution
  already locks the claim and re-reads state right before money moves (T03); the check runs
  there in the same transaction, so the hold decision reads signals computed on the state
  that is about to be paid. Before `POST /claims/{id}/recommendation` it runs too, so a
  recommendation is computed on fresh signals and `fast_track` no longer needs a manual
  check. A payee change is covered because it voids the approval (T06) and the next
  execution re-runs the check. Cost: execution does more work; the check runs as the
  calling user's step, not on a schedule.
- B. On every input (document, estimate, payee change, new claim). Signals appear sooner,
  but the hooks sit in intake and payee code that other sessions own, and a new claim
  would have to re-check every claim it might share a value with.
- C. A background job. Closest to production, but nothing in this prototype schedules
  work, and a job that has not run yet is the same gap as today at the moment of payment.

Idempotent: an automatic run is skipped when the claim's latest check is current, that is,
no audit row that can change a rule's answer (`claim.received`, `document.received`,
`document.reread`, `estimate.received`, `payee.changed`, `repair_rates.loaded`, on any
claim) has arrived after the read point that check kept (`read_seq`, ADR-066). The manual
route still always runs. Each automatic run writes `fraud.checked` with
`reason=signals:N;trigger:<recommendation|execution>`, actor = the user whose step ran it.

### 2. What an open signal holds

- **A. Execution only, as an open case does (recommended).** Right before execution, under
  the claim lock: an open case holds with `open_investigation` (as today), else an open
  signal holds with the new reason `open_fraud_signal` (payment goes to `held`, audited
  `payment.held`). Approval is not refused: an open case does not refuse it either, the
  approval binds terms and payee, and the hold at execution is the control. A held payment
  is paid on the next execution once the signal is dismissed (the approval still has to
  stand).
- B. Also refuse approval while a signal is open (409 `open_fraud_signal`). Earlier
  feedback for the approver, but it changes the approval step, the protected acceptance
  test `FRAUD-SIGNAL-TO-HOLD` (which approves on a claim with a signal), and still needs
  the execution hold for signals raised after approval.

### 3. What a dismissal covers, and when a signal opens again

A signal is **open** when no case cites it and no dismissal covers it. Signals are stored
per check (a later check stores the same candidate again with a new id), so a dismissal
must cover the copies, and must not cover new evidence.

- **A. Same code, no new linked claim, no new own input of the kind the rule reads
  (recommended).** A dismissal of signal S covers a signal T on the same claim when T has
  S's code, every claim T links to is one S linked to, and between the two checks' read
  points no input arrived on this claim of the kind T's rule reads: a document for
  `photo_reuse`, an estimate for `inflated_estimate`, a payee change for
  `payee_change_before_settlement` and `shared_bank_account`, nothing for `shared_phone`
  (the phone is fixed at intake); any input for other codes. So a third claim on the same
  account links a new claim and opens again; a new estimate opens an inflation signal
  again; the same family re-checked with nothing new stays dismissed.
- B. Same code and same links only. Simpler, but a second payee change or a new inflated
  estimate on the same claim would stay dismissed.
- C. A dismissal covers only the signal row dismissed. Every automatic re-run would open
  the candidate again; W226 stays.

### 4. Who dismisses, and how

- **Recommended:** `POST /claims/{claim_id}/fraud-signals/{signal_id}/dismissal` and
  `POST /claims/{claim_id}/investigations/{case_id}/closure`, body `{reason_code}` from a
  fixed list (`known_relationship`, `verified_with_claimant`, `evidence_explained`,
  `insufficient_evidence`; no free text, red line 1). Investigator role only. Separation
  of duties: refused if the caller proposed or approved any payout on the claim. A signal
  a case cites is closed with its case, not dismissed (409 `signal_cited`); a signal
  already covered gives 409 `signal_not_open`. Closing a case writes a dismissal of the
  signal it cites (so its copies stay covered by the same rule), and the claim goes back
  to `in_review` when no other case is open. Every step and every refusal is audited
  (`fraud.signal_dismissed`, `investigation.closed`, denials with the reason).
  Closing means "cleared": a case that finds fraud stays open, so its payouts stay held,
  and what happens next is a human decision outside the system (red line 2).
- Alternative: a second person confirms a dismissal (four eyes). Stronger, but no second
  investigator exists in the seed and it doubles the steps; recorded as a weakness.

## Decision

Proposed: 1A, 2A, 3A, 4 as recommended. Awaiting the owner.

## Consequences

- W51: an execution never pays past a candidate the rules would raise on the state being
  paid; a recommendation always reads fresh signals. Signals still hold only execution, not
  approval or a payee approval.
- W226: an investigator can clear an honest family with a reason code; the claim can reach
  `fast_track` again on the next recommendation; a new linked claim opens it again.
- `app/recommendation.py` reads open signals through one function of `app/fraud/service.py`
  instead of its own query, so both places use one definition of "open".
- A dismissal can be reopened by an unrelated new document on a `photo_reuse` claim
  (conservative); there is no four-eyes check on a dismissal, no reverse separation of
  duties (an investigator who dismissed and later gets an approver role), and no workbench
  button yet (API only).
