# AI monitoring: the view filled by an offline run (E22, ADR-127)

Run on 2026-12-16 on the owner's Mac, branch `task/ai-monitoring`. Re-runnable:

```bash
uv run python -m scripts.datagen.v2            # the v2 set, seed 20261215 (about 25 s)
uv run python -m scripts.monitoring.reference  # rebuilds app/monitoring/reference_v2.json
uv run python -m scripts.monitoring.simulate   # writes evidence/ai-monitoring/*.json
```

What ran: an app on a temporary SQLite file, the stand-in model behind the real LLM
gateway (no model call left the machine, no key was used), two windows one after the
other, then `GET /monitoring/ai` as the claims manager for each window.

| Window | What was sent |
|---|---|
| usual | 300 claims drawn (seed 7) from the v2 public-dataset claims, the same population as the reference, with their schedules; on the fixture claim CL-30418, 20 rounds of extraction and coverage (one invalid reply, one timeout, a quarter of the runs with an unclear condition); 30 copilot questions on the new claims, 10 on CL-30418; two role refusals |
| surge | 300 Chennai flood claims of the v2 set; the provider times out on one call in four; one coverage reply carries a clear value; 30 + 10 copilot questions, one obeying an injected instruction to call `approve_payment` |

**The token counts, cost and latencies are the stand-in model's** (rules of
`loadtest/fake.py`: characters / 4 in, a fixed output per stage, 1% of its assumed
latencies). They show the view working; they are not measurements. The measured cost is
the load test's ₹0.1846 a claim (E8) and the business case's ₹0.1978 (docs/business-case.md 4.2).

Full API output: [ai-monitoring/usual.json](ai-monitoring/usual.json),
[ai-monitoring/surge.json](ai-monitoring/surge.json), run summary
[ai-monitoring/run.json](ai-monitoring/run.json). Leak scan of every log record of the run
and both reports: 0 canary hits in 4,632 texts. The reports hold no claim id (`grep -c CL-`
gives 0 for each file) and no user name.

## 1. Drift (PSI against the v2 public-claim reference, 16,420 claims)

| Feature | usual (301 claims) | surge (300 flood claims) |
|---|---|---|
| estimate amount | 0.066 green | 0.188 **amber** |
| days to report | 0.016 green | 5.840 **red** |
| policy age | 0.033 green | 0.014 green |
| vehicle age | 0.059 green | 0.991 **red** |
| peril (incident type) | 0.023 green | 9.672 **red** |
| product code | 0.041 green | 2.700 **red** |

A sample of the reference population stays under 0.10 on every feature (the expected PSI
of 300 claims over ten bins from sampling alone is about 0.03); the flood surge is red on
peril (87% flood against 0% in the reference), reporting delay, vehicle age and product.
The usual window has 301 claims: the 300 plus CL-30418.

## 2. Model calls, holds and abstentions

| | usual | surge |
|---|---|---|
| Model calls (extraction / coverage / copilot) | 122 (21 / 21 / 80) | 121 (20 / 20 / 81) |
| Held | 32: `llm_prompt_blocked` 30, `llm_output_invalid` 1, `llm_unavailable` 1 | 41: `llm_prompt_blocked` 30, `llm_unavailable` 10, `llm_response_blocked` 1 |
| Model hold rate | 26.2% **red** | 33.9% **red** |
| `llm_unavailable` rate | 0.8% green | 8.3% **red** |
| `llm_response_blocked` rate | 0% green | 0.8% **amber** |
| Stage hold rate, extraction / coverage | 4.8% / 4.8% green | 25% / 30% **red** |
| Coverage conditions unclear | 5 of 60 (8.3%) green | 5 of 42 (11.9%) green |
| Copilot could not answer | 30 of 40 **red** (`llm_prompt_blocked`) | 30 of 40 **red** |
| Tokens in / out (stand-in) | 70,750 / 39,500 | 71,087 / 33,300 |
| Cost, ₹ a claim (stand-in tokens, 31 claims with calls) | 2.49 total, 0.080 a claim | 2.20 total, 0.071 a claim |
| P95 of one call, ms (stand-in, 1% of assumed latency) | extraction 39, coverage 75, copilot 41 | 36, 71, 47 |
| Denials | 2 (`audit.view:role`, `monitoring.view:role`) | 3, with `copilot.tool:unknown_tool` 1 **red** |

Exact values per window are in the JSON files; the numbers above are from the run of
2026-12-16 committed with this page (latencies change from run to run).

## 3. What the first run found (W173)

Every copilot question on a v2 claim was held `llm_prompt_blocked`: the gateway's check
finds a `personal.address` in the prompt (the recogniser's data class, counted without
the value in a diagnostic run), and coverage on v2 claims is held the same way. On the
fixture claim CL-30418 the copilot answers. So the model stages cannot run on the v2 set
as it stands: either intake leaves part of the generated location in clear and the
gateway catches it (red line 1 defence in depth working), or the recogniser over-fires on
the generated locality text. Not investigated further here: it is outside this task. The
monitoring view showed it on its first run as a red `llm_prompt_blocked_rate` and a red
copilot abstention rate.

## 4. The screen

Since ADR-169 (2026-12-17) the screen is the web UI's *Oversight → AI monitoring*
(`web/templates/monitoring.html`), tested in `tests/integration/test_web_replaces_workbench.py`
(the claims manager sees the checks with the `unknown_tool` denial red, the model calls and
the drift; `ai_ops` sees the report; an adjuster gets `role`). The Streamlit page and its
AppTest test below were removed with the workbench. The record as written:

`uv run streamlit run ui/app.py`, page "AI monitoring" (screen title "AI monitoring AI監視"), as `claims_manager`. It
shows the flagged checks first, then model calls by stage, stage runs and abstentions,
denials, and the PSI table with a reference-against-window bar chart per feature.
`tests/integration/test_ai_monitoring_ui.py` renders it with Streamlit's AppTest against
the API (the manager sees the checks and a red `unknown_tool` check, an adjuster sees the
`role` refusal, no canary on screen). No browser screenshot was taken in this task: the
run's database is temporary, and the demo database holds no model activity without the
key.
