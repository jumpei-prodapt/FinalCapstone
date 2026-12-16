# E30. The damage in the photos compared with the repair estimate

Requirement 1 (basic) asks for damage read from photos "compared with the repair
estimate"; Q1 asks for it on CL-30418 (estimate ₹1,80,000). Contract:
[ADR-146](../docs/adr/ADR-146-damage-compared-with-estimate.md) (owner, 2026-12-16).
Requirement id `DAMAGE-COMPARED-WITH-ESTIMATE` (functional gate).

## 1. What is built

A completed `POST /claims/{id}/damage` run now returns `estimate_comparison`: each line of
the claim's latest itemised estimate against the damage the model read from the redacted
photos, by a fixed item-to-part table (`app/damage_estimate.py`, version `items-v1`, 15
item names) matched by the keyed MAC the item name is stored with (no clear name
compared, no model involved in the matching).

| Rule | Outcome | When |
|---|---|---|
| C1 | `unclear` | the item is not in the table |
| C2 | `no_visible_part` | labour, or a part a photo of the outside cannot show |
| C3 | `seen_in_photos` | a photo shows damage on one of the line's parts |
| C4 | `unclear` | nothing on the line's parts, but damage on part `other` |
| C5 | `not_seen` | otherwise |
| S1 | check `replace_for_minor_damage` | a replacement line whose parts show minor damage only: a question for the surveyor |

Damage on a part no line covers is listed apart (`seen_without_estimate_line`). Nothing
is stored; the recommendation, the reserve and the claim status do not change (Q1 stays
`standard_review` with reserve ₹1,79,000). A held run returns `estimate_comparison: null`,
never part of one. The response carries line numbers, amounts and codes, never an item
name. The photos screen (写真) shows it as its own section; without `OPENAI_API_KEY` every
damage run is held, so the section says there is no comparison.

## 2. Tests

| Test | What it shows |
|---|---|
| [tests/acceptance/test_damage_vs_estimate.py](../tests/acceptance/test_damage_vs_estimate.py) (`DAMAGE-COMPARED-WITH-ESTIMATE`) | On CL-30418 with its 3 photos and 4-line estimate: C3, C5, C3 with S1, C2; damage with no line listed; status unchanged; no item name and no rejection or fraud word in the reply; `other` damage makes unseen lines C4; a run held on the second photo returns no comparison, and no canary reaches the logs or audit rows |
| [tests/unit/test_damage_estimate.py](../tests/unit/test_damage_estimate.py) | Each rule C1 to C5, S1 in six cases (incl. unclear severity and a repair line), damage no line covers (never `other`), no estimate, line order, every table row in the vocabulary |
| [tests/integration/test_damage_estimate_run.py](../tests/integration/test_damage_estimate_run.py) | A garage wording not in the table is C1; matching ignores case and spacing; a canary name inside an item name never reaches the reply, logs, audit rows or prompts; no photos is still 409 `no_photos`; no estimate; the latest estimate is used; the table's names pass the recognisers as reference data |
| [tests/integration/test_photos_estimate_ui.py](../tests/integration/test_photos_estimate_ui.py) | AppTest of the photos screen: the section with each outcome, the S1 question, amounts, no item name, no canary; a held run shows no comparison |

## 3. Outcomes on the demo claims (fake model)

`uv run python -m scripts.eval_damage_vs_estimate --fake`, 2026-12-16, commit 0ea8ef3
([fake/summary.json](damage-vs-estimate/fake/summary.json),
[fake/results.json](damage-vs-estimate/fake/results.json)).

Each of the 8 synthetic claims with photos is filed in its own in-process app as the demo
seed files it, then the damage run goes through the app's own redactor (the default
detectors of ADR-056) and gateway. The stand-in model answers each photo with its entry
in [labels.json](damage-vs-estimate/labels.json): visible damage per photo, labelled by
the coding agent from the fixture photos (one annotator, unreviewed). So this run shows
the comparison's plumbing and outcomes on the demo data; it measures nothing about the
model, and its agreement with the labels (32 of 32 lines) is 1.0 by construction.

Estimate lines on every claim but CL-30704: 1 rear bumper assembly, 2 boot lid repair and
paint, 3 tail lamp unit, 4 labour and consumables.

| Claim | Run | Lines: outcome (rule) [check] | Damage with no line |
|---|---|---|---|
| CL-30418 (Q1) | completed | 1 seen (C3); 2 seen (C3); 3 not_seen (C5); 4 no_visible_part (C2) | — |
| CL-30431 | completed | as CL-30418 (the same photos, a resubmission) | — |
| CL-30502 | completed | 1 seen; 2 seen; 3 not_seen; 4 no_visible_part | — |
| CL-30611 | completed | 1 seen; 2 seen; 3 not_seen; 4 no_visible_part | quarter_panel_right |
| CL-30612 | completed | 1 seen [replace_for_minor_damage]; 2 not_seen; 3 not_seen; 4 no_visible_part | — |
| CL-30613 | completed | 1 seen; 2 not_seen; 3 seen; 4 no_visible_part | quarter_panel_left |
| CL-30701 | completed | 1 seen; 2 seen (tailgate); 3 not_seen; 4 no_visible_part | — |
| CL-30702 | completed | 1 not_seen; 2 not_seen; 3 not_seen; 4 no_visible_part | — |

What it tells the adjuster on these labels: on CL-30418 (Q1) no photo shows the tail
lamp line (₹24,000), a question for the surveyor; CL-30702's photo shows none of the
rear-end work it is estimated for; CL-30612's bumper is replaced for a scratch. None of
these is a finding: a part can be damaged out of frame.

All 8 runs completed with the default detectors (no photo held). Outputs were scanned:
0 item names and 0 canary hits in the JSON files.

## 4. Real model: not measured yet

The owner runs it with their key (12 photo calls, about ₹0.62 at E23's measured ₹0.0514 a
photo; an estimate, not a measurement):

```bash
uv run --env-file .env python -m scripts.eval_damage_vs_estimate
```

It writes `evidence/damage-vs-estimate/real/` and reports, against the agent-made labels:
line outcomes agreeing, the label-to-run outcome table, and parts named per claim
(precision and recall). Against agent labels on 9 synthetic photos this is a weak check,
not an accuracy figure. Part matching on real claim photos is **unmeasured**: no part
labels exist for real photos (W57, W231).

## 5. Gaps

W230 (table coverage and wording), W231 (unmeasured accuracy), W232 (not used by the
recommendation), W233 (`not_seen` is per run, not per claim) in
[weaknesses.md](../docs/weaknesses.md).
