---
id: ADR-010
title: gpt-6-luna through the official OpenAI API for every LLM stage
importance: high
criteria: [external_commitment, presented_claim]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: Owner in chat on 2026-12-12
sources:
  - https://developers.openai.com/api/docs/pricing (gpt-6-luna USD 0.10 / 0.01 / 0.50 per 1M tokens, input / cached / output; owner's research, checked 2026-12-12)
  - https://www.crnasia.com/india/news/2026/openai-brings-api-inference-residency-to-india-addresses-enterprise-data-localisation-needs (India inference residency, gpt-6-luna only at launch, zero data retention required)
  - https://developers.openai.com/api/docs/guides/rate-limits/usage-tiers (Luna-class limits per tier)
revisit_when: gpt-6-luna misses an evaluation threshold for a stage, OpenAI adds models to India inference residency, or the price changes
---

## Context

The plan compared a stronger and a smaller model per stage. Production must keep inference
in India (IRDAI keeps claim records in India; ADR-019), and at launch OpenAI's India
inference residency offers only gpt-6-luna.

## Options

- A stronger and a smaller model per stage (for example gpt-5.4 and gpt-5.4-mini): better
  reasoning on hard coverage questions, but no India inference for either through OpenAI.
- gpt-5.6 Terra and Luna through Amazon Bedrock's India profiles: in-country, but outside
  the chosen cloud (ADR-019).
- gpt-6-luna for every stage through the official OpenAI API: in-country inference and the
  lowest price in the table.

## Decision

gpt-6-luna for extraction, classification, coverage reasoning, summaries and the copilot,
called through the official OpenAI API behind the gateway. The owner chose it because
inference can stay in India and the price is low.

## Consequences

- Cost, calculated from the research's assumed tokens per claim (40,500 input, 5,100
  output; not measured): about USD 0.0066 per claim, or about USD 0.0073 if the 10%
  residency uplift applies to this model (to confirm). That is about USD 29 a day at 4,000
  claims and about USD 290 at 40,000, before prompt caching. The two-model plan came to about
  USD 0.08 per claim.
- India residency is offered on standard pay-as-you-go only (per the research), so the surge
  plan cannot count on Batch or Flex discounts.
- One small model carries coverage reasoning. Quality is measured per stage on the
  evaluation set (coverage agreement target 80%); a stage that misses stays behind `unclear`
  and goes to a human, and this decision is reopened.
- To confirm: whether gpt-6-luna accepts image input. Damage assessment from blurred photos
  assumes it; if not, that stage needs its own decision.
- The prototype calls the standard API with synthetic, pseudonymised data. India residency
  needs a zero-data-retention agreement and a residency-enabled project: a production
  setting, not code (availability to confirm).
- The research's surge estimate (about 2.5 million tokens a minute) needs the Launch tier or
  above (10 million a minute for Luna-class models); whether residency projects share these
  limits is to confirm.
