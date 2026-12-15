---
id: ADR-108
title: The gateway logs each model call's token counts and retries as numbers
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
date: 2026-12-14
sources:
  - "command: uv run pytest -q tests/unit/test_llm_usage.py"
  - "command: sed -n '/### 4.1/,/### 4.3/p' docs/business-case.md"
revisit_when: The usage is needed per claim, or calls move to a job queue
approved_in: Owner in chat in the load-test session on 2026-12-15, answering "2つとも承認する" to the question "ADR-108（トークン記録）と ADR-109（負荷試験の測り方）を承認しますか？"
---

## Context

Cost per claim and the provider's rate limits need input, cached and output tokens, which
neither the gateway nor the eval recording kept. The change is in `app/llm/gateway.py` and
adds two fields to the log allow-list, both of which are red-line controls.

## Options

- A. The OpenAI transport reads the response's `usage` and the SDK's `retries_taken` and
  logs them as `llm.usage`: whole numbers only, with the stage and model constants.
- B. Change `Transport.complete` to return usage with the reply. Every transport and fake
  changes, for the same numbers.
- C. Count tokens in the load test from prompt lengths. No app change, but an estimate, and
  it cannot see cached tokens or retries.

## Decision

A: the smallest change that measures. A value that is not a whole number is
left out, and reading the usage can never fail a call.

## Consequences

`tokens_cached` and `retries` join `ALLOWED_FIELDS`. A call that raises after its retries
has no usage and is not counted; its hold is (`llm.held`). Lines carry no claim id, so
tokens per claim are totals per stage divided by completed runs.
