# Copilot answer quality, judged by a model (E24, ADR-133)

The eval gate (E3, [metrics.md](metrics.md) §1) scores extraction, coverage and citations
with fixed rules. This page covers what the gate does not score: the copilot's free-text
answers. A second model, the **judge**, scores them against a written rubric.

**Judge scores are estimates, not ground truth.** Each score is reported with the judge's
agreement with the calibration labels (section 3: 100 items labelled by the agent, Codex and Antigravity, 10 of them checked by the owner), and no judge score is a gate threshold:
`eval/` and `eval/thresholds.yaml` are unchanged.

Status on 2026-12-16: the full pipeline is built and runs offline with the stand-in
model. **The real-model run has not been done yet.** It is one command for the owner
(section 5). No number on this page comes from a real model.

## 1. Method

Command: `uv run python -m scripts.llm_judge`. Code is in
[scripts/llm_judge/](../scripts/llm_judge/). Tests are
[tests/unit/test_llm_judge.py](../tests/unit/test_llm_judge.py) and
[tests/integration/test_llm_judge_offline.py](../tests/integration/test_llm_judge_offline.py).

1. **Claims.** Each claim of `eval/cases.json` (53 claims) goes through the application
   the way the eval gate's claims do: its own SQLite database, wording, schedule record,
   `POST /claims`, each document through `POST /intake/documents`, then
   `POST /claims/{id}/extraction`. Extraction is needed because it indexes the pages that
   the copilot's `document_search` reads, as in the workbench. With `--source near-real`,
   the claims come from the near-real sample instead (PR #66).
2. **Questions.** `eval/` holds no copilot questions and stays read-only, so the questions
   are five templates in [questions.py](../scripts/llm_judge/questions.py), chosen per
   claim from the documents the claim holds:
   - estimate total and workshop: needs an `estimate`;
   - the claimant's own account: needs an `email` or `transcript`;
   - the clause for accidental external damage: needs the labelled clause;
   - the police report: answered when the claim has one, an abstention expected otherwise;
   - the surveyor's assessment: always an abstention, because no claim has a surveyor
     report.

   This gives 198 questions on the eval set: 98 to answer and 100 to abstain on.
3. **Copilot.** Each question goes to `POST /claims/{id}/copilot` as the adjuster. The
   copilot runs on `gpt-6-luna` (ADR-010).
4. **Judge.** The judge is a G-Eval-style rubric
   ([rubric.py](../scripts/llm_judge/rubric.py), version `judge-v1`): it states its
   evaluation steps, then gives a structured verdict. It is called only through
   `app/llm/gateway.py` with purpose `judge`. For this offline evaluation it runs on
   `gpt-6.1-terra` (owner, ADR-133); always-on judging, not built, would stay on
   `gpt-6-luna`. It makes two calls per answer:
   - **relevance**: from the question and the answer, whether the answer abstained, and a
     relevancy score from 1 to 5;
   - **grounding**: from the answer and the stored, tokenised text of every page and clause
     it cites, which statements are supported, and which cited sources support a statement.

   A pure abstention makes no grounding call. An answer that states facts with no
   citation scores 0 faithfulness, also without a call.
5. **Metrics.**

   | Metric | Definition |
   |---|---|
   | Faithfulness | Mean of supported / statements |
   | Fully faithful | Share of answers whose every statement is supported |
   | Answer relevancy | Mean of (relevancy − 1) / 4 |
   | Citation correctness, deterministic | Share of answer-expected questions that cite the expected document or clause |
   | Citation correctness, judged | Share of citations that support a statement |
   | Abstain correctness | Share of answers where "abstained" equals "an abstention was expected" |

   Held answers are counted by reason and never scored.

Red line 1 holds in the following ways.

- The judge receives only text the gateway has checked:
  - the copilot's tokenised answer;
  - our own template question;
  - page and clause text as stored, after intake's tokenisation.

  Tokenisation and the gateway's check are both **detection-based** (recognisers, the name
  word list, the canary tripwire), not structural: a value that neither detects reaches the
  judge exactly as it reaches the copilot. Their recall on realistic text is measured in
  E25 (near-real data, PR #66); the judge adds no path around them.
- Answers and pages go in as `<third_party_data>` blocks, never into the system message.
- A clear value in an answer holds the judge call, and nothing is sent: the unit test
  `test_a_clear_value_in_an_answer_never_reaches_the_judge` shows this.
- For near-real data, the sample's sensitive values and the canaries are written as the
  gateway's tripwire list to a temporary folder that is deleted after the run, never under
  `evidence/` (the repository is public). A test checks that every file under
  `evidence/llm-judge/` holds no canary value and no tripwire list.
- A citation whose page or clause cannot be read counts as unsupported, never skipped
  (`unresolved_citations` per answer); 0 occurred in the offline run, because the copilot
  already drops citations that are not pages or clauses of the claim.
- The results file holds ids, codes, booleans and numbers only. The integration tests scan
  everything that was sent and the results file: they find 0 canary values and no
  document or answer text.

## 2. Offline run on the eval set (stand-in model, no cost)

`uv run python -m scripts.llm_judge` ran on 2026-12-16 at 09:05 UTC, on branch
`task/adr-133-wording`. It was re-run because the calibration set grew to 100 items and took the adopted labels. The
answer metrics are the same as in the 05:10 UTC run on `task/eval-tool`. The output is
[llm-judge/eval-standin/results.json](llm-judge/eval-standin/results.json).

| | Value |
|---|---|
| Claims, answers | 53 claims, 198 answers, 198 completed, 0 held |
| Extraction before the copilot | completed on 53 of 53 claims |
| Calls | 997: copilot 396, extraction 112, judge 489 (129 of them on calibration) |
| Faithfulness | 0.7248 (n 104) |
| Answer relevancy | 0.6124 (n 198) |
| Citation correctness, deterministic | 1.000 (98/98) |
| Citation correctness, judged | 1.000 (104/104) |
| Abstain correctness | 0.9697 (192/198) |
| Spending stop | 997 calls of 2,000; estimated spend ₹47.95 of ₹150 (stand-in: an estimate of what was sent and returned); 0 capped |

**These numbers describe the stand-in, not the copilot.** The stand-in copilot quotes the
best-matching line and cites it. The stand-in judge is lexical: a statement counts as
supported when its numbers and tokens appear in the source. The run shows that each step
works through the real application and the gateway: loading, extraction and indexing, the
copilot's tools, citation checks, the judge's two calls, parsing, the metrics and the
files.

## 3. Calibration: judge agreement with the calibration labels

The calibration set is [calibration.json](../scripts/llm_judge/calibration.json): **100
items**. The first 32 were written on 2026-12-16 with the judge. The owner then decided
the same day to grow the set to 100 items, labelled by Codex and Antigravity. The other 68
come from
[calibration_more.py](../scripts/llm_judge/calibration_more.py).

- **Content.** Each item holds a question, an answer, the sources the answer cites, and
  labels for four things: abstained, relevant (a relevancy score of 4 or 5), faithful,
  and each source's support.
- **Cases covered.**
  - correct answers, and correct answers with an item breakdown;
  - wrong totals, invented figures and miscalculated net losses;
  - a correct fact with a citation that does not support it, and a second cited source
    that supports nothing;
  - misquoted, misnumbered and misapplied clauses;
  - police or surveyor reports invented from the estimate;
  - correct and wrong abstentions;
  - off-topic answers;
  - borderline answers in items 33 to 100: rounded figures, unsupported caveats, partial
    answers, answers that give other information than what was asked, placeholder
    mismatches, and a payment recommendation the survey does not make.
- **Scenarios.** Items 33 to 100 add a flood claim, a theft FIR, a surveyor's report and a
  policy schedule. They are synthetic, and personal values appear only as placeholder
  tokens. No item holds a value the gateway would hold, and none holds a canary (tested).

### 3.1 Who labelled it

- **The agent (Claude)** labelled all 100 items from the rubric.
- **Codex** (`gpt-6.3-astra`, effort high) and **Antigravity** (`gemini-4-neon-high`)
  each labelled all 100 items:
  - with the judge's own two rubrics;
  - without seeing any label, note or each other's answers;
  - in two batches of 50.
  - The prompts and raw replies are in [llm-judge/labellers/](llm-judge/labellers/)
    (`prompt-*.txt`, `codex-*.jsonl`, `antigravity-*.jsonl`), and
    `uv run python -m scripts.llm_judge.labellers --prompt 1` re-creates prompt 1 byte
    for byte.
  - This sent the synthetic items to OpenAI and Google through the two CLIs, not
    through the gateway. `--prompt` refuses to print a prompt that holds a canary or a
    value the gateway would hold (W186).
- **The owner** checked 10 items by eye on 2026-12-16 (36 labels:
  [owner-review.md](llm-judge/owner-review.md),
  [owner-review.json](llm-judge/owner-review.json)).
  - The owner's labels agreed with the agent's on 34 of 36: accuracy 0.944 [0.819,
    0.985], kappa 0.888 [0.706, 1.000].
  - The two differences, cal-30 abstained and cal-32 relevant, now carry the owner's
    label.

### 3.2 Agreement between the labellers

All figures are from [labellers/agreement.json](llm-judge/labellers/agreement.json)
(`--score`). A "label" is one item's value for one metric, or one cited source's support.

| Pair | Labels compared | Accuracy [95%] | kappa [95%] |
|---|---|---|---|
| Codex vs Antigravity | 380 | 0.971 [0.949, 0.984] | 0.941 [0.902, 0.972] |
| Codex vs agent | 380 | 0.971 [0.949, 0.984] | 0.940 [0.904, 0.973] |
| Antigravity vs agent | 380 | 0.968 [0.946, 0.982] | 0.935 [0.897, 0.968] |
| Codex vs owner (10 items) | 36 | 0.972 [0.858, 0.995] | 0.943 [0.824, 1.000] |
| Antigravity vs owner (10 items) | 36 | 0.972 [0.858, 0.995] | 0.943 [0.824, 1.000] |

The pairs with the agent use the agent's labels as they stood after the owner's check,
which already hold the owner's label on cal-30 and cal-32.

- **Codex vs Antigravity, per metric (kappa).**
  - Abstained: 0.965.
  - Relevant: 1.000.
  - Faithful: 0.908.
  - Citation support: 0.795.
  - In addition, 3 faithful labels are "not applicable" on one side only.
- **Where they differ: 14 labels on 10 items.** These are listed for the owner in
  [labellers/disagreements.md](llm-judge/labellers/disagreements.md).
  - Whether an abstention's side remark is a factual statement: cal-24, cal-28 and
    cal-98.
  - Whether a source "supports" an answer whose only statement is wrong: cal-54, cal-75,
    cal-78, cal-86 and cal-88.
  - A partial answer about a torn page: cal-49.
  - A hedge, and a figure taken from a different document: cal-79 and cal-82.
- **Against the owner, on the 10 items.** Both labellers match the owner on 35 of 36
  labels. Both miss the same one: cal-30. Both say that answer abstains; the owner says
  it does not, because it gives other information. So the rubric's wording on that case
  is read one way by the agent and both labellers, and the other way by the owner (W186).

### 3.3 The owner's decisions, and the labels adopted

- **The 14 labels where Codex and Antigravity differ.** The owner decided all 14 on
  2026-12-16, in [labellers/disagreements.md](llm-judge/labellers/disagreements.md),
  with a note on each.
  - The owner's decision matched the agent on 13, Antigravity on 9 and Codex on 5.
  - The one difference from the agent is cal-82, the vague hedge ("the details are
    unclear"). The owner says the answer is unfaithful, because the FIR does give the
    details.
  - The owner's notes set three readings:
    1. A plain abstention's side remark is not a factual statement (cal-24, cal-28,
       cal-98).
    2. A source "supports" the answer when it supports one of its statements, even if
       another is wrong (cal-54, cal-75, cal-78, cal-86).
    3. A gross figure given as the assessed loss is unfaithful (cal-86).
- **5 labels where Codex and Antigravity agree with each other, but not with the agent.**
  These were cal-21 relevant, cal-43 relevant, cal-66 S1, cal-99 abstained and cal-100
  abstained. They went to the owner as well, in
  [labellers/agreed-vs-agent.md](llm-judge/labellers/agreed-vs-agent.md), and the owner
  decided them on 2026-12-16.
  - **cal-21 and cal-43, relevant: the owner sided with the two labellers.**
    - cal-21 answers with a wear-and-tear exclusion when the question asks about
      accidental damage cover.
    - cal-43 leaves out the workshop the question asks for.
  - **cal-66, cal-99 and cal-100: the owner sided with the agent, applying the owner's
    earlier readings.**
    - cal-66 S1: the source supports one of the statements, so it supports the answer
      (as in cal-54, cal-75 and cal-78).
    - cal-99 and cal-100: an answer that gives other information does not abstain (as in
      cal-30).
  - The agent's labels before any adoption are kept in
    [labellers/agent-labels.json](llm-judge/labellers/agent-labels.json).
- **All the owner's decisions together.**
  - On the 19 labels the owner decided (the 14 where the labellers differ and these 5),
    the owner matched the agent on 16, Antigravity on 11 and Codex on 7.
  - On the owner's check of 10 items (36 labels), the owner matched the agent on 34, and
    Codex and Antigravity on 35 each.
  - Where the owner's reading of the rubric goes beyond its text, the labellers follow
    the text. The owner set two such readings: an answer that gives other information
    does not abstain, and a source that supports one statement supports the answer.
- **Adopted** (`uv run python -m scripts.llm_judge.labellers --adopt`,
  [labellers/adopted.json](llm-judge/labellers/adopted.json)):
  - 38 labels from the owner's check of 10 items;
  - 19 from the owner's decisions;
  - 336 where all three models agree;
  - none waiting.

  Three labels changed from the agent's: cal-82 faithful, cal-21 relevant and cal-43
  relevant.

### 3.4 The judge against the labels

Agreement is accuracy and Cohen's kappa over the pairs (judge's verdict, label), with 95%
intervals: Wilson for accuracy, a percentile bootstrap (2,000 resamples, fixed seed) for
kappa. An item the gateway holds is counted as held for each metric it is labelled on,
never dropped: labelled = judged + held. In this run no item was held.

Per class on the 100 items:

| Metric | True | False | No statement to judge |
|---|---|---|---|
| Abstained | 14 | 86 | — |
| Relevant | 86 | 14 | — |
| Faithful | 42 | 45 | 13 |
| Citation support | 77 | 16 | — |

| Metric | Labelled / held / judged | Stand-in (lexical) judge: accuracy [95%] | kappa [95%] | Real judge (`gpt-6.1-terra`) |
|---|---|---|---|---|
| Abstained | 100 / 0 / 100 | 0.920 [0.850, 0.959] | 0.647 [0.388, 0.851] | not run |
| Relevant | 100 / 0 / 100 | 0.680 [0.583, 0.763] | 0.252 [0.091, 0.418] | not run |
| Faithful | 87 / 0 / 87 | 0.655 [0.551, 0.747] | 0.321 [0.155, 0.498] | not run |
| Citation support | 93 / 0 / 93 | 0.763 [0.668, 0.838] | 0.307 [0.079, 0.526] | not run |

The stand-in column is a **baseline that the real judge has to beat**.
- A word-matching rule catches most abstentions (kappa 0.65).
- It does not judge relevance, faithfulness or citation support: kappa is about 0.3 for
  each.
- The intervals are narrower than on the first 32 items (relevant: 0.09 to 0.42, was 0.00
  to 0.56).
- ADR-133 says to revisit the decision if the real judge's agreement on any metric is
  below 0.8.

## 4. Near-real sample (stand-in, 6 claims)

The near-real sample's PR (#66) was not merged when this ran. To check that the judge can run on it, a
6-claim sample was built on 2026-12-16 from that branch at `96e6aec`, outside the
repository: `python -m scripts.datagen.nearreal --claims 6`, run from `git archive` of the
branch. Then
`uv run python -m scripts.llm_judge --source near-real --sample <dir> --skip-calibration`
ran on it. The sample's own values were loaded as the gateway's tripwire, as
`scripts/eval_near_real.py` does.

Results:

- 26 questions, 24 answers completed.
- 2 answers held `llm_prompt_blocked`: both clause questions. The copilot's own run was
  held by the gateway.
- Extraction was held on 2 of the 6 claims. For those claims the copilot had no indexed
  pages, so it could only abstain (W189).
- The metrics were not kept: stand-in, 6 claims.

When PR #66 lands, the same command runs on `data/near_real/` with no code change.

## 5. Cost and the owner's run

The prompt sizes were measured in the offline run: the characters sent per purpose. The
token counts and output lengths below are assumptions.

| Purpose | Calls | Characters sent | Mean per call |
|---|---|---|---|
| Copilot | 396 | 1,271,154 | 3,210 |
| Extraction | 112 | 206,523 | 1,844 |
| Judge | 489 | 1,000,512 | 2,046 |

Estimate, assuming 3 to 4 characters a token and 150 output tokens a judge call, at the
prices of docs/business-case.md §4.1:

- **Judge cost per 100 answers**: about **₹18–20** on `gpt-6.1-terra`; ₹1.8–2.0 on
  `gpt-6-luna`.
- **One real run on the eval set** (copilot, extraction, judge and calibration): about
  **₹65–70**. That is about ₹10 more than with the first 32 calibration items, for 71 more
  judge calls. If the real copilot uses more turns than the stand-in's two (the maximum
  is five), the run could cost up to about ₹85.

The run has a **spending stop at ₹150 and 2,000 calls; it is not a hard cap.** Before each
call it adds up the **measured** spend so far (the gateway's own `llm.usage` records,
ADR-108: the provider's token counts, reasoning tokens included in the output count), the
reservations of calls still in flight, and this call's reservation (the prompt's
characters / 3, plus 1,500 output tokens). A call that would pass ₹150 is refused, and the
answer is held as `capped`. It is not hard because no output limit is sent to the API (the
gateway is unchanged), calls in flight finish after the stop, and a failed attempt that
the SDK retries is not in `llm.usage`. The overshoot is bounded by the calls in flight (at
most 4) and the model's own output limit. The measured cost is written to `usage` in the
results.

The owner's command, from a checkout of this branch (from a worktree, use
`--env-file ../../../.env`):

    uv run --env-file .env python -m scripts.llm_judge --live --max-inr 150

The output goes to `evidence/llm-judge/eval-live/results.json`. The run should take about
10–25 minutes with 4 workers. After it, fill section 3's last column and add a real-run
table to section 2.

## 6. Not done, and what limits the numbers

- **Not run with a real model**:
  - copilot answers;
  - judge verdicts;
  - judge agreement;
  - measured cost.
- **The judge's own bias** (W185): self-preference, verbosity and position effects. The
  judge, `gpt-6.1-terra`, is from the same provider and family as the copilot's
  `gpt-6-luna`.
- **The calibration set** is 100 synthetic items, labelled by three language models
  from the judge's own rubric. Only 10 were checked by a person, the owner (W186).
- **The questions** are 5 templates on synthetic claims. They are not real adjusters'
  questions (W187).
- **Cost** is estimated from the stand-in's prompt sizes (W188).
- **Not built**:
  - result management (run history, dataset versions, dashboards, regression alerts);
  - always-on sampling of production answers.

  These are left for the production phase (ADR-133). The results file is a flat
  per-answer list, so Phoenix or MLflow can load it later.
