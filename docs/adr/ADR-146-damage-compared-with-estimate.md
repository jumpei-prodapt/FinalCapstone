---
id: ADR-146
title: The damage run compares the damage seen in the photos with the latest estimate's lines through a fixed item-to-part table, at run time and stored nowhere, as evidence for the adjuster that changes no recommendation, reserve or status
importance: high
criteria: [spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the damage-vs-estimate session on 2026-12-16, three questions answered with the recommended option: "A 実行時・根拠表示のみ (Recommended)" (3a and 4a), "C1〜C5 と S1 (Recommended)" (1a with rules C1 to C5 and S1), "要件 ID と受入テストを追加 (Recommended)" (5). After the decision advisor''s review, the owner approved renaming C5 to not_seen_in_photos in the same chat ("not_seen_in_photos に改名 (Recommended)")'
date: 2026-12-16
sources:
  - "assignment PDF, Requirement 1 (basic): 'classify damaged parts and severity from photos ... and compare with the repair estimate' (kept locally, not in git)"
  - "PLAN.md section 8, row Q1 (expects 'comparison of photo damage with the estimate'; failure: 'treating the estimate as the payout')"
  - "app/damage.py (PARTS, DAMAGE_TYPES, SEVERITY_RANK; nothing stored, ADR-046, ADR-047, ADR-128)"
  - "app/fraud/models.py EstimateItem (item_tokenised, item_mac, amount_paise) and app/fraud/service.py item_mac (keyed MAC of rules.item_key, ADR-051)"
  - "app/reserve.py _materials (the parts catalogue matched to estimate lines by the same MAC, ADR-062)"
  - "command: python3 -c \"import json; print(sorted(json.load(open('evidence/datagen-v2/sample/market_rates.json'))))\" (the 15 item names the synthetic data uses)"
  - "docs/weaknesses.md W57, W58, W60; docs/scope-matrix.md section 4 (W60: comparison not built)"
  - "command: uv run python -m scripts.eval_damage_vs_estimate --fake (the outcomes on the 8 demo claims with photos, evidence/damage-vs-estimate.md)"
  - "command: uv run python -c \"import scripts.datagen.nearreal.estimates as e; print(sorted({n for z in e.MARKET_RATES.values() for n in z}))\" (31 canonical near-real item names; 14 are in the table)"
  - "PM decision advisor's review of ADR-146, relayed 2026-12-16 (expected parts, the rename, S1 wording, same estimate on screen, coverage limit)"
revisit_when: Garages send part codes on estimates; part or severity labels exist for real photos; the owner wants the comparison to move the recommendation; or damage runs are stored (W57)
---

## Context

Requirement 1 asks that the damage read from photos be compared with the repair estimate,
and Q1 expects that comparison for CL-30418 (estimate ₹1,80,000). The damage run
(`POST /claims/{id}/damage`) returns parts, damage types and severities from a fixed
vocabulary and stores nothing; the estimate lines are stored with a keyed MAC of their
normalised name (ADR-051), and the photos screen shows them next to the damage with the
instruction to compare by eye. Nothing compares them (W60). Four things need deciding:
how a line maps to a part, what each line's result is, where it is computed, and what it
may change.

## Options

**1. Matching an estimate line to parts**

- 1a. A fixed table in code from the normalised item name (`item_key`) to the parts of
  the damage vocabulary it covers, matched by the same keyed MAC as the market rates and
  the parts catalogue. Deterministic, no clear item name compared, re-runnable. A garage
  that words an item differently is not matched (`unclear`) until the table grows.
- 1b. Ask the model to match lines to parts. Handles any wording, but sends the
  garage's text to the model, is not reproducible, and the copilot's output would decide
  what counts as evidence. Rejected.

**2. Result per line** (with 1a)

Each estimate line gets one outcome, by named rules, first match wins:

| Rule | Outcome | When |
|---|---|---|
| C1 | `unclear` | the line's item is not in the table |
| C2 | `no_visible_part` | the table says the item is work or a part a photo of the outside cannot show (labour and consumables, engine, wiring, interior, radiator support) |
| C3 | `seen_in_photos` | at least one photo shows damage on one of the line's parts |
| C4 | `unclear` | no photo shows damage on the line's parts, but some photo shows damage on part `other` (it may be this part) |
| C5 | `not_seen_in_photos` | otherwise: no photo shows damage on the line's parts |

Damage seen on a vocabulary part that no line covers is listed separately
(`seen_without_estimate_line`); part `other` is never listed there, since it cannot be
placed.

Every line also returns `expected_parts`, the parts the table looks for (empty for C1 and
C2), so an adjuster can check a `not_seen_in_photos` line against the photos: the
screen shows no item name (W61), only the line number and amount.

One severity check, S1 `replace_for_minor_damage`: the table marks the line as a
replacement (an "assembly" or "unit" line) and every damage seen on its parts is
`minor`. It is a rule of thumb and a question for the adjuster ("could this be
repaired?"), not a finding, and is labelled so on screen. Its source is ordinary
repair-or-replace practice, not an IRDAI rule, and it is unmeasured. A line seen with
`unclear` severity only gets no check.

The model reports damage, not which parts a photo shows. So C5 cannot tell a part that
was photographed and undamaged from one out of frame; the code says what is known,
`not_seen_in_photos` (renamed from `not_seen` with the owner's approval after review).

Outcome codes are neutral and say what the photos show; no code or wording says
inflated, suspicious, fraud, reject or decline. The screen says "Not seen in these
photos".

**3. Where it is computed**

- 3a. At run time, inside the damage run's response (`estimate_comparison`, with the
  estimate id), from the claim's latest estimate read with the photos. The photos screen
  shows its estimate lines from the recommendation's reserve basis, so it says whether
  that basis is the same estimate and asks to recompute when it is not. Nothing new is stored, retention and
  W57 are unchanged, and a held run gives no comparison at all (`null`). The comparison
  is only as current as the run; a repeat run calls the model again (W57).
- 3b. Stored with a stored damage run. The recommendation could read it, but it changes
  W57 and the retention design (new rows of model output to keep and delete) and needs a
  migration the day before the freeze. Not now.

**4. What it affects**

- 4a. Evidence only: shown to the adjuster on the photos screen and in the API
  response. It does not change the recommendation, the reserve or the claim status. The
  eval gate and the demo stay as they are (Q1: `standard_review`, reserve ₹1,79,000).
- 4b. A recommendation reason: a `not_seen_in_photos` line or `seen_without_estimate_line` damage
  gives `standard_review` with a new reason code. Needs 3b, moves the recommendation's
  rules and their acceptance tests, and could change fast-track results on the demo
  claims. After the freeze at the earliest.

**5. Spec**

A new requirement id `DAMAGE-COMPARED-WITH-ESTIMATE` in the `functional` gate of
`harness/required.yaml`, with an acceptance test in `tests/acceptance/`: protected paths,
so a `Spec-Change:` commit.

## Decision

The owner chose the recommended options: 1a, the rules C1 to C5 and S1 as above, 3a, 4a,
and the spec change in 5. The deciding reason: the comparison closes the basic requirement with
evidence the adjuster can check line by line, without moving any figure the panel sees
in the demo the day before the freeze.

The table (`app/damage_estimate.py`, version `items-v1`) covers the 15 item names of the
synthetic data's market rates; its keys are the insurer's reference names, which already
pass the recognisers when loaded as market rates (ADR-051), and a unit test runs the
recognisers over them. The response carries line numbers, amounts, part codes and
outcome codes, never an item name (the garage's text).

## Consequences

- Requirement 1's comparison exists and is tested; W60's "does not compare the
  photographed damage with the estimate lines" is closed for display, and remains open for
  the recommendation (4b).
- Part matching is only as good as the model's part reading, which is unmeasured (no part
  labels, W57). The comparison's accuracy on real photos is unmeasured for the same
  reason; on the synthetic fixtures it is shown with the fake model only, and a real-model
  run can be scored only against agent-made labels (W231).
- A garage that names its items differently gets `unclear` lines until the table grows;
  part codes on estimates (W61) would remove the table. The table covers all 15 names of
  the demo seed and generator v2, but only 14 of the near-real generator's 31 canonical
  names, and its misspelt lines ("bumpar assy") none, so most near-real lines would be
  `unclear` (W230).
- Not done after review: counts per outcome code in the `damage.completed` audit row (a
  cheap trail, optional in the review). The approved design stores nothing new; the
  measurement script counts outcomes instead.
- The table is code, so a new item needs a code change and review, not a reference-data
  load by the claims manager.
