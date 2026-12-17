---
id: ADR-171
title: "The scheduled evaluation is designed, not built: no scheduled or dispatch workflow is added, no model key goes into CI, and live runs stay manual in the sandbox under a cap the owner agrees per task"
importance: high
criteria: [external_commitment, spec_change]
decided_by: human
status: accepted
date: 2026-12-17
sources:
  - "command: python3 -c \"import json; d=json.load(open('evidence/llm-judge/eval-live/results.json')); print(d['usage']['cost_inr'], d['usage']['by_stage_model'], d['run'])\" (the real judge run of 2026-12-17: ₹61.18 measured, judge on gpt-6.1-terra ₹52.87, copilot ₹6.83, extraction ₹1.47; 08:13:59-08:41:39 UTC, 28 minutes)"
  - "scripts/llm_judge/budget.py PRICES (₹ per 1M tokens: gpt-6-luna 9.27 in / 46.35 out, gpt-6.1-terra 92.70 / 463.51; a tenth on luna)"
  - "evidence/copilot-demo-questions.md (33 of 35 questions answered with the real model; median 5.7 s, longest 20.1 s)"
  - ".github/workflows/ci.yml (GitHub-hosted ubuntu-latest, ADR-125; no job gets a model key; nothing runs on a schedule)"
  - https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions (secrets are not passed to workflows triggered by a pull request from a fork, except a read-only GITHUB_TOKEN; checked 2026-12-17)
  - https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows (schedule runs on the latest commit of the default branch; scheduled workflows are disabled after 60 days without repository activity; checked 2026-12-17)
  - https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-deployments/managing-environments-for-deployment (environment secrets reach only jobs that use the environment, after its protection rules; deployment branch rules limit which branches may use it; checked 2026-12-17)
  - https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/downloading-workflow-artifacts (read access to the repository is needed to download artefacts; in a public repository everyone has read access; checked 2026-12-17)
revisit_when: The owner decides; a run hits its rupee stop or the monthly ceiling; the provider changes prices; the key stops being shared (W141); the evaluation is over
approved_in: "Owner in chat in the nightly-eval session on 2026-12-17 (afternoon IST). To the question which option to take, the owner answered 「毎晩の評価は設計のみ」 and, on a live proof run today, 「今回は手動で」; asked how to read that, the owner chose 「ADR と文書だけ」 (no code: record the design in this ADR, update roadmap and weaknesses)"
---

## Context

A senior engineer's review (2026-12-17) found no nightly live evaluation. Today:

- CI (`.github/workflows/ci.yml`, GitHub-hosted runners since ADR-125) runs on pull
  requests and pushes only. `ai-quality` replays the model replies recorded on 2026-12-15
  (ADR-090). Nothing runs on a schedule, and no job holds a model key.
- The live paths run only by hand, in the sandbox, under a cap the owner agreed per task:
  the eval set (`python -m harness.eval_gate --record`), the copilot judge
  (`python -m scripts.llm_judge --live`, ADR-133, ADR-168) and nothing for monitoring
  (ADR-127 is filled by a stand-in run; W169: no alert reaches anyone).
- A replay cannot see what changes on the provider's side: a silent model update, slower
  replies and more holds (the copilot-real-run session reported provider latency holding
  many questions in one afternoon hour, W334; not re-checked here), or a price change. Only
  a live call sees those.

Putting the key in CI is new: so far the owner allows real-model runs only in the sandbox
under an agreed cap. That makes this a high decision (a recurring cost on the owner's
money, and a change to protected paths).

## Measured costs used below

| Run | ₹ per run | Basis |
|---|---|---|
| Judge on the eval set, judge `gpt-6.1-terra` (copilot, extraction, 100 calibration items, 196 answers judged) | **61.18** | measured, `llm.usage`, 2026-12-17; 28 min |
| The same with the judge on `gpt-6-luna` | about 13.6 | estimate: the terra judge's ₹52.87 at a tenth of the price; luna's agreement with the labels is **not measured** (ADR-133 names luna for always-on judging) |
| Eval set live (`eval_gate` cases on luna: 142 replies of extraction and coverage) | about 2–5 | estimate from the judge run's extraction calls (₹1.47 for 112); **not measured** |
| Keyless: replay gate, stand-in judge, monitoring stand-in | 0 | no model call leaves the runner |

GitHub-hosted runners cost nothing in a public repository (ADR-125).

## Options

**(a) Nightly, no key.** Replay gate, stand-in judge, monitoring stand-in run; the results
are compared with the previous night and fixed thresholds; a breach fails the job.
- ₹0 a run, ₹0 a month. No secret exists, so nothing can leak it.
- Catches: a change on `main` that breaks the pipeline, the scoring or the monitoring checks;
  a runner image or dependency change; trends in the record. Most of this the pull request
  CI already catches. **Does not catch** anything on the provider's side: model drift,
  latency, holds, cost.

**(b) Nightly live**, with the key from a GitHub Actions secret, a rupee stop per run and a
monthly ceiling.
- Per run: ₹61–66 with the terra judge (as measured), or about ₹16–19 with a luna judge.
  Per month (30 runs): about **₹1,850–2,000** (terra) or **₹480–570** (luna).
- Catches everything (a) does, plus provider drift, latency, hold rate and cost, within a day.
- With a luna judge the scores are not comparable to today's calibrated terra numbers
  (ADR-168) until luna is calibrated (about ₹2 for the 100 items).

**(c) Live weekly, keyless nightly.** (a) every night; once a week (and on demand), the
live eval set and the live judge on terra.
- Per live run ₹61–66; per month (4–5 runs) about **₹250–330**. Keyless nights ₹0.
- Catches provider-side changes within a week; the same judge as the calibrated numbers.

**(d) Live only on demand** (`workflow_dispatch`), keyless nightly.
- ₹61–66 a run with the judge, only when someone starts it; ₹0 otherwise.
- Catches provider-side changes only when someone remembers to look; no schedule.

**(e) Live eval set only, no judge** (as a scope for b, c or d): extraction and coverage on
luna against the labelled answers, plus hold rate, latency and cost.
- About ₹2–5 a run (estimate). Scored against labels, so no judge noise (kappa 0.77 and
  0.60, ADR-168; run-to-run spread not measured, W188).
- Does not see the copilot's answer quality.

**(f) The owner approves each live run** (as a gate for b, c or d): the `nightly-live`
environment has the owner as required reviewer, so a live job waits for a click.
- Matches today's rule (a cap agreed with the owner per task); no unattended spending.
- A scheduled live run waits, then expires, if nobody approves it.

### Security of the key in CI (b, c, d)

The repository is public. Since ADR-125 the jobs run on GitHub-hosted runners, so there is
no self-hosted runner to reach; a fresh VM per job.

- **Fork pull requests never get the secret**: GitHub passes no secret to a `pull_request`
  run from a fork. The new workflow has no `pull_request` or `pull_request_target`
  trigger at all.
- **Only `main`**: `schedule` runs on the default branch only. `workflow_dispatch` can be
  started on any branch by someone with write access, using that branch's copy of the
  workflow; so the key lives in a GitHub **Environment** (`nightly-live`) whose deployment
  branch rule allows only `main`, and the live job also checks `github.ref ==
  'refs/heads/main'`. A branch's copy of the workflow then cannot read the secret.
- **What runs with the key is what the owner merged** into `main`. A merged change could
  still exfiltrate it; that is the same trust as merging any code.
- **Artefacts are public**: anyone with read access can download them, and in a public
  repository that is everyone. The runner writes ids, numbers, codes and booleans only,
  and scans every artefact for the values of `eval/canaries.json` before upload (a hit
  fails the job and uploads nothing). Values are never printed.
- **The key is shared with other users (W141).** A leak would hurt them too. Safer: a
  separate project key for CI with a provider-side monthly limit, which is the only hard
  cap; the run's own stop is a stop rule (`budget.py`: calls in flight finish).
- The key is read from the environment only, never written to a file or echoed;
  GitHub masks it in logs. It is passed only to the evaluation step, not to the checkout,
  `uv sync` or upload steps, and the new workflow pins its actions to commit SHAs.
- **Logs are public too.** The runner prints ids, counts and verdicts only; it never prints
  a model reply, an exception text or a traceback (AGENTS.md logging rule).
- **Live runs use the eval set only**, whose values are the canaries the scan knows. The
  near-real set (real-looking public data) is never sent from CI. Model replies recorded
  during a live run stay on the runner and are not uploaded.

### Spending stops (b, c, d)

- **Per run**: `budget.CappedTransport` refuses the next call once measured spend plus
  reservations would pass the run's cap (proposed **₹80**); refused calls are held and
  counted, and the job then fails.
- **Monthly ceiling** (proposed **₹400** for c): before a live run, the job downloads the
  previous run's spend ledger (an artefact of the last run on `main`) and refuses to start
  when month-to-date spend plus the per-run cap would pass the ceiling. A missing or
  unreadable ledger refuses (fail closed) unless no live run is listed for the month; the
  keyless part still runs. One live run at a time (a concurrency group). Spend on the same
  key from the sandbox is not in this ledger; the provider-side limit is.
- **Run-to-run noise**: a live judge score is compared with the previous live run only as a
  warning while its kappa is below 0.8 (ADR-168); the job fails on the gate's own thresholds,
  on holds above ADR-127's red line, on any capped call and on any canary hit.

## Recommendation (as put to the owner)

**(a) now, and live only on demand with the owner's approval each time: (d) with (e) as
the default scope and (f) as the gate.** The judge can be added to a live run with one
input (₹61–66).

- Keyless nightly from tonight: it proves the schedule and the comparison run and costs
  nothing.
- No unattended spending on a shared key (W141) in a public repository; each live run is a
  click by the owner in the `nightly-live` environment, like today's per-task cap.
- Before the key goes into CI: a CI-only key with a provider-side monthly limit (the only
  hard cap), if the owner can create one.
- A weekly schedule (c) is the next step once a few live runs have measured the
  run-to-run spread; until then a weekly alarm could not tell drift from noise.

A read-only advisor (Fable, 2026-12-17) reviewed the first draft, which recommended (c). It
recommended (a) now with live runs only on demand behind a required reviewer and a CI-only
key, pointed out the missing options (e) and (f), action pinning, public logs and the
first-run ledger; this draft takes those in.

## Decision

**Design only.** The owner chose to record the design and build nothing now (2026-12-17):

- No workflow with `schedule` or `workflow_dispatch` is added; no runner script is written.
- No model key goes into GitHub Actions. Real-model runs stay manual, in the sandbox, under
  a cap the owner agrees per task, as before.
- The design on record for when it is built is the recommendation above: a keyless nightly
  (a), and live runs on demand (d) with the eval set as the default scope (e) and the owner
  approving each run (f), ₹80 a run and ₹400 a month, a CI-only key with a provider-side
  limit, live on `main` only through the `nightly-live` environment. Options (b) and (c)
  stay open for that time.
- What the built version must do: write the night's results as JSON and a short markdown
  summary (extraction, coverage and citation numbers; judge scores beside their kappa;
  hold and abstain rates; cost and latency); compare them with the previous run of the
  same mode and with the gate's thresholds (`eval/thresholds.yaml`) and ADR-127's red
  lines; fail the job on a breach; scan every artefact for the values of
  `eval/canaries.json` before upload; print no values.

The one reason: the presentation is tomorrow and code freezes tonight, and a scheduled job
would have no run to show by then, while any key in CI is new spending on a shared key.

## Consequences

- Nothing watches the provider between manual runs: a silent model update, slower replies,
  more holds or a price change are seen only when someone runs the eval or the judge by
  hand (W360).
- W169 is unchanged: no check runs on a schedule and no alert reaches anyone.
- The panel question "what runs every night?" has the answer "nothing yet; this ADR is the
  design, with costs measured today".
