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
| C5 | `not_seen_in_photos` | otherwise (the model reports damage, not which parts a photo shows: a part out of frame looks the same as an undamaged one) |
| S1 | check `replace_for_minor_damage` | a replacement line whose parts show minor damage only: a rule of thumb, unmeasured, a question for the adjuster |

Every line names the parts the table looked for (`expected_parts`), and the response
names the estimate it compared. Damage on a part no line covers is listed apart
(`seen_without_estimate_line`). Nothing
is stored; the recommendation, the reserve and the claim status do not change (Q1 stays
`standard_review` with reserve ₹1,79,000). A held run returns `estimate_comparison: null`,
never part of one. The response carries line numbers, amounts and codes, never an item
name. The photos screen (写真) shows it as its own section, and says whether the reserve
basis shown below it is from the same estimate (and asks to recompute if not); without
`OPENAI_API_KEY` every damage run is held, so the section says there is no comparison.
The design was reviewed by the PM's decision advisor before the owner approved it; the
review added `expected_parts`, the rename of C5 from `not_seen`, the S1 label and the
same-estimate check.

## 2. Tests

| Test | What it shows |
|---|---|
| [tests/acceptance/test_damage_vs_estimate.py](../tests/acceptance/test_damage_vs_estimate.py) (`DAMAGE-COMPARED-WITH-ESTIMATE`) | On CL-30418 with its 3 photos and 4-line estimate: C3, C5, C3 with S1, C2; damage with no line listed; status unchanged; no item name and no rejection or fraud word in the reply; `other` damage makes unseen lines C4; a run held on the second photo returns no comparison, and no canary reaches the logs or audit rows |
| [tests/unit/test_damage_estimate.py](../tests/unit/test_damage_estimate.py) | Each rule C1 to C5, S1 in six cases (incl. unclear severity and a repair line), damage no line covers (never `other`), no estimate, line order, every table row in the vocabulary |
| [tests/integration/test_damage_estimate_run.py](../tests/integration/test_damage_estimate_run.py) | A garage wording not in the table is C1; matching ignores case and spacing; a canary name inside an item name never reaches the reply, logs, audit rows or prompts; no photos is still 409 `no_photos`; no estimate; the latest estimate is used; the table's names pass the recognisers as reference data |
| [tests/integration/test_web_replaces_workbench.py](../tests/integration/test_web_replaces_workbench.py) | The Streamlit AppTest `test_photos_estimate_ui.py` was removed with Streamlit ([ADR-169](../docs/adr/ADR-169-htmx-only-ui-streamlit-removed.md)). Its checks now run on the HTMX photos tab: each estimate line against the photos, and a held run shows no comparison. Whether the compared estimate is the reserve basis's estimate is no longer shown ([W343](../docs/weaknesses.md)) |

## 3. Outcomes on the demo claims (fake model)

`uv run python -m scripts.eval_damage_vs_estimate --fake`, 2026-12-16, commit 5d8f147
([fake/summary.json](damage-vs-estimate/fake/summary.json),
[fake/results.json](damage-vs-estimate/fake/results.json)).

Each of the 8 synthetic claims with photos is filed in its own in-process app as the demo
seed files it, then the damage run goes through the app's own redactor (the default
detectors of ADR-056) and gateway. The stand-in model answers each photo with its entry
in [labels.json](damage-vs-estimate/labels.json): visible damage per photo, labelled by
the coding agent from the fixture photos (one annotator, unreviewed). So this run shows
the comparison's plumbing and outcomes on the demo data; it measures nothing about the
model; no accuracy figure comes from it.

Outcome codes on the 32 estimate lines: 13 `seen_in_photos`, 11 `not_seen_in_photos`,
8 `no_visible_part` (the labour lines), 0 `unclear`; 1 S1 question; 2 claims with damage
on a part no line covers.

Estimate lines on every claim but CL-30704: 1 rear bumper assembly, 2 boot lid repair and
paint, 3 tail lamp unit, 4 labour and consumables.

| Claim | Run | Lines: outcome (rule) [check] | Damage with no line |
|---|---|---|---|
| CL-30418 (Q1) | completed | 1 seen (C3); 2 seen (C3); 3 not seen in photos (C5); 4 no_visible_part (C2) | — |
| CL-30431 | completed | as CL-30418 (the same photos, a resubmission) | — |
| CL-30502 | completed | 1 seen; 2 seen; 3 not seen in photos; 4 no_visible_part | — |
| CL-30611 | completed | 1 seen; 2 seen; 3 not seen in photos; 4 no_visible_part | quarter_panel_right |
| CL-30612 | completed | 1 seen [replace_for_minor_damage]; 2 not seen in photos; 3 not seen in photos; 4 no_visible_part | — |
| CL-30613 | completed | 1 seen; 2 not seen in photos; 3 seen; 4 no_visible_part | quarter_panel_left |
| CL-30701 | completed | 1 seen; 2 seen (tailgate); 3 not seen in photos; 4 no_visible_part | — |
| CL-30702 | completed | 1 not seen in photos; 2 not seen in photos; 3 not seen in photos; 4 no_visible_part | — |

What it tells the adjuster on these labels: on CL-30418 (Q1) no photo shows the tail
lamp line (₹24,000), a question for the surveyor; CL-30702's photo shows none of the
rear-end work it is estimated for; CL-30612's bumper line is a replacement where only a minor scratch is seen (S1). None of
these is a finding: a part can be damaged out of frame.

All 8 runs completed with the default detectors (no photo held). Outputs were scanned:
0 item names and 0 canary hits in the JSON files.

## 4. Real model (owner's run)

The owner ran it with their key on 2026-12-16 09:10 UTC, gpt-6-luna, commit 5e90041
([real/summary.json](damage-vs-estimate/real/summary.json),
[real/results.json](damage-vs-estimate/real/results.json)):

```bash
uv run --env-file .env python -m scripts.eval_damage_vs_estimate
```

**Cost not recorded:** the run left no token or cost field in its files, and no log was
kept. 12 photo calls at E23's measured ₹0.0514 a photo would be about ₹0.62, which is an
estimate, not a measurement of this run.

All 8 claims completed through the default redactor, none held.

| | Real model | Fake run (§3) |
|---|---|---|
| `seen_in_photos` | 14 | 13 |
| `not_seen_in_photos` | 10 | 11 |
| `no_visible_part` | 8 | 8 |
| `unclear` | 0 | 0 |
| S1 `replace_for_minor_damage` | 2 | 1 |

Q1 (CL-30418): line 1 rear bumper seen, line 2 boot lid seen, line 3 tail lamp not seen in
the photos, line 4 labour no visible part, as in the fake run. A person has not yet
checked these 4 lines by eye against the photos; the only check so far is the agent-made
labels, which agree on all 4.

Beside the agent-made labels (`against_labels`; labels made by the coding agent, one
annotator, unreviewed): 31 of 32 line outcomes agree. Parts named per claim: 18 by the
run, 15 in the labels, 15 in both. These are a diagnostic against a weak reference, not
an accuracy figure.

Where the run and the labels differ:

- **CL-30702, line 1 (rear bumper):** the labels record no visible damage in this claim's
  one photo, so the line is `not_seen_in_photos`; the run reported minor damage on the
  rear bumper, so the line is `seen_in_photos` and also gets the S1 question. That is the
  one disagreeing line and the second S1 check (the first, CL-30612 line 1, is in the
  labels too). Which reading is right was not rechecked by a second person.
- **CL-30611:** the run also named `front_door_right` and `rear_door_right`, which the
  labels do not have (they have `quarter_panel_right` on that side). No estimate line
  covers the doors, so they are listed as damage with no estimate line, beside
  `quarter_panel_right`. Not rechecked either.
- **CL-30702:** `rear_bumper` is the third part the run named beyond the labels.

So on these synthetic photos the model named more damage than the agent's labels, never
less (no labelled part was missed). Whether the extra damage is real is open. Part
matching on real claim photos is still **unmeasured**: no human part labels exist
(W57, W231). For the presentation, Q1 runs live with the key; a masked screenshot of the
section, with the date and the model name, goes in `evidence/ui/`.

## 5. Gaps

W230 (table coverage and wording), W231 (unmeasured accuracy), W232 (not used by the
recommendation), W233 (`not_seen_in_photos` is per run, not per claim) in
[weaknesses.md](../docs/weaknesses.md).
