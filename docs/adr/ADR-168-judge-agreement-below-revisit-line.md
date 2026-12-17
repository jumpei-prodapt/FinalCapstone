---
id: ADR-168
title: "ADR-133's revisit condition is met: the real judge agrees with the calibration labels below 0.8 on faithful (kappa 0.77) and citation support (0.60); keep the judge for the presentation and report those two scores as estimates, then find the cause before changing the rubric"
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-17
sources:
  - "command: uv run --env-file .env python -m scripts.llm_judge --live --max-inr 150 (run 2026-12-17 08:14-08:42 UTC, app main a0495d9; output evidence/llm-judge/eval-live/results.json, keys calibration.agreement and calibration.rows)"
  - "command: python3 compares calibration.rows of evidence/llm-judge/eval-live/results.json with labels.faithful of scripts/llm_judge/calibration.json (faithful = statements > 0 and supported == statements; an item with no source is not faithful): judge stricter on cal-30, cal-69, cal-74, cal-79, cal-81, cal-84, cal-100; more lenient on cal-82, cal-86, cal-88 (run 2026-12-17)"
  - scripts/llm_judge/rubric.py (judge-v1; grounding step 3 says a source supports the answer when it supports at least one statement)
  - evidence/llm-judge.md sections 3.3 (the owner's readings) and 3.4 (agreement table)
  - docs/adr/ADR-133-llm-judge-for-copilot-answers.md (revisit_when)
revisit_when: The owner decides; or a re-run of calibration with a changed rubric or judge model
approved_in: "Owner in chat in the copilot-real-run session on 2026-12-17, answering which option of ADR-168 to take: 「推奨案で承認」 (the agent's recommendation: option 1 for the presentation, then option 2)"
---

## Context

ADR-133 says to revisit the judge if its agreement with the calibration labels is below
0.8 on any metric. The first real run, on 2026-12-17, measured agreement against the 100
calibration items with `gpt-6.1-terra` as the judge:

| Metric | Accuracy | kappa [95%] | Disagreements | Judge stricter / more lenient |
|---|---|---|---|---|
| Abstained | 0.950 | 0.810 [0.607, 0.960] | 5 of 100 | — |
| Relevant | 0.960 | 0.834 [0.641, 0.965] | 4 of 100 | — |
| Faithful | 0.885 | **0.769** [0.626, 0.885] | 10 of 87 | 7 / 3 |
| Citation support | 0.860 | **0.599** [0.394, 0.774] | 13 of 93 | 11 / 2 (from the counts) |

**The condition is met on two metrics: faithful and citation support.**

- For abstained and relevant, only the point estimates are above 0.8. The intervals start
  at 0.61 and 0.64.
- **Faithful.** The judge is stricter than the labels on 7 items (cal-30, cal-69, cal-74,
  cal-79, cal-81, cal-84, cal-100) and more lenient on 3 (cal-82, cal-86, cal-88).
- **Citation support.** Per-source verdicts are not stored. From the counts (68 judged as
  supporting against 77 labelled), 11 of the 13 differences are the judge saying "does not
  support" where the label says "supports", and 2 are the reverse.

**What may cause it, not measured.**

- The owner's readings in llm-judge.md 3.3 that bear on these two metrics:
  - **A plain abstention's side remark is not a factual statement.** The rubric skips
    only "statements that only say what the answer cannot tell". A side remark is not
    skipped, so the judge can count it as an unsupported statement. That would make the
    judge stricter on faithful.
  - **A gross figure given as the assessed loss is unfaithful** (cal-86). cal-86 is one
    of the 3 items where the judge is more lenient.
  - **A vague hedge is unfaithful when the source gives the details** (cal-82). cal-82
    is also one of the 3 lenient items.
- **One reading is already in the rubric**: "a source that supports one statement
  supports the answer" (`rubric.py`, grounding step 3). It does not explain the 11
  citation-support differences, and their cause is not known.
- The owner's other reading, that an answer giving other information does not abstain,
  bears on `abstained`, not on these two metrics.

**What depends on these two metrics.** The judge's numbers are going to be presented on
2026-12-18:

- faithfulness on the eval set, 0.904 as a mean and 0.762 (125/164) fully faithful;
- citation support, 173/173.

## Options

1. **Keep the judge and the rubric; report the two scores as estimates.** Faithfulness and
   citation support are shown beside their kappa, and nothing changes before the
   presentation.
   - Costs nothing.
   - The two numbers stay estimates from a judge of moderate agreement.
2. **Find the cause first.** Store the judge's per-source verdicts and the per-statement
   verdicts of the grounding call in the calibration rows. The rows are ids and booleans,
   no text, so this is a code change to `scripts/llm_judge/run.py`. Then re-run only the
   calibration and read the 10 + 13 differences item by item.
   - The calibration re-run costs about ₹18. The calibration made 187 of the run's 549
     judge calls (100 relevance and 87 grounding), and the 549 cost ₹52.87; ₹18 is that
     share of the cost, at the average cost of a call.
   - It decides what option 3 or 4 should change, if anything. It does not change any
     reported score by itself.
3. **Rubric `judge-v2`: write the readings the labels follow and the rubric lacks into its
   text, then re-run the calibration.** Those readings are the abstention's side remark,
   the gross figure as the assessed loss, and the vague hedge.
   - The calibration re-run costs about ₹18; with the eval set, about ₹61.
   - It changes what the judge measures, so `judge-v1` and `judge-v2` scores do not
     compare.
   - Without option 2 first, it may fix readings that are not the cause, especially for
     citation support.
4. **A stronger or different judge model.** It costs more per call and needs a price in
   `scripts/llm_judge/budget.py`. A change of judge model is itself a revisit condition of
   ADR-133.
5. **More items checked by a person.** Only 10 of the 100 were checked by the owner
   (W186). This costs the owner's time, not money, and it tests the labels, not the judge.

## Decision

**Accepted by the owner on 2026-12-17: option 1 for the presentation, then option 2.**
Options 3 or 4 follow only if option 2 shows what to change. This was the agent's
recommendation; the owner approved it in chat.

- This replaces the agent's first recommendation of 1 then 3. That one rested on a cause,
  "the rubric lacks the reading 'one statement supports the answer'", which was wrong: the
  rubric already says it.
- The judge's known errors go both ways, mostly stricter: faithful 7 against 3, citation
  support 11 against 2. So the presented 0.762 fully faithful and 173/173 citation
  support may be somewhat low or high. They are estimates, and they are reported as
  estimates.
- ADR-133 is not changed by this record. Changing it needs the owner's approval line.

## Consequences

- evidence/llm-judge.md 3.4 says that the condition is met and that faithful and citation
  support are estimates. This holds whichever option is chosen.
- Option 2 is a code change in `scripts/llm_judge/` (a task of its own) and about ₹18.
- Options 3 and 4 mean a new rubric version or a new judge model, and a re-run. Option 4
  also reopens ADR-133 on the judge model.
- Left open whatever is chosen: tool-based answers cannot be grounded by any option here
  (W330).
