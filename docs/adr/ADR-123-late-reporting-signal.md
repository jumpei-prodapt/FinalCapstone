---
id: ADR-123
title: Late reporting as a fraud signal only together with a young policy (late over 14 days and policy under 31 days old), not on its own
importance: high
criteria: [spec_change, presented_claim]
decided_by: human
status: proposed
date: 2026-12-15
sources:
  - "command: uv run python -m scripts.datagen.v2 && uv run python -m scripts.datagen.v2.load && uv run python -m scripts.datagen.v2.measure (evidence/datagen-v2/metrics.md, section Against the public labels: kaggle)"
  - "command: grep -n fraud_signal_open app/recommendation.py (an open signal makes the recommendation refer_to_investigation)"
  - "command: grep -n LATE_REPORTING app/domain.py (the reason code exists for cases opened by hand; no rule raises it)"
  - docs/exceptions-and-limitations.md section 4 (the staged-accident scenario raises no alert without such a rule)
revisit_when: Real claims with investigation outcomes and exact report dates are available, or the owner wants staged-accident alerts in the demo
---

## Context

The assignment lists "late or inconsistent reporting" among the fraud indicators and asks
for a staged-accident scenario. No rule in `app/fraud/rules.py` looks at the reporting
delay; `late_reporting` exists only as a reason a person can give when opening a case. Any
new signal changes recommendations: an open fraud signal makes the recommendation
`refer_to_investigation` (`app/recommendation.py`), so this decision is high.

Measured on the 15,300 Kaggle claims of the v2 set that the staged-accident injection did
not touch (921 labelled fraud, base rate 6.0%). The delay is rebuilt from month, week of
month and weekday, so it is exact only to about a week (W160).

| Rule | Alert rate | Precision | Recall | Lift |
|---|---:|---:|---:|---:|
| Reported more than 7 days late | 49.8% | 6.9% | 57.0% | 1.15 |
| Reported more than 14 days late | 28.6% | 6.8% | 32.2% | 1.13 |
| Reported more than 30 days late | 18.4% | 6.0% | 18.5% | 1.00 |
| More than 14 days late and policy under 31 days old | 0.4% (63) | 14.3% (9) | 1.0% | 2.37 |
| Baseline: fault is the policy holder | 72.9% | 7.9% | 96.0% | 1.32 |

## Options

1. **No rule (today).** Nothing changes; the 120 staged-accident claims raise no alert, and
   late reporting stays something an adjuster reads off the dates.
2. **Late over N days on its own.** Simple and explainable, but on the public labels it is
   barely better than chance (lift 1.13 at 14 days) and would refer 29% of all claims to
   investigation: an alert load no team could work, worse than the naive fault baseline.
3. **Late over 14 days and a policy under 31 days old** (proposed). The classic staged
   pattern: a new policy, then a late report. It alerts on 0.4% of claims at 14.3% precision
   (lift 2.4) and catches the 120 staged claims, which were built with exactly these traits,
   so that recall is by construction. The evidence is thin: 9 true alerts out of 63 (a 95%
   interval of roughly 8% to 25% precision).
4. **Show the delay, raise nothing.** The workbench shows days to report and policy age;
   no signal, no change to recommendations (a low-importance change). Staged rings still
   raise no alert.

## Decision

Proposed, waiting for the owner: option 3, as a fourth rule beside the three of ADR-049,
with the two thresholds as constants in `app/fraud/rules.py`, raising `late_reporting`
with no linked claims. Option 2 is rejected on the measured lift. If the owner finds 9 true
alerts too little evidence, option 4 is the fallback.

Nothing is built until the owner approves; the measure in `scripts/datagen/v2/measure.py`
computes the candidate from the dates only and is not an application rule.

## Consequences

- Recommendations change for about 0.4% of claims (more in a portfolio with many new
  policies). Every such claim goes to a person; the system still rejects nothing.
- The rule needs the policy start date at check time: the schedule's `period_from`, which
  only claims with a loaded schedule have. Claims without one get no judgement, like
  unpriced estimates today.
- The thresholds are a spec change: tests in `tests/acceptance/` would pin them.
- Left open: other staged-ring traits (one phone or account across claims, W49, W161) are
  stronger in principle and need a cross-claim rule of their own.
