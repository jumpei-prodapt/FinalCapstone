# The plate redactor without LPD-YuNet: damage recall and ADR-160 (c)

Measured 2026-12-17, redactor `1e128ff` (task/small-plates, the commit of
[detectors-single-vs-stack.md](detectors-single-vs-stack.md)). Steps 1 and 2 of W304's
next action, approved by the owner with a ₹20 cap. **The app's redactor was not changed**;
any change waits for a new high ADR after the presentation.

The arm is `no_lpd`: the stack (shape detector, YOLOv9-t, text rows) with LPD-YuNet finding
nothing, under the stack's own blur and release rule.

## 1. Damage recall with the model

Same method as [blur-damage-tradeoff.md](blur-damage-tradeoff.md): the 38-photo sent set,
prompt `damage-v3`, model `gpt-6-luna`, 5 runs, through the gateway. Only the arm's blurred
output was sent (no unblurred photo). The arm sends 31 of the 38 strictly, releases 3 more
under ADR-118's evaluation rule and holds 4 (`image_detection_uncertain`), so it scores on
fewer photos than P1. Scored on the 32 photos every run of every arm here assessed:

| Arm | Recall, median | Range (5 runs) | Precision range |
|---|---|---|---|
| Stack without LPD-YuNet | 0.506 | 0.470–0.530 | 0.736–0.800 |
| P1 (stack as on 1e128ff) | 0.325 | 0.301–0.386 | 0.641–0.800 |
| P4b (model box cap, valid p95) | 0.470 | 0.446–0.494 | 0.717–0.769 |

Per run, without LPD-YuNet: 0.470, 0.506, 0.506, 0.506, 0.530.
ADR-160's B as built ([adr160-b-damage-recall.json](adr160-b-damage-recall.json)) scored
0.447–0.494 on its own common set of 33 photos; it is not on the same 32 photos, so read
it as "about the same", not as a difference.

Cost: 5 runs, 170 calls, **₹6.96** measured (ledger of this experiment, cap ₹20; the
script refuses a run whose estimate crosses the cap and any call past it). 2 timeouts
(runs 2 and 5), 0 refusals. File: [no-lpd-damage-recall.json](no-lpd-damage-recall.json).

## 2. ADR-160 condition (c), per photo (no model)

Photos sent with a labelled plate sharp, by position in the split's sorted photo list
(hashes in [no-lpd-plates-per-photo.json](no-lpd-plates-per-photo.json); no file name, box or
plate text):

| Split | Photos | Stack | Without LPD-YuNet | Sharp only without LPD-YuNet | Sharp only in the stack |
|---|---|---|---|---|---|
| test | 882 | 0 | 0 | — | — |
| valid | 1765 | 5 | 5 | **13, 695** | 44, 1063 |
| train, small-plate photos | 453 | 14 | 13 | — | 4210 |

**Condition (c) fails on valid:** the arm sends 2 photos with a plate sharp that the stack
blurs. Plate counts per split were reported earlier (valid 6, train small 15); this page
counts photos, which is why the numbers differ.

## Reading

Removing LPD-YuNet lifts damage recall from P1's level to about B's, but it is not a safe
drop-in: on valid it trades 2 sharp photos for 2 others. The next step (after the
presentation, its own high ADR) is to find what in the stack blurs photos 13 and 695 of
valid and whether a narrower role for LPD-YuNet keeps them blurred.

## How to reproduce

As in [blur-damage-tradeoff.md](blur-damage-tradeoff.md), from a checkout of `1e128ff` with
this script, a results folder holding that experiment's `offline.json`, and the key passed to
the process only:

```bash
uv run --env-file .env python -m scripts.experiments.blur_damage_tradeoff \
  send --pattern P1 --arm no_lpd --rep 1 --cap-inr 20      # reps 1 to 5
uv run python -m scripts.experiments.blur_damage_tradeoff --out <P1 results> variant-report \
  --variant-out <these results> --variant-name no_lpd --label "stack without LPD-YuNet" \
  --report evidence/no-lpd-damage-recall.json
uv run python -m scripts.experiments.blur_damage_tradeoff arms-photos --split valid  # test, train-small
```

## Not measured

- No pilot run; the 5 runs are all scored.
- B was not re-run on the same 32 photos.
- One non-Indian plate set (W175), as before.
