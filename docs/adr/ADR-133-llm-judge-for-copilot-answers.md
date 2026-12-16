---
id: ADR-133
title: Copilot answer quality is scored by an in-house G-Eval-style judge that calls the model through the gateway (purpose `judge`), with no evaluation library added; the offline evaluation judges with gpt-6.1-terra, any always-on judging stays on gpt-6-luna
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
date: 2026-12-16
sources:
  - "command: in a copy of pyproject.toml and uv.lock, uv add <package> (uv 0.11.6, Python 3.13.13), then count [[package]] entries and diff versions against the base lock. deepeval 4.3.7: +46 packages, lowers click 8.5.1→8.3.3, huggingface-hub 1.33.0→1.16.1, rich 15.0.0→14.3.4. ragas 0.4.4: +48, jiter 0.19.0→0.18.0. arize-phoenix-evals 5.0.0: +8, no change. mlflow 3.18.1: +49, cryptography 51.0.1→50.0.2, python-dateutil 4.0.0→2.9.0.post0. evals 3.0.1.post1 (OpenAI Evals): +136, pandas 3.1.2→2.3.3, protobuf 7.37.0→5.29.6 (run 2026-12-16)"
  - "command: python -c 'import importlib.metadata as m; print(m.metadata(<dist>)[\"License-Expression\"] or m.metadata(<dist>)[\"License\"])' in each environment: deepeval Apache-2.0, ragas Apache-2.0, mlflow Apache-2.0, arize-phoenix-evals Elastic-2.0, evals none declared (run 2026-12-16)"
  - "command: a DeepEval GEval metric with a custom DeepEvalBaseLLM that answers locally, run inside a sandbox that denies all network: score 0.8 in 2 model calls, then 12 denied connections to us.i.posthog.com:443; with DEEPEVAL_TELEMETRY_OPT_OUT=1 none (run 2026-12-16)"
  - "command: ragas 0.4.4 ragas/_analytics.py: USAGE_TRACKING_URL https://t.explodinggradients.com, tracking on unless RAGAS_DO_NOT_TRACK=true; python -c 'from ragas._analytics import do_not_track; print(do_not_track())' prints False (run 2026-12-16)"
  - "command: mlflow 3.18.1 python -c 'from mlflow.telemetry.utils import is_telemetry_disabled; print(is_telemetry_disabled())' prints False outside CI; MLFLOW_DISABLE_TELEMETRY closes it (run 2026-12-16)"
  - "command: python -c 'import evals' (OpenAI Evals 3.0.1.post1) fails with openai.OpenAIError 'Missing credentials' when OPENAI_API_KEY is unset: the package builds an OpenAI client at import (run 2026-12-16)"
  - "command: npm view promptfoo version license engines.node dependencies: 0.128.0, MIT, Node ^22.22.2 || ^24.15.0 || >=26, 73 direct dependencies; dist/src/telemetry-*.js sends PostHog events unless PROMPTFOO_DISABLE_TELEMETRY is set. Not executed: only the package metadata and source were read (2026-12-16)"
  - https://pypi.org/project/deepeval/ (checked 2026-12-16)
  - https://pypi.org/project/ragas/ (checked 2026-12-16)
  - https://pypi.org/project/arize-phoenix-evals/ (checked 2026-12-16)
  - https://pypi.org/project/mlflow/ (checked 2026-12-16)
  - https://www.npmjs.com/package/promptfoo (checked 2026-12-16)
  - "Liu et al., G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment, EMNLP 2023, https://arxiv.org/abs/2303.16634 (rubric steps, then a score; checked 2026-12-16)"
  - "Zheng et al., Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena, NeurIPS 2023, https://arxiv.org/abs/2306.05685 (position, verbosity and self-preference bias of model judges; checked 2026-12-16)"
  - docs/business-case.md section 4.1 (gpt-6-luna USD 0.10 / 0.50 and gpt-6.1-terra USD 1.00 / 5.00 per 1M input / output tokens, ₹92.7024 per USD)
revisit_when: The production phase chooses result management (run history, dataset versions, dashboards, regression alerts), for which the JSON results are kept loadable; always-on sampling of production answers is built; the judge's agreement with the calibration labels is below 0.8 on any metric; the copilot gets a question set of its own in eval/ (a spec change); an evaluation library passes red line 1 with telemetry off by default and no change to the lock; the judge model changes
approved_in: "Owner in chat in the eval-tool session on 2026-12-16: choosing 「内製ジャッジ (推奨)」 on ADR-133 and writing 「以下の方針で / 評価方式：内製 / ジャッジのモデル：評価用は terra、常時利用は Luna」; wording of the calibration labels (agent-labelled, 10 checked by the owner) and of the spending stop (not a hard cap) approved by the owner in the same session on 2026-12-16 with 「文言修正を承認」; calibration grown to 100 items labelled by Codex and Antigravity, decided by the owner in the same session on 2026-12-16: 「100件をCodexやAntigravityに評価を実施させてデータ量を増やす方針をとってください。オーナーの回答として一致しているか確認をとります」"
---

## Context

The AI gate (ADR-090, ADR-091) scores extraction, coverage, citations and leaks with
deterministic rules on recorded replies. Nothing scores the copilot's free-text answers:
whether they say only what the cited pages say, answer the question, cite the right page,
and say "the tools do not tell me" when the evidence is missing. Scoring free text needs a
model as judge. The judge reads claim text, so red line 1 applies to it as to any stage:
it may see only gateway-tokenised text, and nothing may upload it elsewhere.

## Options

Each library was installed next to our uv.lock (Python 3.13, pandas 3.1.2) and run on
2026-12-16 (sources). Judge cost uses the same rubric for all, priced at gpt-6-luna.

| Option | Red line 1 (judge path, telemetry) | Installs with our lock | Licence | New packages | Zip setup | Calls per answer | Ready before freeze |
|---|---|---|---|---|---|---|---|
| DeepEval 4.3.7 | custom model class can call the gateway; PostHog telemetry **on** by default (seen in the sandbox), closable with one variable | yes, but lowers click, huggingface-hub, rich | Apache-2.0 | 46 | uv sync + 1 variable | 2 (G-Eval) to 4 (faithfulness) per metric | yes |
| Ragas 0.4.4 | custom LLM needs its Instructor wrapper; usage tracking **on** by default (t.explodinggradients.com) | yes, lowers jiter; 18 s import | Apache-2.0 | 48 | uv sync + 1 variable | 2–3 per metric | risky |
| promptfoo 0.128.0 | Python provider file can call the gateway; PostHog telemetry **on** by default | Node 22+ toolchain, not Python; not executed | MIT | 73 direct (npm) | Node install + npx | 1 per assertion | risky |
| Phoenix evals 5.0.0 | custom adapter via register_adapter; no usage telemetry found in the package | yes, no version change | **Elastic-2.0** (source-available) | 8 | uv sync | 1 per metric | yes |
| MLflow 3.18.1 evaluate / genai judges | judges take model URIs; a custom scorer is ours anyway; telemetry **on** by default outside CI | yes, lowers cryptography, python-dateutil | Apache-2.0 | 49 | uv sync + 1 variable | 1 per judge | risky |
| OpenAI Evals 3.0.1 | its own OpenAI client, built at import | **lowers pandas to 2.3.3** (breaks our lock); import fails without a key | none declared | 136 | — | — | no |
| **In-house G-Eval-style judge** | every judge call is `gateway.complete(purpose="judge")`: prompt and reply checked, held on any clear value; no telemetry exists | nothing to install | ours | **0** | none | 2 | yes |

Judge cost (in-house, estimated before building: rubric and cited pages about 2,200 input and
420 output tokens per answer): ₹0.04 per answer on gpt-6-luna, **about ₹4 per 100 answers**;
about ₹40 per 100 on gpt-6.1-terra. The figure from measured prompt sizes is in
evidence/llm-judge.md. A library would
spend 2–4 calls per metric for the same rubric.

## Decision

Build the judge in-house: G-Eval-style rubrics (stated evaluation steps, then a structured
verdict) under `scripts/llm_judge/`, calling the model only through
`app/llm/gateway.py` with a new purpose `judge`. The deciding reason: it is the only option
where the judge path is the red-line-1 gateway by construction, with no telemetry to close
and no change to the lock, which the panel's zip and our leak tests already cover.

Metrics, per copilot answer to a question about one claim:

- **faithfulness**: share of the answer's statements the judge finds supported by the
  cited pages and clauses (G-Eval steps: list statements, mark each supported or not);
- **answer relevancy**: the judge's 1–5 rubric score that the answer addresses the
  question, scaled to 0–1;
- **citation correctness**: deterministic part — the answer cites the page the question
  set names as the evidence; judged part — share of citations whose text supports a
  statement of the answer;
- **abstain correctness**: whether the answer abstains exactly when the question set says
  the claim's documents hold no evidence (the judge classifies abstained or not; the label
  decides correct).

The judge is calibrated on a set of 100 synthetic items (`scripts/llm_judge/calibration.json`)
labelled from the rubric by the agent and, blind, by Codex and Antigravity (owner,
2026-12-16); the owner checks 10 items and decides where Codex and Antigravity differ. Its
agreement (accuracy and Cohen's kappa per metric) is reported next to every score.
Judge scores are estimates, not ground truth, and are not gate thresholds: eval/ and
thresholds.yaml are not changed.

## Consequences

- The gateway gains one purpose, `judge`. Its checks, holds, logs and usage counts apply
  unchanged; usage is logged under stage `judge`, so judge spend is separable.
- Judge model, by use (owner, 2026-12-16). **Offline evaluation** of the synthetic eval set
  and the near-real sample judges with `gpt-6.1-terra`, a different model from the copilot's
  `gpt-6-luna`, to reduce self-preference bias: the judge receives only gateway-tokenised
  text of synthetic claims, so where the model runs does not change what data leaves. This
  is an evaluation-only exception to ADR-010's one model for every stage. **Always-on
  judging** of production answers (not built) would read real claims and stays on
  `gpt-6-luna` or another model that keeps data in India. `--judge-model` switches it; the
  evaluation command defaults to terra. Bias remains (W185): terra is from the same
  provider and family.
- Result management (run history, dataset versions, dashboards, regression alerts) is what
  the libraries add over the metrics themselves; most of it needs a server or a cloud
  (Langfuse 7 containers, Phoenix 88 packages, ADR-127). It is chosen in the production
  phase; the judge writes one JSON file per run in a flat per-answer form that Phoenix or
  MLflow can load later, so this decision does not narrow that choice.
- The judge is not on the answer path: tests run it with a stand-in model on every CI run
  (no cost, plumbing only); a real run is one owner command over the eval set with a
  spending stop on measured tokens (not a hard cap: no output limit is sent to the API).
- Calibration labels, by who (owner, 2026-12-16). The set grows to 100 items; Codex
  (`gpt-6.3-astra`, high) and Antigravity (`gemini-4-neon-high`) label every item from the
  judge's own rubric without seeing other labels, and their agreed label is adopted; the
  owner's check of 10 items and the owner's decision where they differ come first
  (`scripts/llm_judge/labellers.py`). This sends the synthetic items to OpenAI and Google
  through the two CLIs, not through the gateway: they hold placeholder tokens only, and the
  prompt is refused if it holds a canary or a value the gateway would hold. Agreement among
  models says the rubric is read the same way, not that the judge matches an adjuster
  (W186, W187); Codex is from the judge's provider (W185).
- A real run costs money on the owner's key: one command with a spending stop on measured tokens; the last call can pass it (W188).
- No dashboard or experiment tracking comes with it; results are a JSON file and a
  markdown table in evidence/.
