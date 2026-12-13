---
id: ADR-051
title: Fraud checks read stored facts (latest estimate, intake's photo warnings, voided approvals) and keep every run with its signals
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the fraud-signals session (I6) on 2026-12-13 ("Approve (Recommended)", ADR-051 at high importance as written)
date: 2026-12-13
sources:
  - docs/adr/ADR-049-fraud-signals.md (the contract), ADR-050 (collision only)
  - docs/adr/ADR-027-intake-formats-and-linking.md and ADR-035 (photo_reused warning on the later upload)
  - docs/adr/ADR-031-free-text-recognition-method.md (untrusted text is tokenised or refused)
  - "command: uv run pytest tests/acceptance/test_fraud_signals.py tests/unit/test_fraud_rules.py tests/integration/test_fraud_api.py tests/integration/test_fraud_review_fixes.py -q"
revisit_when: A recommendation stage reads signals, estimates arrive as scans to be extracted, or checks must run in a queue
---

## Context

ADR-049 fixes the API and the rules. How they read their inputs and what is stored is
left open. Part of that is a red-line-1 control: which estimate and reference-data values
are tokenised, refused or kept only as a keyed MAC, and what the audit row carries
(review items F01 and F02). So this decision is high importance (raised from low after
the PM's review, 2026-12-13).

## Options

1. **Read stored facts at check time and keep every run (chosen).** Estimates and rates are
   tables; the check reads the latest estimate per claim, intake's `photo_reused`
   warnings, and approvals the payment workflow voided with reason `payee_changed`. Each
   run is kept with its signals and links. Costs a few tables; buys an explainable,
   repeatable check and a signal id an investigator can cite after later runs.
2. Raise signals as events happen (on upload, on payee change). Faster, but spreads fraud
   logic over intake and payments (files other tasks own) and makes "the claim as it is
   now" hard to answer.

## Decision

Option 1:

- **Estimates** (`repair_estimates`, `repair_estimate_items`): amounts are decimal
  strings; the total must equal the sum of the items and an item appears once (422
  otherwise: without quantities a repeated item would count its rate twice). `garage_id`
  is a code `GAR-<1 to 6 digits>`, a shape no account, phone, plate or VIN fits. Garage and
  item names are untrusted text: tokenised with the claim's own values and the
  recognisers, or refused (422, ADR-031), under the claim lock so a payee changed meanwhile
  is among the known values. Each item is also kept as a keyed MAC of its normalised name
  (NFKC, case folded, spaces collapsed), as content fingerprints are (ADR-026): the rates
  are matched by that MAC, because the tokenised text may have replaced a capitalised
  word. The check uses each claim's latest estimate (highest id), chosen before any garage
  filter: a resubmitted form brings its estimate again.
- **Rates** (`repair_rate_sets`, `repair_rates`): one spelling per item; the version and
  every normalised item name must come back unchanged from the recognisers (422
  `sensitive_value_in_reference_data` otherwise). The latest loaded set (highest id) is in
  use. The same version again with the same rates is 200, also when two such loads race;
  with other rates, 409 `rate_version_exists`. The audit row names the rate set id only.
- **Photo reuse** reads `document_warnings` of the claim's documents: intake writes them on
  the later upload only, so the earlier claim is never a candidate.
- **Payee change before settlement** is an approval voided with reason `payee_changed`:
  payments.change_payee voids only approved or held payments, which is exactly "approved
  and not yet executed". No change to app/payments.py.
- **Runs** (`fraud_checks`, `fraud_signals`, `fraud_signal_links`) are kept. A run takes
  the claim lock first, so runs on one claim, its estimates and its payee changes are
  serialised, and records the rate set and the estimate it judged. `GET
  /claims/{id}/fraud-signals` returns the latest run (404 `fraud_check_not_found` before
  the first). A case may cite any signal of its own claim, also of an earlier run,
  and a signal is cited by one case at most (409 `signal_already_cited`, so a resent
  request opens no second case). The citation (`investigation_signal_citations`) has
  composite keys to the case and to the signal on the same claim, so the database also
  refuses a mix of claims.
- **Audit**: `repair_rates.loaded`, `estimate.received`, `fraud.signal_raised` (one per
  signal, reason = code), `fraud.checked` (reason `signals:N`), `investigation.signal_cited`;
  refusals as rows with the refused action and outcome `denied`, checked before the
  idempotency key.

## Consequences

- Rates loaded later change earlier claims' results at their next check (the rates are
  read at check time); the check records which rate set it used.
- A case can cite a signal from an earlier run that a later run no longer raises; the case
  stays the investigator's decision.
- The reason code a case gives need not be the cited signal's code.
- Other claims' estimates (for the links) are read as they stand during the run, and on
  PostgreSQL two rate loads at once take ids in an order that need not be their commit
  order (docs/weaknesses.md W52).
