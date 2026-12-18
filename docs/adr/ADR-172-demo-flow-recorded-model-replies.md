---
id: ADR-172
title: The demo seed adds one claim per business flow and stores their model stages from the real model's recorded replies (keyed by the tokenised prompt, a published demo pepper, fail closed), disclosed by an audit row per stage and in the demo script
importance: high
criteria: [presented_claim, red_line_control]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the demo-flow-data session on 2026-12-17 (~17:25 IST): asked to choose between option 1 (recorded replies replayed by the seed, disclosed by audit rows and the demo script, fixed published demo TOKEN_PEPPER), option 2 (no recording, fast-track in pattern A only) and option 4 (option 1 plus a recorded badge in the web UI), answered "案1 録音再生＋開示 (推奨)". The later additions of commit a6686ed (criteria red_line_control, the fallback rule, the corrected facts, completion rows naming adjuster_a) were shown to the owner in the same chat on 2026-12-17 (~18:38 IST), who answered "変更を承認する". The text change of 2026-12-18 (the change of input for CL-60101''s full claim file, the reuse of identical recorded prompts, W380 and W381) was shown to the owner in the same chat (task demo-flow-complete-docs) on 2026-12-18 (~05:16 IST), who answered "文面変更を承認する". The rebuild into six business-flow claims (title, the change-of-input paragraph, the run of 2026-12-18 at Rs 0.86, the originals folder, W382 to W384) was shown to the owner in the same chat on 2026-12-18 (~05:38 to 06:00 IST), who answered "追加の文面変更も承認する"'
date: 2026-12-17
sources:
  - docs/adr/ADR-090 (the eval's Recorder and Replayer, harness/eval_run.py; fixed pepper and keys published as test values)
  - "docs/weaknesses.md W336 (no demo claim can be fast-tracked, even with the key), W334 (provider latency at demo time), W337 (damage sees nothing on blurred photos)"
  - "app/recommendation.py evaluate (recommendation-v5: every stage completed and current, coverage with no unclear or not-met condition, no open signal or case, every page read, claimant = policyholder, notice within 7 days, reserve within the adjuster's limit)"
  - "app/damage.py _assess (the damage prompt is the same text for every photo; the photo goes as an image)"
  - "app/imaging/detectors.py (the plate detector is an ONNX model; a photo with no plate it can vouch for is held as image_detection_uncertain, ADR-160)"
  - "command: PYTHONPATH=. .venv/bin/python -m scripts.demo.walk --in-process (with no key, on the real model's recording of 2026-12-17 and 2026-12-18: 113 of 113 steps; CL-60101 fast_track, paid once; CL-60102 late_notice; CL-60103 held while the case is open, paid after closure; CL-60104 reserve_above_fast_track_limit, a senior adjuster approves; CL-60105 coverage_unclear, missing driving_licence; CL-60106 coverage_not_met, never rejected)"
  - "evidence/demo-flow-recording.md (the recording runs: 2026-12-17, two attempts, Rs 0.26; 2026-12-18, one attempt, Rs 0.86 of the owner's Rs 300 cap; canary scans)"
  - "docs/weaknesses.md W380, W381 (the registration certificate, PAN copy and cheque are read but no rule checks them), W382 (one car for every claim), W383 (two damage replies disagree with their estimate), W384 (the originals in clear on disk)"
  - "command: .venv/bin/python -m pytest -q tests/integration/test_demo_outcomes.py"
revisit_when: The demo needs a stage result the recording does not hold (a prompt, rule or model change), or the demo state is ever used with data that is not synthetic
reviewed: true
---

## Context

The owner wants the main business flow shown end to end in the demo, fast-track
included, from data registered in advance (2026-12-17). On the current seed no claim can
be fast-tracked: the demo claims lack a policy schedule and a driving licence copy, so
coverage stays `unclear` even with the key (W336); without the key extraction, coverage
and damage never complete, so every claim keeps `stage_not_checked`. Pattern A also
depends on the provider's latency at demo time (W334). The rules themselves must not
change for the demo.

## Options

1. **Recorded replies of the real model, replayed by the seed, disclosed (recommended).**
   Three synthetic claims, one per recommendation (scripts/demo/flow.py): CL-60101 with
   every document a collision needs, CL-60102 reported 16 days late, CL-60103 with an
   estimate at twice the market rates from a garage of its own. The real model's replies
   for the extraction, coverage and damage prompts of CL-60101 and CL-60102 are recorded
   once in the sandbox, under a rupee cap (scripts/demo/record_flow.py), and committed as
   tokenised text (scripts/demo/recordings/flow_replies.json). The seed replays them
   through the gateway, so every check of a live call runs (prompt scan, image redaction,
   reply scan, parsers, the stages' own checks). A reply is keyed by a hash of the claim,
   the purpose, the model, the messages (document ids as stable references), the response
   format and the number of images; a prompt with no reply is held (`llm_unavailable`),
   never answered. Disclosure: one audit row `demo.recorded_reply` per replayed stage on
   the claim's trail (actor `demo_seed`), the seed's output, and a sentence for the
   presenter in docs/demo-script.md. Tokens must be the same on every machine, so the
   demo env file's TOKEN_PEPPER becomes a fixed, published test value (as the eval's,
   ADR-090); the vault and document keys stay random. Costs: the demo shows a recorded
   model answer, not a live one, for those two claims (said aloud); a prompt or model
   change makes the replay miss (held, visible in demo-check); a public pepper means demo
   tokens can be matched against guessed values, so a demo state must never hold real
   data (W370). Buys: the same end-to-end flow in patterns A and B, in seconds, with no
   key and no latency risk; the rules unchanged.
2. **No recording: fast-track only in pattern A.** Add the complete claim, and let the
   presenter run extraction, coverage and damage live with the key. Costs: pattern B
   cannot show the flow at all; pattern A shows it only if three live calls answer in
   time and the model judges every condition met (W334: 17 of 33 copilot questions were
   held in one hour). Buys: everything on screen is live.
3. **Write the stage results straight into the database.** Costs: the results are made
   up, not a model's answer, and no gateway check runs: the demo would present something
   the system never produced. Rejected.
4. **Option 1 plus a visible "recorded" badge in the web UI next to each stage.** Costs:
   web/ templates that another session is changing today; more to test before the freeze.
   Buys: the disclosure on screen, not only in the trail and the presenter's words. Can
   follow option 1.

## Decision

Option 1, chosen by the owner. It is the only option that shows the whole flow in both patterns
without changing a rule or making up a result, and every reply on screen is one the real
model gave to the same tokenised prompt, checked by the same gateway. In pattern A the
presenter can re-run any stage of CL-60101 live (Run coverage, Run damage, Run
extraction); the new run replaces the recorded one, and its outcome is the live model's.

**Fallback rule (advisor review relayed by the PM, 2026-12-17).** A recorded reply is
never edited, and the claims are never re-recorded until they pass. Every recording attempt
and its cost is recorded (evidence/demo-flow-recording.md). If the real model's replies had
not given fast_track (coverage `unclear`, as in W336), the choices were to change the
claim's documents, said openly as a change of input, or to present the real outcome. The
first recording that completed gave fast_track, so neither was needed. The demo seed
refuses a recording made by a stand-in model or cut short (`scripts/demo/recorded.py`
`usable`): every stage is then held.

**Change of input (owner, 2026-12-18), under the fallback rule.** The owner asked for every
flow claim to hold a full, consistent claim file, for CL-60101 to stay fast-track, and for
more flows. The flow set is now six claims: CL-60101 fast-track, CL-60102 late notice,
CL-60103 fraud (hold and release), CL-60104 above the fast-track limit, CL-60105 without a
driving licence copy (stopped for the document), CL-60106 a flood the EX-2 exclusion
applies to. Each holds a signed claim form, the policy schedule, a registration certificate,
the driving licence copy (not CL-60105), a PAN card copy, a cancelled cheque and the repair
estimate, every value the first canary of its class (as the web form), and one photo of its
own; each estimate lists what its photo shows, by eye, before any call. No Aadhaar copy (KYC
at policy issuance; the least data that identifies the payee) and no FIR (own damage, no
injury). The decision is unchanged. The recorder answers a prompt identical to a recorded
one from the recording and sends only the changed prompts (`scripts/demo/record_flow.py`;
each reply keeps its `recorded_at`). The run of 2026-12-18, one attempt and ₹0.86 of the
owner's ₹300 cap, gave each claim the outcome its flow was built for; two damage replies
disagree with their estimate and are kept as the model gave them (W383). The seed also
writes each claim's input as sent, values in clear, to `data/demo/originals/` (git-ignored)
so the owner can compare it with the masked screens (W384).

**The demo pepper touches tokenisation (red line 1).** Demo tokens can be tested against
guessed values (W370), so a demo state must never hold real data.

## Consequences

- `make demo` and `make demo-check` show CL-60101 fast-tracked and paid once with no key;
  the batch's Q1 to Q6 outcomes are unchanged (Q2 counts the batch only).
- A changed prompt, model name or document shows as a held stage in
  `make demo-check` (the flow scenes fail), not as a stale answer; the fix is a new
  recording run under a cap. A rule change is not in the key: it changes what the rules do
  with the recorded stages, as on a live run. A changed photo file is not in the key either
  (W374): `scripts/demo/flow_photos.py` makes the committed photos.
- The stage's own completion row names `adjuster_a`, the user the seed ran it as; the row
  `demo.recorded_reply` (actor `demo_seed`) follows each on the claim's trail (W372).
- The recording holds tokens only; a canary scan of it and of the seed output is in
  evidence/demo-flow-recording.md, and a test scans it on every run.
- Open: the web UI shows no badge on a recorded stage (option 4, W372).
- Open: the registration certificate, PAN copy and cheque are evidence, not checks: no rule
  compares them with the claim, the schedule or the payee (W380, W381).
- The six flow claims share one car and policy (the canaries hold one plate, VIN and engine
  number), while their photos show different car models (W382).
