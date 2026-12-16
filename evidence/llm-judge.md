# Copilot answer quality, judged by a model (E24, ADR-133)

The eval gate (E3, [metrics.md](metrics.md) §1) scores extraction, coverage and citations
with fixed rules. This page covers what the gate does not score: the copilot's free-text
answers. A second model, the **judge**, scores them against a written rubric.

**Judge scores are estimates, not ground truth.** Each score is reported with the judge's
agreement with hand labels (section 3), and no judge score is a gate threshold:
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
  - page and clause text as stored, which intake has already tokenised.
- Answers and pages go in as `<third_party_data>` blocks, never into the system message.
- A clear value in an answer holds the judge call, and nothing is sent: the unit test
  `test_a_clear_value_in_an_answer_never_reaches_the_judge` shows this.
- The results file holds ids, codes, booleans and numbers only. The integration tests scan
  everything that was sent and the results file: they find 0 canary values and no
  document or answer text.

## 2. Offline run on the eval set (stand-in model, no cost)

`uv run python -m scripts.llm_judge` ran on 2026-12-16 at 04:39 UTC, on branch
`task/eval-tool`. The output is
[llm-judge/eval-standin/results.json](llm-judge/eval-standin/results.json).

| | Value |
|---|---|
| Claims, answers | 53 claims, 198 answers, 198 completed, 0 held |
| Extraction before the copilot | completed on 53 of 53 claims |
| Calls | 868: copilot 396, extraction 112, judge 360 (58 of them on calibration) |
| Faithfulness | 0.7248 (n 104) |
| Answer relevancy | 0.6124 (n 198) |
| Citation correctness, deterministic | 1.000 (98/98) |
| Citation correctness, judged | 1.000 (104/104) |
| Abstain correctness | 0.9697 (192/198) |
| Hard cap | 868 calls of 2,000; worst-case estimate ₹37.37 of ₹150; 0 capped |

**These numbers describe the stand-in, not the copilot.** The stand-in copilot quotes the
best-matching line and cites it. The stand-in judge is lexical: a statement counts as
supported when its numbers and tokens appear in the source. The run shows that each step
works through the real application and the gateway: loading, extraction and indexing, the
copilot's tools, citation checks, the judge's two calls, parsing, the metrics and the
files.

## 3. Calibration: judge agreement with hand labels

The calibration set is [calibration.json](../scripts/llm_judge/calibration.json): 32 items.

- **Content.** Each item holds a question, an answer, the sources the answer cites, and
  labels for four things: abstained, relevant (a relevancy score of 4 or 5), faithful,
  and each source's support.
- **Cases covered:**
  - correct answers;
  - wrong totals and invented figures;
  - a correct fact with a citation that does not support it;
  - a misquoted clause;
  - a police or surveyor report invented from the estimate;
  - correct and wrong abstentions;
  - off-topic answers.
- **Who labelled it.** The agent labelled the items from the rubric. A person has not
  checked them yet (W186).

Agreement is accuracy and Cohen's kappa over the pairs (judge's verdict, label).

| Metric | Pairs | Stand-in (lexical) judge: accuracy | kappa | Real judge (`gpt-6.1-terra`) |
|---|---|---|---|---|
| Abstained | 32 | 0.9688 | 0.8904 | not run |
| Relevant | 32 | 0.6562 | 0.2000 | not run |
| Faithful | 27 | 0.6667 | 0.3415 | not run |
| Citation support | 27 | 0.7778 | 0.3622 | not run |

The stand-in column is a **baseline that the real judge has to beat**. A word-matching
rule already catches abstentions. It does not judge relevance or faithfulness: kappa is
0.20 and 0.34. ADR-133 says to revisit the decision if the real judge's agreement on any
metric is below 0.8.

## 4. Near-real sample (stand-in, 6 claims)

The near-real sample's PR (#66) is not merged. To check that the judge can run on it, a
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
| Judge | 360 | 743,333 | 2,065 |

Estimate, assuming 3 to 4 characters a token and 150 output tokens a judge call, at the
prices of docs/business-case.md §4.1:

- **Judge cost per 100 answers**: about **₹18–20** on `gpt-6.1-terra`; ₹1.8–2.0 on
  `gpt-6-luna`.
- **One real run on the eval set** (copilot, extraction, judge and calibration): about
  **₹55–60**. If the real copilot uses more turns than the stand-in's two (the maximum is
  five), the run could cost up to about ₹75.

The run has a **hard cap of ₹150 and 2,000 calls**. Before each call it reserves a
worst case: the prompt's characters / 3, plus 1,500 output tokens. A call that would pass
the cap is refused, and the answer is held as `capped`. The real cost is read from the
gateway's own `llm.usage` records (ADR-108) and written to `usage` in the results.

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
- **The calibration set** is small, and the agent labelled it from the same rubric (W186).
- **The questions** are 5 templates on synthetic claims. They are not real adjusters'
  questions (W187).
- **Cost** is estimated from the stand-in's prompt sizes (W188).
- **Not built**:
  - result management (run history, dataset versions, dashboards, regression alerts);
  - always-on sampling of production answers.

  These are left for the production phase (ADR-133). The results file is a flat
  per-answer list, so Phoenix or MLflow can load it later.
