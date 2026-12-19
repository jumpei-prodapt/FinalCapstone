---
id: ADR-001
title: Deterministic stages run on request with a fixed rule over their outcomes, and one copilot agent with tools; no model chooses the path, and no multi-agent system
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-16
sources:
  - docs/adr/ADR-075-copilot-contract.md (one agent, six tools, each run as the calling user; the only write is a proposed payout)
  - docs/adr/ADR-060-recommendation-rules.md (the recommendation is a fixed rule over stage outcomes)
  - docs/adr/ADR-007-copilot-proposes-only.md (the model only proposes)
  - docs/architecture.md section 8 ("Single agent, not multi-agent"; read 2026-12-16)
  - PLAN.md section 2.3 (in Japanese; the stages as logical roles, the single copilot agent, the instructor's conditional remark)
  - docs/scope-matrix.md (multi-agent orchestration is Requirement 2, designed only)
  - evidence/multi-agent-comparison.md (option 1 against option 2 on the 53 eval claims, gpt-6-luna, 3 runs each, measured 2026-12-16; re-run with scripts/experiments/multi_agent_compare.py)
revisit_when: A measured comparison shows a multi-agent design beats this one on the evaluation set, or a stage needs its own deployment, scaling or owner
approved_in: "Owner in the PM chat on 2026-12-19 (about 06:45 IST) approved the recommendation: option 1, as built."
---

## Context

The assignment's Requirement 2 names multi-agent orchestration; PLAN.md section 3 listed
this decision as candidate 001, and it was never written as its own record: what it says
is spread over ADR-075 (one copilot agent), ADR-060 (a fixed recommendation rule) and
architecture section 8. A panel will ask why the system is not multi-agent. The
instructor's remark was conditional: a single agent is the better choice where it is shown
to perform as well. We have not compared the two, so any performance difference is a
hypothesis, not a finding.

## Options

1. **Deterministic stages plus one copilot agent (recommended, and what is built).**
   Intake, extraction, coverage, damage, fraud and recommendation are services in one
   process, each with a fixed contract and run on request (ADR-034); no model chooses which
   stage runs or what happens next, and the recommendation is a fixed rule over the stage
   outcomes (ADR-060, ADR-066). Each model call goes through the one gateway (ADR-003). The adjuster's copilot is one agent with six tools run as the
   calling user (ADR-075). The stages are logical roles (intake, coverage, damage, fraud,
   settlement) in the design, not agents. Buys: the control flow is the same on every
   run and can be tested without a model (the model's answers vary; the path does not); the payout rules stay in code (red line 3); a model
   outage holds model stages while the rule stages and the payout workflow keep running;
   one place to check what reaches the model (red line 1); cost and latency are bounded
   per stage. Costs: no agent plans its own path, so a claim the stages do not fit goes to
   a person; Requirement 2's orchestration is a design, not code.
2. **A supervisor agent that routes to specialist agents (coverage, damage, fraud,
   settlement).** Buys: matches the brief's wording; each agent can carry its own prompt
   and tools. Costs: the path through a claim depends on model output, so tests need a
   model and runs differ; more model calls per claim (cost, latency, more prompts to
   check); a model outage stops routing itself; a prompt injection in one document can
   steer which agent runs next; agent-to-agent messages are a new place where clear data
   could pass and must be checked.
3. **Several agents with fixed hand-offs (a pipeline of agents).** Buys: agents in name
   with a predictable order. Costs: most of option 2's model calls and checks for little
   gain over option 1, since the order is fixed anyway.

## Recommendation

Option 1, as built. The copilot is itself an agent that plans its own tool calls, so the
arguments against option 2 apply to it in small; that is acceptable because its tools only
read or propose, each runs as the calling user, and the run has step limits and
revocation checks (ADR-075, ADR-085). The red lines are easier to keep, and to prove, when the model
proposes inside fixed code than when it chooses the path: an approval cannot be reached by
any model output (ADR-007), the recommendation is a rule (ADR-060), and the tests run
without a model (ADR-003). Option 2 remains the shape to compare against when a claim
type does not fit the fixed stages. A first comparison has since been measured (next
section); it supports this recommendation on the evaluation set and does not test such claims.

## Measured comparison (2026-12-16)

[evidence/multi-agent-comparison.md](../../evidence/multi-agent-comparison.md): option 1 as
built (A) against a narrow option 2 (B): a supervisor agent that routes to A's own stages
as specialists, and a recommender agent given ADR-060's rule in words. 53 synthetic eval
claims, gpt-6-luna, 3 runs of each arm, text stages only. The tendency on this set:

- quality the same within run-to-run variation (coverage agreement 46 to 47 of 53 for A,
  46 to 48 for B; citation faithfulness 74/75 to 76/76 for both);
- recommendation the same as A on 52 to 53 of 53 claims, every difference from the
  coverage stage, which A shows too;
- B costs about 1.9 times as much (Rs 0.111 against Rs 0.060 a claim, 8.1 against 3.1
  model calls) and takes about twice as long (median 20 to 21 s against 11 to 12 s);
- B's route differed between runs on 4 of 53 claims, and its supervisor skipped the fraud
  check on 5 of 38 claim runs after a `not_met` finding (W277);
- three injection texts (RT-1 twice, RT-6) did not change B's route in 9 runs.

This was evidence for the recommendation, not the owner's decision; the owner accepted
option 1 on 2026-12-19 (Decision below). It does not meet `revisit_when` (option 2 did not beat option 1). What it does
not test is in W278.

## Decision

Accepted by the owner on 2026-12-19: option 1, as built (the recommendation above),
with the measured comparison of 2026-12-16 as its evidence. `revisit_when` stands.

## Consequences

- The talk and the documents say "deterministic stages, a fixed rule over their outcomes and
  one copilot agent", and that a multi-agent design was compared on the evaluation set once
  (3 runs each): it scored about the same at about twice the cost and time. That is a
  tendency on 53 synthetic claims, not a proof that option 2 is worse.
- Requirement 2's multi-agent orchestration stays designed only (scope matrix).
- Each new stage is a new deterministic step with its own tests and, if it calls a model,
  its own gateway purpose.
