---
id: ADR-109
title: The load test drives the synchronous API under Locust and stands in for the missing queue
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-14
sources:
  - "command: sed -n '/^## 9/,/^## 10/p' PLAN.md"
  - "command: uv run pytest -q tests/integration/test_loadtest.py"
revisit_when: A job queue is built, or the test moves to more than one machine
approved_in: Owner in chat in the load-test session on 2026-12-15, answering "2つとも承認する" to the question "ADR-108（トークン記録）と ADR-109（負荷試験の測り方）を承認しますか？"
---

## Context

The load-test figures are shown at the evaluation, so how they are measured is a claim of
its own. The product has no job queue (PLAN.md 2.6 is designed only): something has to ask
for extraction, coverage and damage.

## Options

- A. Locust drives the real API: intake on a fixed arrival schedule, a pool of pipeline
  clients for the model stages, 50 adjusters. Server measurements come from wrappers in
  `loadtest/server.py`, not from `app/`.
- B. Build a minimal queue and workers. Closer to production, outside the task and the time.
- C. Time each stage alone and calculate. No measured contention, so no measured bottleneck.

## Decision

A. Definitions that go with it:

- Times start when a claim is due to arrive; fewer than 95% completed is `not reached`.
- Held for `llm_unavailable` is asked again after 15, 30 and 60 s.
- The real run uses PostgreSQL (database `claims_loadtest`, emptied each run); SQLite is
  for rehearsal only.
- The stand-in model and embedder are for rehearsal and CI; their numbers are labelled.
- [assumption] per claim: 2 copilot questions, 5% of a summary; adjusters think 5 to 20 s.

## Consequences

The waiting that a queue would hold is measured as `wait`. API, OCR and load generator
share one machine, so the figures describe that machine. The claims share one policy and
one photo source.
