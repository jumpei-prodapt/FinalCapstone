---
id: ADR-179
title: Pattern B answers Q1, Q2 and Q4 from the real model's recorded replies, replayed by the seed and by the keyless demo API, each replay audited and badged on screen and in the API
importance: high
criteria: [presented_claim, red_line_control]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the recorded-six session on 2026-12-19 (~09:20 IST), after a read-only advisor review: asked A1 (seed and keyless demo API, damage replayed only on the photos the seed registered), A1 with damage in the seed only, or A2; B1, B2 or B3; and for the summary flag (1) a body field noted by the gateway after its checks or (2) a response header. Answered "A1（推奨）", "B1（推奨）", "① 本文フィールド（推奨）"'
date: 2026-12-19
sources:
  - docs/adr/ADR-172-demo-flow-recorded-model-replies.md (recorded replies replayed through the gateway, keyed by a hash, fail closed; option 4, the badge, left open)
  - "docs/weaknesses.md W336 (no batch claim can be fast-tracked: no policy schedule or licence copy), W337 (no damage seen on the demo photos), W372 (no badge on a recorded stage)"
  - "docs/demo-script.md Q1, Q2, Q4 (pattern B: coverage, damage and the injury summary held llm_unavailable; Q2 fast-track candidates: none)"
  - "app/copilot/summary.py summarise (the summary is answered per request and never stored, so only a replay at request time can answer Q4 without a key)"
  - "app/damage.py _assess (one call per photo, the same prompt text for every photo, photos in the order received)"
  - "docs/demo-script.md Part 1 Order (the web UI's batch screen already lists the flow claims; after Part 1's seed it shows CL-60101 as the fast-track candidate)"
revisit_when: The demo needs an answer the recording does not hold, a prompt or model change makes the replay miss, or a demo state is ever used with data that is not synthetic
reviewed: false
---

## Context

A mock panel scored Working Implementation 3.6/5: a grader who runs the Docker demo
without a key sees Q1 (CL-30418 coverage and damage), Q2 (the batch: what to fast-track,
what to investigate) and Q4 (the injury summary of CL-29915) as "held", not answered.
ADR-172 replays the real model's recorded replies in the seed for the four flow claims
only. Two things are not covered by it: (1) the injury summary is answered per request and
never stored, so a seed-time replay cannot answer Q4; (2) even with every stage run, no
batch claim can be fast-tracked, because none has a policy schedule or a licence copy
(W336). The rules must not change, no reply may be made up, and every recorded answer must
be disclosed as recorded.

## Options

### A. Where the recorded replies are replayed

- **A1. Seed and keyless demo API (recommended).** The seed replays the batch claims'
  extraction, coverage and damage, as for the flow claims (audit row `demo.recorded_reply`,
  actor `demo_seed`). In addition, when `scripts.demo.serve` starts **without a model key**
  (pattern B: `make demo`, `make demo-check`, the Docker demo), the API's transport is the
  same replayer: a click on *Run coverage check*, *Analyse all photos* or *Summarise with AI*
  whose tokenised prompt is in the recording gets the recorded reply through the gateway
  (prompt scan, image redaction, reply scan, parsers, the stage's checks), and an audit row
  `demo.recorded_reply` (actor `demo_replay`) is written; any other prompt is held
  `llm_unavailable` as today. With a key (pattern A) nothing changes: every click is live.
  Costs: in pattern B a click looks like a live answer unless the badge says otherwise;
  demo-only code in `scripts/demo/serve.py` chooses the transport. Buys: Q1, Q2 and Q4
  answer without a key, a click in B gives the same answer as the seed stored, and the
  only difference between A and B is the badge.
- **A2. Seed only.** Q1 and Q2 show stored results; a click on *Run* in B holds and replaces
  them (the latest run decides, ADR-060). Q4 stays held. Costs: Q4 is not answered; the
  presenter must not click *Run* in B. Buys: no change to the API process.

**How A1 binds a replay to its input.** Extraction, coverage and summary prompts carry the
claim's tokenised text, so only the same input matches. The damage prompt is the same text
for every photo and the key does not hold the image bytes (W374), so in the API the replay
of `POST /claims/{id}/damage` is opened only when the claim's photos, in the order
received, are exactly the photos the seed registered for it (their document ids in the
state's `recorded_refs.json`, written by the seed beside the tokens); the n-th call is keyed
`<claim>#<n>`. A photo uploaded later, on any claim, is not in that list: the run is held
`llm_unavailable`, never answered from another photo's reply (a test shows it). The
document ids reach the API process (another container in Docker) through that file.

**A1 variant (not recommended): replay damage in the seed only**, and only the summary and
coverage at request time. Costs: a click on *Analyse all photos* in B holds and replaces
the recorded damage result. Buys: no request-time damage replay at all.

### B. A fast-track candidate in Q2 (W336)

- **B1. Q2 counts every claim on the batch screen, flow claims included (recommended).**
  The web UI's batch buttons already run over every claim the adjuster can see (14 after
  the seed); CL-60101, the claim filed with a schedule, a licence copy and an estimate, is
  the fast-track candidate there today. Q2 and `make demo-check` count the same 14 claims
  and say why the 9 Chennai claims are not fast-tracked, from their recorded stages
  (`coverage_unclear`: schedule and licence missing), not from `stage_not_checked`. Costs:
  the fast-track candidate is the claim shown in Part 1, built for it; said aloud. Buys: no
  change to any input; one recording run for the batch stages only.
- **B2. Add synthetic documents to a batch claim.** The seed attaches a synthetic policy
  schedule, licence copy and estimate PDF to CL-30701 (policy 1, filed by the holder, a day
  after the loss, ₹1,71,000 estimate) and records its stages. Costs: a change of input,
  said openly; the outcome rests on the real model (if a condition stays `unclear`, or the
  photo is held `image_detection_uncertain`, CL-30701 is not fast-tracked and that is
  presented, never re-recorded until it passes, ADR-172's fallback rule). Buys: a candidate
  from the batch's own claims.
- **B3. Both B1 and B2.**

### C. The badge (ADR-172 option 4, W372)

The API exposes the fact; the web UI only shows it. `GET /claims/{id}` gains
`recorded_stages` (the model stages whose latest run was completed from a recorded reply,
read from the audit trail: a `demo.recorded_reply` row after that stage's latest run).
`POST /documents/{id}/summary` gains `recorded_reply` (true when the gateway's transport
answered from a recording). For that the gateway notes, **after** a call has passed every
check, whether its transport declares `reply_source = "recorded"` (only the demo's
replayer does), in a list the caller opens (`noting_recorded`); no check, its order or what
is sent changes. Alternative: no gateway change, the demo server adds a response header
instead of a body field (the screen then reads a header). The audit row is written by the
demo server after the stage's own completion row and before the response is sent, so the
next read of the claim shows the badge; a later live run or a hold removes it. The web UI shows "Recorded model reply / 録音した応答" beside
each such stage in the assessment checklist, on the coverage and damage sections, and on a
summary answer. Nothing is derived in the UI.

## Decision

A1 + B1 + C with the summary flag as a body field, chosen by the owner. A1 is the only
option that answers Q4 without a key; B1 gives a real fast-track candidate without
changing an input or depending on a new model outcome, and the screen already shows it.

## Consequences

- What changes with A1 (all in this task's PR): `scripts/demo/walk.py` Q1, Q2 and Q4 and
  their counts in `make demo-check`; `tests/integration/test_demo_outcomes.py`; the web
  browser walks that expect a hold in Q1 (`web/browser_tests/`); README and the Docker
  file's comment ("without the key every model step shows held"); `docs/demo-script.md`
  (the patterns table, Q1, Q2, Q4, and the AI monitoring scene, whose example hold becomes
  a Copilot question in B); `docs/presentation/outline.md` and `qa-prep.ja.md` where they
  say B is held. The final zip evidence (9ed48a2) predates this change.
- Unchanged by the rules: CL-30418's reserve ₹1,79,000 and Q5's routes (pinned by tests).

- Recording run: only prompts not already recorded are sent (the flow claims' replies are
  kept as they are, never re-recorded), under the owner's cap (₹50, 2026-12-19), in the
  sandbox, synthetic data only, photos blurred; the injury summary sends the synthetic
  30-page report (tests/support/copilot.py), no plan-B document.
- Q1 in B: coverage and damage show the recorded result; if the recorded damage reply
  still sees no damage (W337), that is what is shown and said.
- The demo pepper stays a published test value (W370): a demo state never holds real data.
