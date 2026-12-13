---
id: ADR-090
title: The ai gate scores recorded replies of the real model, replayed offline; recording needs the key, and a missing or stale recording fails the gate
importance: high
criteria: [external_commitment, presented_claim, spec_change]
decided_by: human
status: accepted
date: 2026-12-13
sources:
  - "docs/adr/ADR-010-llm-gpt-6-luna.md (gpt-6-luna; USD 0.0066 per claim from assumed, unmeasured tokens)"
  - ".github/workflows/ci.yml job ai-quality (OPENAI_API_KEY from the repository secret)"
  - "app/privacy/tokens.py Tokenizer.token_for (tokens are an HMAC of the value under the pepper: the same pepper gives the same prompt)"
  - "app/llm/gateway.py default_transport (no OPENAI_API_KEY: every call is held as llm_unavailable)"
  - "PLAN.md section 7.2 (metric definitions); docs/weaknesses.md W29, W81"
approved_in: Owner in chat in the spec-eval-gate session on 2026-12-13, choosing "記録して再生（推奨）" from the options as written in this ADR
revisit_when: The prompts change every day, the model is replaced, or OpenAI's output for the same prompt drifts enough that a recording no longer represents the model
---

## Context

`make gate-ai` ends with `python -m harness.eval_gate`, which must score the system's
extraction, coverage and citations against labelled cases (PLAN.md 7.2). Those numbers are
about the model's answers, so the gate needs model output from somewhere. The ai-quality CI
job has `OPENAI_API_KEY`; local runs and forks do not. The gate is shown to the panel, and a
number from a fake would not be a measurement of the model (W29).

## Options

1. **Live model on every run.** The gate calls gpt-6-luna through the gateway each time.
   Buys: always the current model and prompts. Costs: a recurring charge on every push
   (small: about USD 0.3 a run at ADR-010's unmeasured per-claim estimate for about 40
   claims), CI that depends on OpenAI being up, and numbers that move between runs of the
   same commit (the model is not deterministic). Without a key the gate cannot run.
2. **Recorded replies of the real model (recommended).** `python -m harness.eval_gate
   --record` (key required) runs every case through the real gateway and writes the
   model's replies to `eval/recordings/`, keyed by a hash of the exact tokenised prompt,
   the purpose and the model. The gate (`make gate-ai`, CI, local) replays them: the app
   runs for real (intake, tokenisation, gateway checks, parsing, the system's own checks);
   only the transport answers from the recording. A prompt with no recording, or a
   recording for another model, fails the gate with "re-record": a changed prompt is never
   scored with an old answer. Buys: the same commit always gives the same numbers, no key
   and no cost in CI, the raw replies are reviewable in the diff, and anyone can re-run the
   numbers. Costs: the numbers are the model as of the recording date (written in the
   report); someone with the key re-records after a prompt change.
3. **Live when a key is present, otherwise replay.** Buys: fresh numbers in CI. Costs: the
   CI number and the committed recordings can disagree, so which one is "the" number is
   unclear; a CI run that writes recordings throws them away (nothing uploads them).
4. **Scripted fake model.** Buys: free and deterministic. Costs: the numbers would measure
   our own scripted answers, not the model; presenting them as the PDF's accuracy would be
   false. Not acceptable for this gate (it stays the tool for the behaviour tests, W29).

Without a key: in option 2 the gate replays and needs no key; `--record` without a key
stops with an error and writes nothing. In every option the gate never falls back to a fake
and never passes on missing data: no recordings, a stale one, or a held run count as
failures (fail closed).

## Decision

Option 2, as the owner chose. One reason: the panel can re-run `make gate-ai` on the submitted
commit and get the same, real numbers, without a key and without cost.

Details: the eval run uses a fixed, published eval pepper and vault key (test values, not
secrets) so tokenised prompts are the same on every run; document ids (random UUIDs) are
replaced by stable case references before hashing and in stored replies, and mapped back on
replay. Embeddings use a deterministic local stand-in during the gate: search quality is
not scored, and the real embedding model would add a large download to CI (ADR-039).
Recordings are scanned by the leak scanner like any other output.

## Consequences

- Until someone with the key runs `--record`, the gate fails with "no recording".
- A prompt change makes the gate red until re-recorded: intended, and visible in review.
- What is measured is the model on the recording date; the report prints that date and
  the model name next to every number.
- Live drift is not measured (option 1's strength); revisit if prompts or model change.
