---
id: ADR-051
title: Fraud checks read stored facts (latest estimate, intake's photo warnings, voided approvals) and keep every run with its signals
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-13
sources:
  - docs/adr/ADR-049-fraud-signals.md (the contract), ADR-050 (collision only)
  - docs/adr/ADR-027-intake-formats-and-linking.md and ADR-035 (photo_reused warning on the later upload)
  - docs/adr/ADR-031-free-text-recognition-method.md (untrusted text is tokenised or refused)
  - "command: uv run pytest tests/acceptance/test_fraud_signals.py tests/unit/test_fraud_rules.py tests/integration/test_fraud_api.py -q"
revisit_when: A recommendation stage reads signals, estimates arrive as scans to be extracted, or checks must run in a queue
reviewed: false
---

## Context

ADR-049 fixes the API and the rules. How they read their inputs and what is stored is
left open; none of it changes what a red-line control covers.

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

- **Estimates** (`repair_estimates`, `repair_estimate_items`): the total must equal the sum
  of the items (422 otherwise). Garage and item names are untrusted text: tokenised with
  the claim's own values and the recognisers, or refused (422, ADR-031). The check uses the
  latest estimate of each claim (highest id): a resubmitted form brings its estimate again.
- **Rates** (`repair_rate_sets`, `repair_rates`): item names are normalised (NFKC, case
  folded, spaces collapsed) and matched with the estimate's tokenised item names the same
  way. The latest loaded version is in use. The same version again with the same rates is
  200; with other rates, 409 `rate_version_exists`.
- **Photo reuse** reads `document_warnings` of the claim's documents: intake writes them on
  the later upload only, so the earlier claim is never a candidate.
- **Payee change before settlement** is an approval voided with reason `payee_changed`:
  payments.change_payee voids only approved or held payments, which is exactly "approved
  and not yet executed". No change to app/payments.py.
- **Runs** (`fraud_checks`, `fraud_signals`, `fraud_signal_links`) are kept. `GET
  /claims/{id}/fraud-signals` returns the latest run (404 `fraud_check_not_found` before
  the first). A case may cite any signal of its own claim, also of an earlier run; the
  citation (`investigation_signal_citations`) has a composite key to the signal and its
  claim, so the database also refuses a signal of another claim.
- **Audit**: `repair_rates.loaded`, `estimate.received`, `fraud.signal_raised` (one per
  signal, reason = code), `fraud.checked` (reason `signals:N`), `investigation.signal_cited`;
  refusals as `access.denied` rows by the service.

## Consequences

- Rates loaded later change earlier claims' results at their next check (the rates are
  read at check time); the check records which rate set it used.
- A case can cite a signal from an earlier run that a later run no longer raises; the case
  stays the investigator's decision.
- The reason code a case gives need not be the cited signal's code.
