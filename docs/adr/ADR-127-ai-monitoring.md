---
id: ADR-127
title: AI monitoring reads the recorded spans, audit rows and claim codes; PSI against the v2 public-claim reference with bands 0.10 and 0.25; claims manager only
importance: high
criteria: [presented_claim]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - https://www.risk.net/journal-of-risk-model-validation/7725371/statistical-properties-of-the-population-stability-index (Yurdakul and Naranjo 2020, JRMV 14(4); abstract states the 0.10 / 0.25 rule of thumb; checked 2026-12-16)
  - https://scholarworks.wmich.edu/dissertations/3208/ (Yurdakul 2018, open-access dissertation, same bands; checked 2026-12-16)
  - "command: grep -n PRICE_ loadtest/report.py scripts/eval_damage_public.py app/monitoring/metrics.py (one set of gpt-6-luna prices, docs/business-case.md 4.1)"
  - "command: uv run python -m scripts.datagen.v2 && uv run python -m scripts.monitoring.reference (rebuilds app/monitoring/reference_v2.json from seed 20261215)"
  - "command: uv run pytest -q tests/unit/test_monitoring_metrics.py tests/integration/test_ai_monitoring.py tests/integration/test_ai_monitoring_ui.py"
  - "command: uv run python -m scripts.monitoring.simulate (evidence/ai-monitoring.md)"
revisit_when: Real claims arrive (the reference becomes a recent window of real traffic), a production metrics stack replaces the in-request computation, or a month of real traffic shows where the own thresholds should sit
reviewed: false
---

## Context

The owner found no place to watch the AI's behaviour: the trace log (ADR-115) shows one
claim at a time, and W126 lists no metrics at all. Operations needs, over a time window:
model calls, tokens, cost, latency, holds by code, abstentions, denials and whether the
claims coming in still look like the ones the system was built and tested on (input
drift, PSI). Which metrics, which thresholds and which reference are shown at the
evaluation, so this decision is high (`presented_claim`).

Red line 1 limits the sources: only what is already recorded as numbers, codes and ids.
That turned out to be enough. Every model call is an `llm.complete` span with stage,
outcome, hold reason, duration and the provider's token counts (ADR-108 copies them from
the `llm.usage` event onto the span); every stage run ends in a `<stage>.completed` or
`<stage>.held` audit row with a reason code; every refusal is a `denied` audit row; the
claim holds its dates, amount and incident type, and the schedule its product code,
period start and first-registration date. No new log field was needed.

## Options

**Metrics source.** (a) Read the trace and audit tables at request time (built here): no
new pipeline, nothing new stored, exact for one process; slow on millions of rows and
lost if the tables are pruned. (b) Counters exported to a metrics store (Prometheus /
OTLP metrics): the production answer; a new service and a second place where a value
could leak, out of scope this week (non-goal: cloud deployment).

**Drift reference.** (a) The generator v2 public-dataset claims, Kaggle and Mendeley,
16,420 claims (chosen): the largest population we have, the one the fraud and fairness
measures used (E20); synthetic and US-derived (W159, W160). (b) All 19,020 v2 claims: the
Chennai flood surge would be inside the reference, so the event we most want to see would
look normal. (c) The ten v1 claims the tests use: too few for deciles. (d) A rolling
window of the system's own past traffic (production practice): none exists yet.

**PSI bands.** (a) 0.10 / 0.25, the industry rule of thumb (Yurdakul and Naranjo 2020)
(chosen): widely used and what the panel will expect; the paper notes the bands carry no
stated error rates and that PSI grows as the sample shrinks. (b) 0.10 / 0.20 (some vendor
blogs): stricter, no better sourced. (c) Thresholds from the PSI's sampling distribution
per window size (the paper's own proposal): better, needs per-feature work we cannot
validate without real data.

**Bins.** Deciles of the reference for numbers (equal shares, so each bin has mass), the
codes for categories with an `other` bin; empty bins floored at 0.0001 before the log.

**Who may read it.** (a) The claims manager only (chosen): owns operations, the only role
that could pause fast-track, already reads the cross-claim security events. (b) A new
`ai_ops` role: closer to production, but a new role touches every access matrix and the
protected negative tests. (c) The audit roles of ADR-115 (senior adjuster, claims
manager, investigator): wider than needed for a cross-claim view.

## Decision

Option (a) in each: the report is computed per request from the trace spans, audit rows,
coverage results and claim and schedule fields; drift is PSI on six features (estimate
amount, days to report, policy age, vehicle age, peril, product code: the app records no
vehicle type, so the product code stands in) against the v2 public-claim reference, bands
0.10 / 0.25, no status below 100 claims; only the claims manager may read it, refusals
and reads audited. Cost uses the business case's gpt-6-luna prices (one set of constants
with the load test).

Own thresholds, each a starting point to tune on real traffic (app/monitoring/metrics.py
THRESHOLDS; alert rules in docs/ai-monitoring-alerts.md): model hold rate 2% / 5%;
`llm_unavailable` and `llm_output_invalid` 2% / 5%; `llm_prompt_blocked` 1% / 5%;
`llm_response_blocked` any / 1%; stage hold rate 5% / 15%; coverage `unclear` 15% / 30% of
conditions; copilot cannot answer 10% / 25%; cost per claim ₹0.25 / ₹0.40 (business case
L = ₹0.1978, +25% / 2x); P95 of one call 30 s / 60 s (copilot 4 s / 8 s, PLAN.md section 9);
denials 20 / 100 a window; any copilot `unknown_tool` is red (ADR-117). Rates need at least
20 in the denominator before they get a status.

## Consequences

Easier: one screen answers "is the AI behaving?" for a window, with codes that point to
the runbook; the flood surge shows as red peril drift (PSI 9.67 in the evidence run); the
first run already surfaced a real problem (W173). Harder: the computation scans the window
on every request (W170); the reference is synthetic (W171); the thresholds are ours
(W172); nothing tells anyone when a check turns red (W169).
