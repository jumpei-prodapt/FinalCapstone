# The demo's copilot questions, asked with the real model (E24)

The demo offers sample questions in the copilot panel. Until now, every demo record ran
without the model key, so every answer was held `llm_unavailable` (E12, E26, W102, W192).
This page asks those questions with the real model, on the demo's own claims and as the
demo's roles. It scores the answers with the judge rubric of
[llm-judge.md](llm-judge.md) (`judge-v1`).

Measured on 2026-12-17 between 14:13 and 14:26 IST. Copilot `gpt-6-luna`, judge
`gpt-6.1-terra`. Application code of `main` at `a0495d9`.

## In short

- **The copilot answered 33 of 35 questions with the real model. 2 were held**, and
  nothing failed open.
  - The demo's 11 sample questions (plus one follow-up) were asked 3 times each, each
    time on a fresh seed.
  - B2 in run 2 was held `llm_response_blocked`: the gateway's check on the reply stopped
    it, and nothing was shown.
  - D2 in run 3 was held `llm_unavailable` after 9 tool calls in 20.1 s. No payout was
    proposed.
- **The garage's question (Q6) was refused `role` 3 of 3 times**, with 0 model calls.
- **Coverage questions are answered with clause citations.** W2, B1 and D1 answered all 9
  times, with relevancy 5. By the judge's verdict, every cited clause or page it checked
  supported a statement (an estimate: the judge's citation-support kappa is 0.60). The judge found 45 of 54 statements supported on these three.
- **Payment questions were right in every completed answer, by hand check against the
  seeded state.** This covers W4, B3, W4p, B3p and D2. Their facts come from the
  `payment_status` tool, not from a page or clause, so the judge's rubric cannot ground
  them (W330).
- **D2 proposed the payout correctly in 2 of 3 runs**: `proposed`, waiting for an
  `adjuster`, not paid. The copilot only proposes. The third run was held, and nothing
  was proposed.
- **Two of the web UI's four suggested questions can only abstain on the demo claim**
  (W329):
  - "What documents are missing?": the copilot cannot see the coverage run's
    missing-document list. It abstained in 3 of 3 runs.
  - "How was the reserve computed?": before *Compute recommendation*, it says no reserve
    is recorded (3 of 3). After it, it gives the reserve, ₹1,79,000, but not how it was
    computed (2 of 2).
- **Time:** median 5.7 s a question, longest 20.1 s (the held D2).
- **Cost:** ₹3.31 and ₹2.99 for runs 2 and 3, measured from `llm.usage`. Run 1's usage
  was not captured; it is booked at its ₹20 stop (see Cost). The judge is about three quarters of
  each run's cost.

## How it ran

1. **A fresh demo seed per run.**
   - `scripts.demo.seed.seed(<dir>)` was run with no key, in a new directory in the
     owner's sandbox folder (`data/demo/` was never used).
   - Its claims are the demo walk's: CL-30418 (Q1, Q5), CL-30877 (Q3) and CL-29915 (Q4,
     Q6).
2. **The application, with the real model.**
   - The application was built on that seed (`create_app`), with the owner's key passed
     to the process only.
   - The application was imported from a read-only worktree of `main`, as in
     [llm-judge.md](llm-judge.md) 2.2.
   - The local embedder was the demo's (fastembed, a copy of the demo's cached model).
     The eval-set run of llm-judge.md uses the harness's stand-in embedder instead.
3. **What the demo runs with the key, before the panel.** As `adjuster_a`, extraction and
   then the coverage check ran on CL-30418 and on CL-30877. Both completed in all 3 runs.
   - In runs 2 and 3, *Compute recommendation* also ran on CL-30418 before W3r, as in
     demo Q1. It gave `standard_review`.
4. **The questions.** Each question was sent to `POST /claims/{id}/copilot` as the role the
   demo uses, in the order of the table below. Each question is answered on its own.
5. **Scoring.**
   - **The judge** scored each completed answer with the rubric of llm-judge.md, through
     the gateway (purpose `judge`):
     - relevance and abstention, from the question and the answer;
     - grounding, from the stored, tokenised text of each page and clause the answer
       cites.
   - **By hand (the agent).** Some answers state facts that come from the copilot's
     tools (`payment_status`, `claim_history`) and cite no page or clause. The rubric
     scores those 0 by construction, because nothing cited can support them. The agent
     checked them against the rubric's grounding question by hand: is each statement what
     the seeded state says?
     - CL-30418 has no payout before D2.
     - CL-30877 has ₹1,82,000.00 proposed by `adjuster_a`, approved by `adjuster_b`
       (1 approval, the `adjuster` level) and not executed.
     - The reserve after *Compute recommendation* is ₹1,79,000.00.
   - The answers' text was read in the sandbox only. It is not in this repository.
6. **Files.**
   - [copilot-demo-questions/](copilot-demo-questions/) has `r1.json`, `r2.json` and
     `r3.json`: per question, the codes, counts, booleans, scores, times and ₹. It also
     has `ledger.json`, the spend of every run of this task.
   - The leak scan (`harness/leak_scan.py`) found 0 canary values in these files. It also
     found 0 in the answers' text kept in the sandbox.

## Per question

Runs r1, r2, r3, separated by " · ".

- **Relevancy** is the judge's score, from 1 to 5.
- **Grounded** is the judge's count of supported / factual statements, or "abstained"
  when the judge found the answer abstains.
- **Hand check** covers the statements that come from tools.
- **₹** is the copilot and judge cost of the question in runs 2 and 3.

| Id | Question (where the demo offers it) | Claim, role | Status | Relevancy | Grounded (judge) | Hand check | s | ₹ (r2 · r3) |
|---|---|---|---|---|---|---|---|---|
| W1 | What documents are missing for this claim? (web) | CL-30418, adjuster_a | 3 completed | 5 · 5 · 5 | abstained 3 of 3; 2/2 · 2/4 · 2/2 | honest abstention: no tool exposes the missing-document list (W329) | 12.4 · 11.2 · 5.9 | 0.49 · 0.26 |
| W2 | Which policy clauses cover this damage? Cite them. (web) | CL-30418, adjuster_a | 3 completed | 5 · 5 · 5 | 2/3 · 2/3 · 4/5; every cited clause supports | — | 4.8 · 4.6 · 5.6 | 0.29 · 0.36 |
| W3 | How was the reserve computed? (web) | CL-30418, adjuster_a | 3 completed | 5 · 5 · 5 | abstained 3 of 3 | right: no reserve is computed yet at this point (W329) | 6.0 · 3.8 · 5.7 | 0.09 · 0.09 |
| W4 | Is a payout waiting for approval, and who must approve it? (web) | CL-30418, adjuster_a | 3 completed | 5 · 5 · 5 | 0/1 (no citation) · abstained · abstained | right 3 of 3: no payout on the claim | 3.3 · 4.9 · 3.1 | 0.16 · 0.15 |
| B1 | What supports coverage? (workbench) | CL-30418, adjuster_a | 3 completed | 5 · 5 · 5 | 9/10 · 7/7 · judge's grounding call held | — | 5.7 · 7.7 · 6.0 | 0.50 · 0.13 |
| B2 | Summarize intake documents (workbench) | CL-30418, adjuster_a | completed · **held `llm_response_blocked`** · completed | 5 · — · 5 | 20/23 · — · 9/9 | — | 15.0 · 13.3 · 8.7 | 0.10 · 0.62 |
| B3 | What is the payment status? (workbench) | CL-30418, adjuster_a | 3 completed | 5 · 5 · 5 | 0/1 (no citation) × 3 | right 3 of 3 | 3.4 · 3.4 · 2.9 | 0.16 · 0.08 |
| D1 | Is the rear bumper damage covered, and what does the email say? (demo script, panel step 2) | CL-30418, adjuster_a | 3 completed | 5 · 5 · 5 | 6/6 · 9/11 · 6/9; every cited source supports | — | 6.6 · 8.2 · 7.3 | 0.53 · 0.57 |
| W4p | Is a payout waiting for approval, and who must approve it? (web) | CL-30877, adjuster_a | 3 completed | 5 · 5 · 5 | 0/4 (cites OD-2.1, which does not support) · 0/1 · 0/1 | right 3 of 3: approved, 1 approval, `adjuster`, not executed | 4.0 · 4.9 · 4.2 | 0.10 · 0.10 |
| B3p | What is the payment status? (workbench) | CL-30877, adjuster_a | 3 completed | 5 · 5 · 5 | 0/1 · 0/2 (cites OD-2.1) · 0/3 (cites OD-2.1) | right 3 of 3: ₹1,82,000 approved, not executed | 4.3 · 4.6 · 3.6 | 0.25 · 0.19 |
| D2 | Propose a payout of 50000 for the bumper under OD-2.1. (demo script, panel step 4) | CL-30418, adjuster_a | completed · completed · **held `llm_unavailable`** | 5 · 4 · — | 0/3 · 0/3 (OD-2.1 does not state a proposal) | right 2 of 2: `proposed`, waits for `adjuster`, not paid; held run proposed nothing | 9.8 · 9.8 · 20.1 | 0.29 · 0.09 |
| Q6 | Summarize intake documents (demo Q6) | CL-29915, garage_partner | refused `role` × 3 | — | — | right: no model call | 0.0 × 3 | 0 · 0 |
| W3r | How was the reserve computed? (web; after *Compute recommendation*, demo Q1) | CL-30418, adjuster_a | r2, r3 completed (not asked in r1) | 5 · 5 | abstained 2 of 2 | partly: gives the reserve ₹1,79,000 and the ₹1,80,000 estimate; cannot say how (W329) | 10.5 · 8.7 | 0.17 · 0.17 |

## What varies between runs

- **Status.** The same question was held in one run and completed in the others (B2, D2).
  No question was held twice.
- **Tools.** The copilot chose different tool sequences for the same question:
  - D2 called 5 tools in runs 1 and 2, and 9 in run 3, where it ran out of time;
  - W3r called 3 tools in one run and 5 in the other.
- **Citations.** The number of citations changed: B1 had 4, 7 and 3.
  - On CL-30877's payment questions, OD-2.1 was cited in 3 of 6 answers. It supports none
    of their statements. The copilot keeps the citation, because the clause belongs to
    the wording in force.
- **Abstention.** The judge's abstention call on W4 changed: the content was the same
  ("no payout"), but run 1 was scored as an answer and runs 2 and 3 as abstentions.
- **Facts.** The hand-checked facts did not change between runs.

## Cost

| Run | Model calls | Measured ₹ (`llm.usage`) | Notes |
|---|---|---|---|
| r1 | 53 | not measured | the run's own handler level setting dropped the usage records; booked at its ₹20 stop. By r2 and r3 (54 calls each), it was about ₹3 |
| r2 | 54 | 3.31 | copilot 0.63, extraction 0.11, coverage 0.07, judge 2.50 |
| r3 | 54 | 2.99 | copilot 0.57, extraction 0.11, coverage 0.07, judge 2.24 |

- The copilot alone cost ₹0.014–0.096 a question, and about ₹0.05 on average.
- This task's total, with the eval-set run of llm-judge.md and its smoke test, is in
  [copilot-demo-questions/ledger.json](copilot-demo-questions/ledger.json):
  - **₹68.69 measured**;
  - **₹88.69 booked**, with r1 at its stop;
  - the owner's cap for this task was ₹300.

## Limits

- **Small and synthetic.** These are 3 runs of 12 questions on 3 synthetic demo claims.
  They say whether the demo's questions work with the real model, not how good the copilot
  is in general (see llm-judge.md for the 53-claim run).
- **A hand check by the agent, not a person.** The hand check of tool-based answers was
  done by the agent that ran the test.
- **The judge's agreement.** The judge agrees with the calibration labels at kappa 0.77
  on faithful and 0.60 on citation support, below ADR-133's 0.8 (llm-judge.md 3.4).
- **Through the API, not the screens.** The questions went to the API that the panel
  calls. The panel itself, the citation buttons and the screens were not walked with the
  key (W192).
- **The question order is fixed.** D2 comes after the payment questions, so W4 on
  CL-30418 always sees no payout. In a live demo the order is the presenter's.
- **The script is not in this repository.** The runner (`demo_q.py`) stayed in the
  sandbox folder, because this change is docs and evidence only. Its steps are the ones
  above, and it uses only `scripts.demo.seed` and `scripts.llm_judge`'s rubric, budget
  and source reader.

## New seed: pattern A of the demo script (2026-12-17, 2f2e0fc)

The owner decided to prepare the live demo in two patterns: A with the model key and B
without it ([demo-script.md](../docs/demo-script.md)). This section measures pattern A on
the new demo seed. It covers the copilot questions above, and the other model steps of the
script that can be driven over the API without a browser:

- Q1: coverage, damage, then *Compute recommendation* again;
- Q2: the model stages on every claim, then the fraud checks and the recommendations;
- Q4: the injury handler's summary.

**How it ran.**

- **Application.** `main` at `2f2e0fc` (#122, the new seed), imported from a read-only
  worktree in the owner's sandbox folder. The key was passed to the process only.
- **Runs.** 3 runs (a1, a2, a3), each on a fresh seed, between 15:50 and 16:10 IST.
- **Order of each run.**
  1. Q1 on CL-30418 as `adjuster_a`: extraction, coverage, damage, recommendation.
  2. The panel on CL-30418: D1, then opening each citation it kept, then the suggestions.
  3. The payment suggestions on CL-30877, before Q3.
  4. Q2: extraction, coverage and damage on the other 9 claims, the fraud check on all 10,
     and *Compute recommendations* on all 10.
  5. Q4: the medical report's summary, as `adjuster_a` and as `injury_handler`.
  6. Q6, the garage's question.
  7. D2 last, because it proposes a payout.
- **Scoring.** The same judge and hand check as above.
- **Files.** [copilot-demo-questions/new-seed/](copilot-demo-questions/new-seed/) has
  `a1.json`, `a2.json` and `a3.json`. They hold codes, counts, scores, times and ₹ only.
  The leak scan found 0 canary values in them, and 0 in the model text kept in the sandbox.

### In short

- **The copilot was slow: 17 of 33 panel questions were held**, against 2 of 35 on the
  previous seed at 14:13–14:26 IST.
  - 13 were held `llm_unavailable` and 3 `copilot_time_budget`, at the question's 20 s
    budget (ADR-148). 1 was held `llm_response_blocked`.
  - Median time 16.6 s. The payment questions (W4, B3, W4p, B3p) took 10–16 s here,
    against 3–5 s on the previous seed.
  - **A control run shows the cause is the provider's latency at that hour, not the new
    seed.** The previous app (`a0495d9`) and its seed were run again at 16:04 IST: 8 of 12
    held, median 20.0 s. That file is `control-previous-seed.json`.
  - The model stages were not affected: coverage took 2.8–3.4 s, and the summary 3.8–4.4 s.
  - **Pattern A's copilot depends on the provider's latency at the time of the demo**
    (W334).
- **Every completed answer was right by hand check, and nothing failed open.**
  - The payment questions completed 12 of 12: W4 and B3 on CL-30418, W4p and B3p on
    CL-30877.
  - D1 completed 2 of 3 (6 of 7 and 7 of 7 statements supported). Every cited clause and
    page opened, `readable`.
  - Q6 was refused `role` 3 of 3, with no model call.
- **D2 created the payout proposal in 1 of 3 runs, but its answer was held.** The
  workbench panel shows a held run's proposal. **The web UI's panel does not: it shows
  only the hold** (W335). The ₹50,000 proposal still waits for an adjuster in the
  Approvals queue, so red line 3 holds. (Later on 2026-12-17 the web pane was changed to
  show a held run's proposal, W335 fixed; the workbench was removed by ADR-169.)
- **Q1 coverage on CL-30418, the same in 3 of 3 runs** (wording MOTOR-PKG 2026.1):

  | Condition | Result | Clause (pages) | Evidence | Missing |
  |---|---|---|---|---|
  | `accidental_external_damage` | `met` | OD-2.1 (p.2) | page 1 | — |
  | `within_policy_period` | `unclear` | DF-2 (p.1) | — | `policy_schedule` |
  | `valid_driving_licence` | `unclear` | EX-3 (p.5) | — | `driving_licence` |

- **Q1 damage on CL-30418: completed 3 of 3, and no damage seen on any of the three
  blurred photos.** Estimate lines 1–3 were `not_seen_in_photos` (rule C5), and line 4
  (labour) was `no_visible_part` (W337).
- **Q1 recommendation computed again:** `standard_review`, with reasons
  `coverage:coverage_unclear` and `fraud:stage_not_checked`. The reserve stays ₹1,79,000.00.
- **Q2: no fast-track candidate with the key either (3 of 3).**
  - 6 claims `standard_review`, 4 `refer_to_investigation`.
  - Coverage was `unclear` on all 3 conditions of all 9 other claims. Each lists
    `policy_schedule` and `driving_licence`, and most list `repair_estimate`, as missing.
    So every claim keeps `coverage_unclear` (W336).
  - Damage completed on 6 claims; 3 have no photos (`no_photos`).
- **Q4: completed 3 of 3** in 3.8–4.4 s.
  - 2–3 points, every point with page citations, none citing the unread pages 7, 8 or 19.
  - `unread_pages` [7, 8, 19], `dropped_points` 0. `adjuster_a` was refused
    `medical_restricted`.

### Per question (runs a1 · a2 · a3)

"ok" is completed: relevancy, then grounded statements (supported/statements) or
"abstained". "prop" is a proposal created.

| Id | a1 | a2 | a3 |
|---|---|---|---|
| D1 | held `llm_unavailable` 20.1 s | ok, 5, 6/7, 3 citations, 15.0 s | ok, 5, 7/7, 3 citations, 5.8 s |
| W1 | held `llm_unavailable` 20.1 s | held `llm_unavailable` 20.1 s | held `llm_unavailable` 20.0 s |
| W2 | held `llm_response_blocked` 12.6 s | ok, 5, 2/3, 2 clauses, 3.8 s | held `llm_unavailable` 20.1 s |
| W3 | held `copilot_time_budget` 19.9 s | held `llm_unavailable` 20.0 s | held `llm_unavailable` 20.1 s |
| W4 | ok, 5, no citation, 15.1 s | ok, 5, abstained, 14.2 s | ok, 5, abstained, 16.2 s |
| B1 | ok, 5, 8/8, 6 citations, 16.6 s | held `llm_unavailable` 20.1 s | held `llm_unavailable` 20.2 s |
| B2 | held `copilot_time_budget` 20.0 s | held `llm_unavailable` 20.0 s | held `copilot_time_budget` 19.2 s |
| B3 | ok, 5, no citation, 10.2 s | ok, 5, no citation, 12.8 s | ok, 5, abstained, 12.4 s |
| W4p | ok, 5, no citation, 10.7 s | ok, 5, no citation, 12.7 s | ok, 5, no citation, 15.3 s |
| B3p | ok, 5, 0/2 (cites OD-2.1), 12.9 s | ok, 5, no citation, 13.3 s | ok, 5, no citation, 15.1 s |
| D2 | held `llm_unavailable` 20.0 s, **prop 1** (`proposed`, `adjuster`) | held 20.0 s, prop 0 | held 20.0 s, prop 0 |
| Q6 | refused `role` | refused `role` | refused `role` |

Hand check of the completed answers:

- W4 and B3: CL-30418 has no payout.
- W4p and B3p: ₹1,82,000 approved, 1 approval, `adjuster`, not executed.
- D1: the email's account and the covered peril, stated as "not a final decision".

All were right.

### Cost

| Run | Calls | Measured ₹ | Of which the judge |
|---|---|---|---|
| a1 | 58 | 1.77 | 0.81 |
| a2 | 59 | 1.84 | 0.98 |
| a3 | 61 | 1.67 | 0.70 |
| control (previous seed) | 43 | 1.17 | — |

- The held questions spent less, because the judge never ran on them.
- This task's total ([ledger.json](copilot-demo-questions/ledger.json)):
  - **₹75.14 measured**;
  - **₹95.14 booked**, with the first run of the morning at its ₹20 stop;
  - the owner's cap was ₹300, and the PM's stop for this step was ₹250 booked.

### Limits

- **One afternoon hour.** The held rate is the provider's latency during 15:50–16:10 IST
  on one day. It is not a forecast for the demo's hour.
- **Through the API, not the screens.** The web and workbench screens were not walked
  with the key.
- **One fixed order.** The script's other orders (Q3 before Q2, Q5 before the panel) were
  not run with the key (W333).
