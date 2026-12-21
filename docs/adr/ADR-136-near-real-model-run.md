---
id: ADR-136
title: Measure the model stages on 160 near-real claims through the app's real path, with every sample value as a tripwire and a hard call cap
importance: high
criteria: [presented_claim, red_line_control, external_commitment]
decided_by: human
status: accepted
date: 2026-12-16
sources:
  - "command: uv run python -m scripts.eval_near_real --fake (the same run with a stand-in model; no key, no network)"
  - "command: uv run --env-file .env python -m scripts.eval_near_real --max-calls 1000 (the owner's run)"
  - evidence/load-test.md "Tokens, calls and cost" (measured per-call tokens of gpt-6-luna, 2026-12-15)
  - docs/adr/ADR-038-llm-tripwire-source.md (the tripwire file the gateway loads)
revisit_when: The owner's run shows a cost or hold rate far from the estimate, or the sample changes
reviewed: false
approved_in: owner in the near-real-data session chat, 2026-12-16 ("ADR-135 と ADR-136 の承認"; ADR-136 option 2, also relayed by the PM session as "案 2 で承認")
---

## Context

The model stages (extraction, coverage, citation) were measured only on the eval gate's
53 hand-written claims (E3) and never on varied, degraded input (W162). A run needs the
owner's key, costs money, and sends prompts built from documents with realistic-looking
values to OpenAI. Sample size, what is sent, the cap and the metric definitions decide
numbers that will be shown.

## Options

1. **Canary identities in the model run.** The documents carry the eval canaries; any leak
   is a canary hit. Safe, but the prompts then show the recognisers' easy case (canaries are
   declared and matched exactly), so the run says little about realistic values.
2. **Realistic synthetic values, with every sample value in the tripwire** (recommended).
   The app's gateway loads a tripwire file (LLM_TRIPWIRE_FILE, ADR-038) holding all 2,400
   or so sensitive values of the 160 claims plus the canaries: a prompt that still holds one
   in any spacing or case is held before the call and counted. What the tripwire cannot see
   is a value the OCR misread into another string; the offline recall measurement
   (ADR-135) shows that rate, and those values are synthetic.
3. **A larger sample** (1,000 claims). Tighter intervals; about six times the cost and time
   (OCR is about 2 s a page), past this evening's batch.

## Decision

Option 2 on a fixed sample of 160 claims (seed 20261216: 64 collision, 40 flood, 24 theft,
12 fire, 20 vandalism; half against the sparse and half against the dense MOTOR-PKG 2026.1
wording; scans at the four levels in equal numbers per kind), through the app's real path as
the eval gate runs it (one SQLite database per claim, POST /claims, /intake/documents with
the local OCR, /extraction, /coverage). Scored with the gate's own functions
(harness/eval_gate.py). A hard cap of 1,000 transport calls (refused calls become
llm_unavailable holds and are counted). Option 2 because only realistic values test what
production would send, and the tripwire keeps every value the sample knows from being sent.

Estimated cost: the run with the stand-in model made 617 transport calls (501 extraction,
116 coverage; the other runs were held before any call) with 2,297 and 7,601 prompt
characters a call. At 4 characters a token, the load test's measured output tokens (390 a
extraction call, 250 a coverage call) and Rs 9.27 / 46.35 per million input / output
tokens, that is about Rs 15 (extraction Rs 11.7, coverage Rs 3.4). Allow Rs 45 (three
times the tokens); the cap of 1,000 calls bounds it at about Rs 70 even then.

## Consequences

- Extraction, coverage agreement, citation and hold rates get a second, harder sample, by
  scan level, document kind and wording layout; the gate's 53 claims stay the CI gate.
- The run records counts and reason codes only (no prompt, value or model text in
  evidence). Prompts with OCR-misread values may reach OpenAI; they are synthetic.
- One owner run per sample; a changed sample or prompt needs a new run.
- Measured in the owner's run of 2026-12-16 (E25, evidence/near-real-data.md section 4.2):
  607 calls, 608,728 input and 215,673 output tokens, Rs 15.64, none refused by the cap.

## Correction (2026-12-21)

The Context above calls the eval gate's set "53 hand-written claims". It is 53 claim packs
over 42 distinct claims: 39 labels come from the data generator and 14 were written by an
AI agent; no human labelled any (W94). Counted from `eval/cases.json` (built by
`harness/eval_cases.py`) at main 094f0bb. The decision is unchanged.
