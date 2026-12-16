---
id: ADR-127
title: AI monitoring is built in-house from the recorded spans, audit rows and claim codes (no Evidently, Phoenix or Langfuse); PSI against the v2 public-claim reference with bands 0.10 and 0.25; claims manager only
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
approved_in: "Owner in chat in the ai-monitoring session on 2026-12-16, answering 「ADR-127 を承認」 to the question 「ADR-127（自前実装・PSI 0.10/0.25・v2 参照窓・閲覧は claims_manager のみ）を承認しますか？」, after the build-or-tool comparison was added; then 「Phoenixの行を直して承認済みでpushして」 for the correction that Phoenix can run closed with three settings; the amendment by ADR-152 (ai_ops as a second reader) approved in the ai-ops-role session on 2026-12-16, 「両方を承認」"
date: 2026-12-16
sources:
  - https://www.risk.net/journal-of-risk-model-validation/7725371/statistical-properties-of-the-population-stability-index (Yurdakul and Naranjo 2020, JRMV 14(4); abstract states the 0.10 / 0.25 rule of thumb; checked 2026-12-16)
  - https://scholarworks.wmich.edu/dissertations/3208/ (Yurdakul 2018, open-access dissertation, same bands; checked 2026-12-16)
  - "command: grep -n PRICE_ loadtest/report.py scripts/eval_damage_public.py app/monitoring/metrics.py (one set of gpt-6-luna prices, docs/business-case.md 4.1)"
  - "command: uv run python -m scripts.datagen.v2 && uv run python -m scripts.monitoring.reference (rebuilds app/monitoring/reference_v2.json from seed 20261215)"
  - "command: uv run pytest -q tests/unit/test_monitoring_metrics.py tests/integration/test_ai_monitoring.py tests/integration/test_ai_monitoring_ui.py"
  - "command: uv run python -m scripts.monitoring.simulate (evidence/ai-monitoring.md)"
  - "command (build or tool, 2026-12-16): copy pyproject.toml and uv.lock to an empty folder, then `uv add --no-sync <tool> && uv sync --no-install-project` and `.venv/bin/python -I -c 'import <module>'` for evidently, arize-phoenix, langfuse"
  - "command: grep -n DO_NOT_TRACK .venv/lib/python3.13/site-packages/evidently/telemetry.py; grep -n -A12 'def get_env_telemetry_enabled' .venv/lib/python3.13/site-packages/phoenix/config.py; grep -rn cloud.langfuse.com .venv/lib/python3.13/site-packages/langfuse/_client/environment_variables.py (telemetry and upload defaults, read in the installed packages)"
  - https://langfuse.com/self-hosting and https://langfuse.com/self-hosting/deployment/docker-compose (services and sizing of a self-hosted server; checked 2026-12-16)
  - https://arize.com/docs/phoenix/self-hosting (local `phoenix serve`, port 6006, Elastic License 2.0; checked 2026-12-16)
revisit_when: Real claims arrive (the reference becomes a recent window of real traffic), a production metrics stack replaces the in-request computation, or a month of real traffic shows where the own thresholds should sit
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

**Build or tool** (checked 2026-12-16 by installing each into a copy of our `pyproject.toml`
and `uv.lock` on CPython 3.13.13; nothing was added to the repository):

| | In-house (built) | Evidently 0.7.23 (drift reports) | Arize Phoenix 23.0.0 (LLM traces, tokens, cost) | Langfuse 5.3.0 SDK + self-hosted server (LLM traces, cost) |
|---|---|---|---|---|
| Works with Python 3.13 and our lock | yes (`make check`) | **no**: resolves (+38 packages) but `import evidently` fails with our locked pandas 3.1.2 (`ImportError: infer_dtype_from_object`) | yes: resolves (+88 packages, no existing pin moved), imports in 38 s | SDK yes (+11 packages); the server is not a Python package |
| Red line 1: nothing leaves the app | yes: reads our own tables, returns counts and codes | telemetry **on by default** (posts usage events to an external address unless `DO_NOT_TRACK` is set) | can run closed on the machine: `PHOENIX_TELEMETRY_ENABLED=false` (FullStory, Scarf), `PHOENIX_ALLOW_EXTERNAL_RESOURCES=false` (no external resources; also forces telemetry off) and `PHOENIX_DISABLE_MODEL_COST_AUTO_UPDATE=true` (no price fetch); each default is the outgoing side, so one missed setting sends data out. Traces would be a second store that must keep our attribute allow-list | the SDK sends traces to `https://cloud.langfuse.com` unless `LANGFUSE_BASE_URL` points elsewhere; a second trace store |
| New always-on service | none | none for reports | `phoenix serve` (port 6006, its own database) | Docker Compose with 7 containers (web, worker, Postgres, ClickHouse, Redis, MinIO, gateway), sized at 4 cores, 16 GiB RAM, 100 GiB disk |
| Licence | ours | Apache-2.0 | Elastic License 2.0 (source-available, not OSI) | SDK MIT; the server's licence not confirmed on the pages read (enterprise parts need a key) |
| Added to the panel's README setup | nothing | a dependency and an env variable | a dependency, a second process, an env variable | Docker and a 7-container stack |
| Covers | all metrics asked (calls, tokens, ₹, P50/P95, hold codes, abstentions, denials, PSI) | drift only | model calls and tokens; not our audit holds, denials or PSI on claim features | model calls and cost; same gaps as Phoenix |
| Time before Thu 20:00 IST | done | pandas conflict first (pin an older pandas, which other code uses) | wire OTLP export from our tracer, map attributes, disable telemetry, test leakage: about a day | same plus Docker; not before the freeze |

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

Build it in-house, with no new dependency or service. Evidently does not import with our
lock. Phoenix can be run closed on the machine with three settings (and Langfuse pointed at
a local server), so red line 1 does not rule them out, but their defaults send data out, and
both add a second trace store and a
process (or a Docker stack) to the panel's setup, and still would not show our audit holds,
denials or claim-feature drift. The PSI formula and bins are 80 lines we test on known
inputs. If a production stack is chosen later, our spans already have the shape of an
OTLP export (ADR-079), so Phoenix or Langfuse can be fed from them with telemetry off.

Then option (a) in each: the report is computed per request from the trace spans, audit rows,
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

## Amendment by ADR-152 (2026-12-16)

The monitoring view has a second reader: the read-only `ai_ops` role, which reads this
report and nothing else (no claim, payout, payee, reveal, load or security-event right).
The claims manager keeps the view. "Only the claims manager may read it" above, and
option (b) under "Who may read it", are superseded on that point; the rest of this
decision stands.
