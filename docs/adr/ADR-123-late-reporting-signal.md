---
id: ADR-123
title: Late reporting is shown to the adjuster (days to report, policy age) and raises no fraud signal
importance: high
criteria: [spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: "Owner in chat in the datagen-v2 session on 2026-12-15, answering 「両方承認」 to the question 「ADR-123（案4）と ADR-124（推奨案）をこのチャットで承認しますか？」 (ADR-123 option 4 had first been chosen as 「案 4 で承認」 in the PM session)"
date: 2026-12-15
sources:
  - "command: uv run python -m scripts.datagen.v2 && uv run python -m scripts.datagen.v2.load && uv run python -m scripts.datagen.v2.measure (evidence/datagen-v2/metrics.md, section Against the public labels: kaggle)"
  - "command: grep -n fraud_signal_open app/recommendation.py (an open signal makes the recommendation refer_to_investigation)"
  - "command: grep -n LATE_REPORTING app/domain.py (the reason code exists for cases opened by hand; no rule raises it)"
  - docs/exceptions-and-limitations.md section 4 (the staged-accident scenario raises no alert without such a rule)
  - "command: uv run pytest -q tests/integration/test_claim_timing.py (the two fields, and no signal for a late report on a young policy)"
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
3. **Late over 14 days and a policy under 31 days old.** The classic staged
   pattern: a new policy, then a late report. It alerts on 0.4% of claims at 14.3% precision
   (lift 2.4) and catches the 120 staged claims, which were built with exactly these traits,
   so that recall is by construction. The evidence is thin: 9 true alerts out of 63 (a 95%
   interval of roughly 8% to 25% precision).
4. **Show the delay, raise nothing** (chosen). The workbench shows days to report and
   policy age; no signal, no change to recommendations. Staged rings still raise no alert.

## Decision

Option 4. `GET /claims/{id}` gives staff two fields, `days_to_report` (reported date minus
incident date) and `policy_age_days` (incident date minus the start of the loaded schedule
period that holds it; `null` without one), and the claim screen shows them as context with
the existing CN-1 note (notice over 7 days means standard review). No rule reads them; the
party view does not carry them.

Option 3 was the first recommendation: it is the only candidate with a useful lift, but on
9 true alerts out of 63 the evidence is too thin to send claims to investigation on it.
Option 2 is rejected on the measured lift.

The owner chose option 4 ("案 4 で承認", 2026-12-15) in the PM session's chat and
confirmed it in this session's chat the same day (see approved_in).

## Consequences

- No recommendation changes: the late notice of CN-1 (ADR-060) stays the only effect of a
  late report, and `tests/integration/test_claim_timing.py` pins that a report 19 days late
  on a 6-day-old policy raises no fraud signal.
- The 120 staged-accident claims of the v2 set still raise no alert (W161); the scenario
  table in docs/exceptions-and-limitations.md section 4 keeps it as not met.
- The policy age needs a loaded schedule; claims without one show "schedule not loaded".
- The measure in `scripts/datagen/v2/measure.py` keeps the option 3 candidate as a
  measurement only, so the owner can revisit it with more data.
- Left open: other staged-ring traits (one phone or account across claims, W49, W161) are
  stronger in principle and need a cross-claim rule of their own.
