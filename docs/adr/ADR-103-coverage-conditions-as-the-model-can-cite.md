---
id: ADR-103
title: The coverage prompt states each condition as something a page can show (licence as the exclusion it is, period from the claim record's date plus the schedule, the claim reference given), and the owner re-records
importance: high
criteria: [presented_claim, narrows_high_decision]
decided_by: human
status: accepted
date: 2026-12-14
sources:
  - docs/weaknesses.md W108 (the diagnosis table, measured on the replayed recording)
  - "command: uv run python -m harness.eval_gate (2026-12-14, recording of gpt-6-luna at 2026-12-14T06:46:15Z: coverage agreement 0.774, 24/31)"
  - "command: a replay with eval_run.Replayer that keeps each coverage exchange and compares the model's per-condition answer with the stored result (2026-12-14: 84 condition answers in 28 coverage calls, 0 changed by the system; 3 claims, all flood, made no call)"
  - tests/fixtures/synthetic/policy/motor_package_2026_1.json (EX-3 is an exclusion; DF-2 refers to the schedule)
  - ADR-034 (the system fixes the conditions and clauses; the model judges and points to evidence)
revisit_when: The re-recorded numbers come in; a licence copy, schedule or police report enters the eval packs in another form; a flood catalogue is added (W95)
reviewed: false
approved_in: Owner in chat in the fix-coverage-w108 session on 2026-12-14, answering "両方承認" to the question "ADR-103（案1）と ADR-104（カナリア追加を含む）を承認しますか？"
---

## Context

The first recording puts coverage agreement at 0.774 (24/31), below 0.80 (W108). Replayed
without a key, no system rule changed any of the model's 84 condition answers: the seven
misses come from what the prompt asks, not from citation checks or evidence matching.

- **Licence (EX-3), 4 claims expected `met`** (CL-40001, 40006, 40008, 40009): the catalogue
  asks "The person driving held a valid driving licence and was not under the influence."
  EX-3 is an exclusion ("we do not pay ... while the driver holds no valid licence or is
  under the influence"), but the statement asks the model to prove a negative (sobriety) and
  who drove, which no page can show. The model answered `unclear` each time, saying exactly
  that. The claim record in the prompt also lacks the licence number declared on the form,
  so the model cannot match the licence copy to the claim.
- **Period (DF-2), CL-40008**: the instruction "answer met only when a document page states
  it" with one evidence page made the model answer `unclear` because the accident date and
  the period are "on separate pages" (same reasoning in CL-40003, where it did not matter).
  The incident date is in the claim record already; the schedule page is the evidence.
- **Flood, 3 claims** (CL-40007 `met`, CL-30704 and CL-3070401 `not_met`): flood has no
  catalogue (ADR-034, W95), so no model call is made and the system answers `unclear`.
- **Latent: CL-40005** (expected `unclear`, agrees today): the model answered
  `accidental_external_damage: met` from an estimate for another claim reference and date.
  It agrees only because the licence condition abstains; fixing the licence alone would turn
  it into a wrong `met`. The claim record in the prompt does not carry the claim reference.

Every fix changes the coverage prompt, so the recording goes stale and the owner must
re-record (ADR-090).

## Options

1. **Re-state the conditions, keep gpt-6-luna, re-record (recommended).** In
   `app/coverage.py` only (the catalogue statements, the coverage instructions and the claim
   record block; `app/llm/prompts.py` and the gateway unchanged):
   - EX-3 as the exclusion it is: `met` when a licence copy page shows a licence valid on the
     incident date for the class of vehicle and no page says the driver was unlicensed or
     under the influence; `not_met` when a page shows the licence expired or that the driver
     was under the influence; `unclear` with no licence copy, or when its number differs from
     the one declared on the claim form. The claim record gives the declared licence number
     as its token (tokens only, red line 1 unchanged).
   - DF-2 and dates in general: the incident date of the claim record may be combined with
     the page that states the rest; cite that page (the schedule for the period).
   - The claim record gives the claim reference, and the instructions say a document that
     names another claim reference or another incident date does not evidence this claim
     (`unclear`). This guards CL-40005.
   Costs: one owner re-record (all 78 calls); the extraction numbers may move with the new
   recording; one more reading of EX-3 (absence of a DUI finding counts as the exclusion not
   applying), which is how the hand-checked labels already read it (W94). Buys: the four
   licence claims and CL-40008 become answerable; flood stays a known gap (W95).
   Expected 28/31 if the model answers as its rationales suggest: not measured until the
   owner re-records.
2. **Option 1 plus a flood catalogue** (OD-2.5 flood peril; EX-2 with EP-1 for engine water).
   Buys CL-40007 if the model reads EP-1 on the schedule. CL-30704 and its variant have no
   schedule, so "EP-1 absent" cannot be read and the honest answer stays `unclear` against a
   `not_met` label (a label question, W93). Costs: a new catalogue under ADR-034, more prompt
   surface on the M2 day, a larger re-record diff.
3. **A system rule for the licence without a prompt change** (compare extracted validity dates
   with the incident date). The recording stays valid, but extraction does not capture
   validity dates (a prompt change anyway), the system would overrule the model's judgement,
   and CL-40005 would become a wrong `met`. Not honest; rejected.
4. **Change the model.** The model's abstentions are correct readings of what it was asked;
   another model would meet the same statements. An external commitment for no gain.
5. **Relabel the licence condition `unclear` (Spec-Change).** Raises agreement by rewarding
   abstention, which is what W93 warns against. Not recommended.

## Decision

Option 1, approved by the owner. The flood catalogue of option 2 is not dropped: it moves
into ADR-104 (the wording set and a catalogue per peril), approved with this decision.

## Consequences

The coverage prompt becomes `coverage-v2`, so the recording of 2026-12-14 is stale for every
coverage call: the ai gate stays red until the owner re-records. The extraction prompts do
not change. The re-recorded numbers, the full confusion table and the safety counts
(rejections, leaks, held runs) go into W108. EX-3 is now read as an exclusion: the absence of
a page showing the driver unlicensed or under the influence, with a valid licence copy that
matches the declared number, is `met`; that reading is the owner's, and a claims expert
should confirm it (W94). The licence token on the claim record is a token, never the value
(red line 1).
