# Evidence pack index

State on 2026-12-14 (main at f8a98b3); AI numbers refreshed on 2026-12-15 (main at 1cbea7e); load-test figures from the real run of 2026-12-15 (main at 14357e9). Every evidence item, where it is, and which part of
the assignment it answers. Items marked **pending** do not exist yet; nothing is claimed
for them. Run links: `https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/<id>`.

## 1. Items

| # | Item | Where | What it shows | Status |
|---|---|---|---|---|
| E1 | Test reports of the CI pipeline on main | Run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213) (main at 1cbea7e, 2026-12-15; every job green). Earlier run [49280105814](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49280105814) (main at f8a98b3) | check (SQLite) 1,604 passed; functional (PostgreSQL) 1,604 passed; security: bandit, pip-audit "No known vulnerabilities found", leakage and negative tests 141 passed (gitleaks scans pull requests only, W17); ai-quality: 30 tests passed, eval gate passes; promote-staging ran | Done |
| E2 | Intentionally failed CI runs, one per gate, with the fix | [ci-failures.md](ci-failures.md) | Each gate's break fails that gate and `promote-staging` is skipped; after each revert the gate's tests pass; ai-quality stayed red until the coverage fix and the re-recording, so the fix runs were not promoted; main's run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213) then passed every gate and promoted; the evidence runs' logs were searched for canaries (none found) | Done. Promotion is a simulated step that uploads a release manifest, not a deployment; a red gate stops promotion, not a merge (W134) |
| E3 | AI quality: eval gate output | [metrics.md](metrics.md) §1 (replay on main at 1cbea7e) and the ai-quality job of CI run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213), which printed the same numbers; recorded replies [eval/recordings/replies.json](../eval/recordings/replies.json) (owner's recording of 2026-12-15 01:55Z); cases [eval/cases.json](../eval/cases.json), [eval/hand_checked.json](../eval/hand_checked.json); thresholds [eval/thresholds.yaml](../eval/thresholds.yaml) | Extraction 0.971 (238/245), coverage 0.887 (47/53), citation 1.000 (75/75, 17 abstained), rejections 0 of 197, leaks 0 of 2,299; the eval gate passes. The first recording (coverage 0.774) is in metrics.md §5 | Done (W108, W130) |
| E4 | AI quality after the coverage fix | Merged into E3: the coverage fix (#36) and the re-recording (#42) are on main at 1cbea7e | See E3 | Done |
| E5 | Leakage tests (prompts and replies, embeddings and vectors, logs, traces, errors, images) | [tests/leakage/](../tests/leakage/), run in the security job of E1 | 0 canary hits at every sink | Done (canary-based, W21) |
| E6 | Access-control negative tests | [tests/access_negative/](../tests/access_negative/), run in the security job of E1 | The six PDF families plus recommendation roles refused, audited, nothing exposed; for prompt injection, the copilot's request for a tool it does not have is a refused `copilot.tool` audit row in the claim's trail and the security events ([tests/integration/test_copilot_injection_audit.py](../tests/integration/test_copilot_injection_audit.py), W143) | Done |
| E7a | Failure simulation: LLM outage | [failure-sims.md](failure-sims.md) §1, [failure-sims/llm.json](failure-sims/llm.json); `tests/integration/test_llm_outage_sim.py` | Model stages held, no payment, no rejection, no canary; a hang stopped the API for about 3 minutes (W113); recovery is manual | Done (merged in PR #34) |
| E7b | Failure simulation: OCR outage | [failure-sims.md](failure-sims.md) §2, [failure-sims/ocr.json](failure-sims/ocr.json); `tests/integration/test_ocr_outage_sim.py` | Nothing lost; recovery by resending the file; an unread scan does not stop a fast track (W112) | Done (merged in PR #34) |
| E7c | Intake burst on the synchronous design | [failure-sims.md](failure-sims.md) §3, [failure-sims/surge.json](failure-sims/surge.json); `tests/integration/test_surge_sim.py` | 200 claims, 0 lost, 0 duplicated; leak scan over 622 log records | Done (merged in PR #34) |
| E7d | Intake queue backlog and catch-up time | [load-test.md](load-test.md) (the real run of E8) | With the load driver standing in for the missing job queue: 1,000 of 1,000 claims accepted, a backlog of 199 claims at the end of the window drained in 119.8 s; duplicates were not counted in this run (E7c: 0 of 200). The backlog sits in the driver's memory, not a durable queue, so a crash would leave stored claims unprocessed until driven again (W115) | **Partial** (no durable queue, W33, W42) |
| E8 | Load test: 1,000 claims in 10 minutes with documents, 50 concurrent copilot users | [load-test.md](load-test.md), [load-test/real/](load-test/real/) (raw CSV and JSON), [load-test-provider.md](load-test-provider.md) (provider cross-check and rate limits); `uv run python -m loadtest.run --real`, ADR-108, ADR-109 | Real run 2026-12-15 05:11 UTC on main 14357e9: 1,000 accepted, 998 with every stage done (the extraction of 2 held for a person), 83.4 claims a minute, errors 0.02%, copilot P95 17.43 s (**fail**), first bottleneck request threads | **Done** (one run; copilot target failed). E7c is a partial burst |
| E9 | Bad-release incident and recovery drill, with postmortem | [drill.md](drill.md), [drill/drill-run.json](drill/drill-run.json); `scripts/drill`, ADR-116 | A catalogue release that wrongly excluded flood engine and battery damage under EP-1/EVB-1: detected by a consistency monitor 6 s after release, rolled back in 10 s (target 15 min), 7 affected claims identified from stored rows, reprocessed and verified (3 results corrected); no rejection, no payout moved, 0 canary hits. One operator, local database, stand-in model (W137) | Done (2026-12-15) |
| E9a | Damage stage measured on public labelled photos | [damage-public.md](damage-public.md), [damage-public/](damage-public/) (per-photo results and summary); `scripts/eval_damage_public.py`, ADR-118 | On 152 Roboflow photos (gpt-6-luna, real run): damage-type micro precision 0.8065, recall 0.2990, F1 0.4363 (below a naive dent-and-scratch answer at 0.5734). Any damage found on 149 of 152. Part and severity are not scored (no labels). The app as it is holds 155 of 157 of these photos for lack of a plate (W150). Rs 5.51 for 152 calls. 0 canary hits in the outputs | Done (2026-12-15); superseded by damage-v3 in E23 (2026-12-16) |
| E10 | Seeded vulnerability: finding, severity, root cause, fix, regression test, independent verification | Runbook [docs/seeded-vulnerability-runbook.md](../docs/seeded-vulnerability-runbook.md), record template [docs/seeded-vulnerability-record.md](../docs/seeded-vulnerability-record.md), scanner `scripts/scan_seed_pack.py` (tests: [tests/integration/test_scan_seed_pack.py](../tests/integration/test_scan_seed_pack.py)), baseline scan of this repository [seeded-vulnerability/](seeded-vulnerability/); the finding will go in `evidence/seeded-vulnerability.md` | Baseline 2026-12-15: bandit and pip-audit no findings, gitleaks not run locally (not installed, W152); no finding yet | **Ready (runbook and scanner); pack not received** |
| E11 | Our own vulnerability and review remediation | Independent reviews' findings fixed with regression tests: [tests/integration/test_review_findings.py](../tests/integration/test_review_findings.py), [test_review2_findings.py](../tests/integration/test_review2_findings.py), [test_intake_review_fixes.py](../tests/integration/test_intake_review_fixes.py), [test_intake_second_review.py](../tests/integration/test_intake_second_review.py), [test_fraud_review_fixes.py](../tests/integration/test_fraud_review_fixes.py); W8, W13 | Defects found by independent reviews, each fixed with a regression test | Done (not the seeded vulnerability) |
| E12 | Workbench walk of Q1–Q6 | [ui/README.md](ui/README.md) (masked screenshots), [docs/demo-script.md](../docs/demo-script.md) | Q3, Q5, Q6 passed; Q2 passed at reduced scale; Q1 and Q4 partial without the model key (W102) | Done |
| E13 | Security audit events visible | [ui/q5-audit-trail.jpg](ui/q5-audit-trail.jpg), [ui/trace-security-events.jpg](ui/trace-security-events.jpg); `GET /claims/{id}/audit` (ADR-098), `GET /audit/security-events` (ADR-115) | Refusals, routing, execution refusal per claim; refusals and payout decisions across claims | Done |
| E14 | Trace view | [ui/trace-claim-timeline.jpg](ui/trace-claim-timeline.jpg); `GET /claims/{id}/trace` (ADR-115) | CL-30418 from intake to an executed payout; model stages held, as no key was set | Done (W91) |
| E15 | Recogniser and gateway measurements | `uv run python -m tests.integration.recogniser_measure`; `uv run python -m tests.integration.gateway_measure` (add `--name-check` for the name word list); results as recorded on their dates in W21, W37, W39, W96 | Leak and hold rates on our own templates (upper bound). Re-running on today's code gives different over-masking and hold counts (the W96 fix changed the recognisers); the W rows state the run each number came from | Done |
| E16 | Plate redaction under lighting and transforms | `uv run python -m scripts.eval_plate_lighting`; W55, W62 | 0 sharp plates in 348 synthetic variants | Done |
| E17 | Business case (cost, capacity, ROI) and measured metrics | [docs/business-case.md](../docs/business-case.md), [metrics.md](metrics.md) | AI and fraud metrics as measured | Done |
| E18 | Fraud measure | `tests/integration/test_fraud_measure.py`; results in [metrics.md](metrics.md) | Precision and recall 1.000 per scenario on 9 synthetic claims: an upper bound (W118) | Done |
| E19 | Threat model | [docs/threat-model.md](../docs/threat-model.md); its references are checked by `tests/unit/test_threat_model_links.py` | STRIDE per component, OWASP Top 10 for LLM Applications 2025, red-line attack paths: per threat the control, the test, the evidence item, the weakness and the residual risk; threats with no test listed in its section 8; cases for the live-model red-team run | Done (desk review by an AI agent, W156; red-team run pending) |
| E20 | Dataset at the assignment's volume, run through the app offline; fraud and fairness against the public labels | [datagen-v2/](datagen-v2/README.md) (manifest, load results, metrics, 12-claim canary sample); `uv run python -m scripts.datagen.v2`, `.load`, `.measure`; ADR-123, ADR-124 | 19,020 claims (15,420 Kaggle, 1,000 Mendeley, 2,600 flood), 1,500 photos, 1,000 documents, 2,000 emails stored with 0 errors; leak scan of log and database 0 of 211,245 generated values; four scenarios 100% of expected alerts, staged accident 0 of 120; rules below the base rate on the Kaggle labels (W161) | Done (fake model; model stages not run, W162) |
| E23 | Real photos: damage recall diagnosis and plate redaction on real plates | [damage-public.md](damage-public.md) (section "Recall diagnosis and damage-v3", [rescored.json](damage-public/rescored.json), [damage-v3/](damage-public/damage-v3/summary.json)); [plates-real.md](plates-real.md) ([summary.json](plates-real/summary.json)); `uv run python -m scripts.eval_damage_public --rescore evidence/damage-public/results.json`, `uv run python -m scripts.eval_plate_real`; ADR-128, ADR-129 | Damage: recall 0.30 explained (deformation unscored, one entry per part); the damage-v2 run re-scored with deformation as Dent: P 0.7948, R 0.4354, F1 0.5626 (evaluation change only); prompt damage-v3 (owner's run): P 0.7887, R 0.5359, F1 0.6382 against the baseline's 0.5734, holds unchanged, Rs 0.0514 a photo. Plates (882 real photos, 902 plates, not Indian, no model call): 186 found, miss rate 0.7938; 702 photos held (79.6%); 18 of 180 sent photos carry a sharp plate (21 plates, W174) | Done (damage-v3 run by the owner, 2026-12-16) |

Key decisions to read first (context, options, decision and trade-offs in each):
[ADR-002](../docs/adr/ADR-002-deterministic-tokens.md) tokens and vault,
[ADR-003](../docs/adr/ADR-003-llm-gateway-boundary.md) LLM gateway,
[ADR-008](../docs/adr/ADR-008-no-claim-rejection.md) no claim rejection,
[ADR-009](../docs/adr/ADR-009-approval-binding.md) approval binding,
[ADR-010](../docs/adr/ADR-010-llm-gpt-6-luna.md) model choice,
[ADR-015](../docs/adr/ADR-015-audit-hash-chain.md) audit hash chain,
[ADR-019](../docs/adr/ADR-019-production-platform-azure.md) hosting,
[ADR-047](../docs/adr/ADR-047-image-redaction.md) image redaction,
[ADR-060](../docs/adr/ADR-060-recommendation-rules.md) recommendation rules,
[ADR-090](../docs/adr/ADR-090-eval-gate-model-outputs.md) evaluation by recorded replies.

## 2. Map to the assignment's evidence-pack list

| PDF item | Evidence |
|---|---|
| Test reports | E1, E3, E5, E6, E18 |
| CI/CD pipeline runs, including the blocked runs | E1, E2 |
| Vulnerability remediation write-up | E10 (**pending**), E11 |
| Negative test results | E6 |
| Load test results | E8 (measured; copilot P95 target failed) |
| Failure test results | E7a, E7b, E7c; E7d not possible without a queue |
| Recovery drill record | E9 |

The other documents the assignment asks for: [architecture](../docs/architecture.md),
[ADRs](../docs/adr/README.md), [scope matrix](../docs/scope-matrix.md),
[release notes](../docs/release-notes.md), [risk register](../docs/risk-register.md),
[exceptions and limitations](../docs/exceptions-and-limitations.md), [README](../README.md).

## 3. Map to the rubric

| Criterion | Evidence |
|---|---|
| 1. Architecture and design | [architecture.md](../docs/architecture.md), [ADRs](../docs/adr/README.md), capacity arithmetic and NFR design (architecture §4.1 and §4.2, inputs marked as assumed or measured) |
| 2. Working implementation | E1, E12, [README](../README.md), [demo-script.md](../docs/demo-script.md) |
| 3. Security, privacy and access control | E5, E6, E11, E13, E23 (plates); E10 **pending**; approval and audit tests in E1 |
| 4. AI quality and evaluation | E3, E4, E23; [scope-matrix.md](../docs/scope-matrix.md) §5 for what the evaluation does not cover |
| 5. Production readiness | E2, E7a–E7d, E8, E9, E14; [release-notes.md](../docs/release-notes.md), [risk-register.md](../docs/risk-register.md), [exceptions-and-limitations.md](../docs/exceptions-and-limitations.md) |
| 6. Presentation and communication | Slides are submitted separately; [demo-script.md](../docs/demo-script.md) |
