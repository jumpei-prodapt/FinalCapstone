# AI monitoring: alert rules (ADR-127)

What each check of the AI monitoring view means, who should be told when it turns amber
or red, and what they do. The thresholds live in code (`app/monitoring/metrics.py`
`THRESHOLDS`, `LATENCY_P95_MS`; `app/monitoring/psi.py`).

## Built and designed

| Part | State |
|---|---|
| Metrics over a window: model calls, tokens, cost, latency P50/P95 per stage; holds by code; stage hold rates; abstentions; denials; PSI on six claim features | **Built**: `GET /monitoring/ai` (claims manager only, audited), computed from trace spans, audit rows, coverage results and claim codes |
| Each check against its amber and red threshold, with the threshold's source | **Built**: the `checks` list of the report and the "AI monitoring AI監視" screen |
| Telling someone when a check turns amber or red (e-mail, chat, pager) | **Designed only** (W169): nobody is told; someone has to open the screen |
| A scheduled evaluation of the checks (every 15 minutes over the last hour and day) | **Designed only** (W169, W170) |
| The actions below (pausing fast-track, switching a model, rotating a key) | **Designed only**: no switch exists in the app; each is a manual step today. Fast-track is only a recommendation (red line 2: nothing is decided automatically), so "pause" means adjusters treat `fast_track` as `standard_review` until the owner lifts it |

## Who

| Role | Who in the prototype | Gets |
|---|---|---|
| Operations lead | `claims_manager` (reads the view) | every amber and red |
| AI owner | `ai_ops`, read-only: the view and nothing else (ADR-152); in production the model owner on the platform team | model, cost, abstention and drift checks |
| Security | the owner (in production: the security operations centre) | `llm_response_blocked`, `llm_prompt_blocked`, `unknown_tool`, denials |
| Adjusters and seniors | through the operations lead | the operating instruction (for example "fast-track paused") |

## Rules

Amber: look within the working day. Red: act now.

| Check | Amber / red | Who is told | What they do |
|---|---|---|---|
| `model_hold_rate` (held / model calls) | 2% / 5% | Operations lead, AI owner | Read the code breakdown below; red: **pause fast-track** (held stages leave claims with no completed extraction or coverage, so the recommendation would rest on less) and run held stages again once the cause is fixed |
| `llm_unavailable_rate` | 2% / 5% | AI owner | Check the provider's status and our key's quota; red: pause fast-track, tell adjusters that model stages will be held and must be re-run (recovery is manual, E7a) |
| `llm_output_invalid_rate` | 2% / 5% | AI owner | A prompt or model change broke the reply format: compare with the last release (prompt version on the coverage run), roll back if it started with a release |
| `llm_prompt_blocked_rate` | 1% / 5% | Security, AI owner | The gateway found what looks like a clear value in a prompt: tokenisation upstream missed it, or the recogniser over-fires. Red: stop the stage for the affected data source and find which (W173 is this case) |
| `llm_response_blocked_rate` | any / 1% | Security | The model returned what looks like a clear value and the gateway stopped it: check whether the value was in the prompt (a red line 1 leak upstream) or invented; red: suspend the stage |
| `stage_hold_rate.<stage>` (audit) | 5% / 15% | Operations lead | Same as the model hold rate, by stage, including non-model holds (an unreadable photo, a recogniser failure) |
| `coverage_unclear_rate` (conditions) | 15% / 30% | AI owner, Operations lead | More conditions left undecided: missing documents or a changed wording; check the missing-document list and the wording version; adjusters decide those conditions by hand |
| `copilot_cannot_answer_rate` | 10% / 25% | AI owner | The copilot holds instead of answering: see the reason codes; tell adjusters to use the claim screens until fixed |
| `cost_per_claim_inr` | ₹0.25 / ₹0.40 | AI owner, Operations lead | Above the business case's ₹0.2130 a claim (section 4.2, 2026-12-16; ₹0.1978 before the damage-v3 tokens): which stage grew (tokens by stage)? Retries, longer documents, a model change? Red: cap copilot questions per claim |
| `latency_p95_ms.<stage>` | 30 s / 60 s (copilot 4 s / 8 s) | AI owner | Provider slow or our thread pool full (W139): check the load-test runbook; red on copilot: tell adjusters to expect delays |
| `denials` (all refused actions in the window) | 20 / 100 | Security | Look for one actor or one action dominating (a misconfigured role, someone probing) |
| `unknown_tool_denials` | any is red | Security, AI owner | A copilot run asked for a tool it does not have, usually because a document told it to (ADR-117): open the claim's audit trail, find the document, tell the investigator; nothing was approved or paid |
| `psi.<feature>` (needs 100 claims) | 0.10 / 0.25 | AI owner, Operations lead | The claims coming in differ from the reference. Amber: note it and watch. Red: **pause fast-track** for the affected segment (for example flood claims after a cyclone) until the AI owner has checked that extraction, coverage and the fraud rules still behave on that segment (spot-check a sample against adjuster decisions); then either accept the change (new reference window) or keep the pause |

## Caveats

- A rate below 20 in its denominator, and a PSI below 100 claims, is shown without a status
  (`too few`): at small counts sampling noise crosses the thresholds by itself.
- PSI says the inputs moved, not that the AI got worse. A red PSI starts a check; it is
  not proof of a problem, and a green PSI is not proof of quality.
- The reference is the synthetic v2 public-claim set (W171), so PSI on real traffic would
  be red from the first day until a real reference window is chosen.
