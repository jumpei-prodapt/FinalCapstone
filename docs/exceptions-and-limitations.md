# Exceptions and limitations

**Numbers as of 2026-12-16, main at `a841025` (after #82).** Every number comes from `evidence/` ([index](../evidence/README.md)); where this page and `evidence/` differ, `evidence/` is right.

State on 2026-12-14 (main at f8a98b3); AI numbers refreshed on 2026-12-15 (main at 1cbea7e); load-test figures from the real run of 2026-12-15 (main at 14357e9); rows on observability, name recall, OCR misreads and the copilot panel corrected on 2026-12-16 (main at 06a7d67). Every place where the prototype does not meet a
stated NFR or security requirement, with the reason and the plan. An NFR that was not
measured is written **untested**. A partial measurement is labelled **partial** and is not
a result for the target.

Sources of every number here: [evidence/failure-sims.md](../evidence/failure-sims.md)
(merged in PR #34), [evidence/ci-failures.md](../evidence/ci-failures.md), CI run
[49280105814](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49280105814)
(main at f8a98b3), CI run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213)
(main at 1cbea7e, every job green) and the eval gate replay on main at 1cbea7e for the AI
numbers ([evidence/metrics.md](../evidence/metrics.md)), [evidence/pii-recall.md](../evidence/pii-recall.md) and [evidence/ai-monitoring.md](../evidence/ai-monitoring.md) (2026-12-16, main at 06a7d67) and the W rows of [weaknesses.md](weaknesses.md). No other number is
claimed. Pending work (seeded vulnerability) is listed in §3 and never filled in here.

## 1. NFR results

| NFR | Target (assignment) | Measured result | Evidence | Status |
|---|---|---|---|---|
| Throughput | 4,000 claims a day | Not run as 4,000 a day. The 1,000-claim burst (10 minutes, 50 adjusters) ran at 83.4 claims a minute, about three times the 40,000-a-day average of 27.8 a minute [calculated] | [load-test.md](../evidence/load-test.md) | **Not directly tested**; the burst was processed (backlog cleared 120 s after the window) |
| Throughput | 40,000 a day in a catastrophe | 1,000 claims in 10 minutes (1.67 a second, 3.6 times that average): 1,000 of 1,000 accepted and processed, 891 accepted and 801 processed inside the window, errors 0.02%, request threads full for 96% of the run; queue designed only ([architecture.md](architecture.md) §4.1) | [load-test.md](../evidence/load-test.md) | **Partly measured**: the burst, not a day |
| Throughput | Documents of up to 100 pages per claim | A single PDF over 50 pages is refused (`too_many_pages`) and an upload over 20 MB is refused (`app/intake/readers.py`); 100 pages split over several uploads were not tried. OCR budget 180 s per document; extraction reads at most 20,000 characters a page and coverage 60,000 characters (W42) | Code limits | **Not met** for a single 100-page PDF; **untested** otherwise |
| Throughput (partial) | — | 200 claims + 100 two-page scans by 20 parallel clients in 15.01 s (21.3 requests/s), one process, SQLite, one laptop | [failure-sims.md](../evidence/failure-sims.md) §3 | **Partial**: not the load test, no model stages |
| Latency | Intake and extraction within 3 min per claim | P95 114.86 s from the claim's due arrival, 998 of 1,000 completed (2 held as `llm_response_blocked`) | [load-test.md](../evidence/load-test.md) | **Met** in the test (one machine) |
| Latency | Coverage check within 5 min | P95 121.34 s, 1,000 of 1,000 | [load-test.md](../evidence/load-test.md) | **Met** in the test (one machine) |
| Latency | Copilot answer within 8 s (P95) | P50 10.86 s, **P95 17.43 s**, max 30.40 s over 1,260 questions with 50 adjusters (4 held); one model call took P95 4.04 s, 2.72 calls a question; the rest is waiting for a request thread | [load-test.md](../evidence/load-test.md), W139 | **Not met** |
| Latency (failure) | — | A held model call after ADR-148: 0.49 s (connection refused), 1.02 s (503, 2 attempts), 40.51 s (provider hangs, 2 attempts of 20 s); while the breaker is open, under 1 ms. Before: 1.43 s, 1.80 s, 181.42 s | [failure-sims.md](../evidence/failure-sims.md) §1 Part B | Measured (local stub, not OpenAI) |
| Scale | 6 million policies | — | — | **Untested** |
| Scale | 100+ alert and rule types | 4 fraud rules built (photo reuse, inflated estimate, payee change before settlement, accounts or phones shared across claims, ADR-145) | [scope-matrix.md](scope-matrix.md) §1 | **Not met** |
| Scale | 1,500 concurrent adjusters and partners | — | — | **Untested** |
| Availability | 99.9% | — | Single process, no redundancy | **Untested** |
| Availability | Intake and work queues continue without the LLM | There are no work queues. Fast-failing provider: model stages held, the recommendation still answered, no payment, no rejection; the fraud check had run before the outage, and intake was not probed during it. Hanging provider: before ADR-148, 45 extraction requests stopped the whole API, intake included, for about 3 minutes; after it (20 s limit, breaker, 32 call slots) the API kept answering, slowest probe 0.08 s, with 45 and with 225 hung requests. Held stages are re-run by a person | [failure-sims.md](../evidence/failure-sims.md) §1; W113, W242, W243 | **Partial**: the API keeps answering, but nothing re-runs on its own (no queue); measured with a stub, not the provider |
| Security | No clear personal, financial or health data, or unblurred plates and faces, in prompts, embeddings or logs | Canaries: 0 hits in every leakage test (security job: 141 passed in run 49448626213, main at 1cbea7e, and in run 49771868337, main at f9c6454); eval gate: 0 of 2,299 texts (2026-12-15); failure simulations: 0 in 98 texts (LLM), 54 per OCR case, 622 log records (surge). Other values, on our own templates (recogniser alone, W21): 80 of 160 hard-row names, 40 of 40 engine numbers without a cue and 2 of 2 unlisted diagnoses left in clear. Plates: 0 readable in 348 synthetic variants (6 held); on 882 real photos (not Indian) after ADR-137, 2 of 902 plates sent sharp in 2 of 807 released photos ([plates-real.md](../evidence/plates-real.md), W199). Faces: miss rate unmeasured | [tests/leakage/](../tests/leakage/), [failure-sims.md](../evidence/failure-sims.md), W21, W55, W48 | **Met for canaries only**; **not met** for names, engine numbers and diagnoses outside the rules; real-photo plates **not met** (2 sent sharp, W199); faces **untested** |
| Security | RBAC; approved and audited payouts | Negative tests and approval tests pass; one blocked CI run per gate | [tests/access_negative/](../tests/access_negative/), [ci-failures.md](../evidence/ci-failures.md) | **Met in tests**; identity is a stub (W5, W100); the claimant is not checked against the policyholder, so an impostor's first claim can be paid after human approval (W211) |
| Compliance | IRDAI claim-handling rules | — | The IRDAI Master Circular 2024 (primary source, cited in [business-case.md](business-case.md) §1 item 4 and §2.5) forbids rejecting or closing a claim because documents are missing or it was notified late; the system never rejects (red line 2, `NO-REJECT-*`, 0 of 197 measured). The circular's timelines (surveyor within 24 hours, decision within 7 days of the survey report; pilot KPIs in business-case §7) are not implemented or monitored | **Partial**: never-reject met; timelines not built |
| Compliance | DPDP Act 2023 | Masking, minimum-necessary access to health data and audited reveals are built; consent, erasure and retention are not | W127 | **Partial** |
| Compliance | Full audit trail | Intake, payment requests, approvals, executions, payee changes, reveals, stage runs and the refusals at these checks are audit rows in a hash chain, and tampering with existing rows is detected. Not audited: plain reads of claim lists and claims, request-validation errors (422, logged only), some repeat requests (for example a re-sent execution of a paid payout) | `AUDIT-APPEND-ONLY-CHAIN` ([tests/acceptance/test_intake_and_audit.py](../tests/acceptance/test_intake_and_audit.py)) tests tamper detection, not completeness; insider limits W9, W12 | **Partial** |
| Reliability | No lost documents | 200 claims and 100 scans: 0 missing; OCR outage: original kept, document attached, recovered by a resend | [failure-sims.md](../evidence/failure-sims.md) §2, §3 | **Met at small scale** |
| Reliability | One claim per submission | 20 racing duplicates in the burst: 20 replays, 200 claims stored for 200 ids | `INTAKE-RESEND-ONE-CLAIM`; [failure-sims.md](../evidence/failure-sims.md) §3 | **Met at small scale** |
| Reliability | No duplicate payments | A re-sent execution of the same payment pays once. Two separate proposals for the same money (different payment ids, for example a retried copilot question) are not de-duplicated; each still needs its own approval (W80) | `APPROVAL-T05-RESEND-PAYS-ONCE`; concurrency on PostgreSQL with two connections unproven (W2, W71) | **Met** for one payment in tests; **not met** across proposals |
| Accuracy | Key-field extraction ≥ 90% | 0.971 (238/245 fields) | eval gate replay on main 1cbea7e and CI run 49448626213, owner's recording of 2026-12-15 ([evidence/metrics.md](../evidence/metrics.md) §1.1); W130 | **Met** on 53 synthetic claim runs (112 documents), many reusing the facts of the generator claims (W93, W94, W95); scans and photos not scored |
| Accuracy | Coverage agreement ≥ 80% with labelled claims | 0.887 (47/53); the six misses are all `unclear` | eval gate replay on main 1cbea7e and CI run 49448626213 ([evidence/metrics.md](../evidence/metrics.md) §1.2); W108 | **Met** on synthetic, agent-written labels (W94) |
| Accuracy | Zero automated rejections | 0 of 197 claim statuses and coverage rationales checked by the eval gate | eval gate replay on main 1cbea7e and CI run 49448626213; `NO-REJECT-ENUM`, `NO-REJECT-DB-SCHEMA`, `NO-REJECT-GENERATED-TEXT` | **Met** |
| Accuracy (own target) | Citation faithfulness ≥ 0.95 (`eval/thresholds.yaml`; not a PDF figure) | 1.000 (75/75), 17 of 92 cases abstained | eval gate replay on main 1cbea7e and CI run 49448626213 ([evidence/metrics.md](../evidence/metrics.md) §1.3) | **Met**; abstentions excluded from the denominator (ADR-091) |
| Recoverability | Rollback within 15 min; every affected claim identified and reprocessed | Rollback 10 s; 7 of 7 affected claims identified from stored rows, reprocessed and verified | [evidence/drill.md](../evidence/drill.md) (one local drill, stand-in model) | **Met in the drill**; production recovery time not measured (W133, W135) |
| Observability | End-to-end traces | A claim's requests are joined by claim id and shown with its audit rows, intake to decision; spans hold allow-listed attributes only (`LEAK-TRACES`) and are stored in the database. Model-call spans carry token counts (tested with a stand-in client; no real run shown). No span per stage inside a request, no cost | [evidence/ui/trace-claim-timeline.jpg](../evidence/ui/trace-claim-timeline.jpg), ADR-115, W77, W91 | **Met for the log view**, with those gaps |
| Observability | Security audit events | Per claim in the trace log and audit trail; refusals, reveals and payout and payee decisions across claims (newest 100 in the view) for senior adjuster, claims manager and investigator. No search, filter or alert | [evidence/ui/trace-security-events.jpg](../evidence/ui/trace-security-events.jpg), ADR-115 | **Met for the log view** |
| Observability | Claims metrics and dashboards | AI side only: model calls, tokens and ₹ cost by stage, latency P50/P95, holds, abstentions, denials and PSI input drift for a time window, for the claims manager. Filled only by an offline run with the stand-in model, so its token, cost and latency figures are not measurements. Claims metrics (volume, cycle time, fast-track rate, referrals) are not computed | [evidence/ai-monitoring.md](../evidence/ai-monitoring.md), ADR-127, W126, W169 | **Partly met** (AI monitoring view); **not met** for claims metrics |

The accuracy numbers are the gpt-6-luna recording of 2026-12-15T01:55:27Z, replayed offline
on main at 1cbea7e. The first recording (2026-12-14, 0.774 coverage) is kept for comparison
in [evidence/metrics.md](../evidence/metrics.md) §5.

## 2. Requirements the prototype misses

### 2.1 Non-functional

| Requirement | Why it is missed | Plan to close | W |
|---|---|---|---|
| Throughput and latency at 4,000 / 40,000 claims a day | OCR, extraction, coverage, damage and the copilot run inside the HTTP request; no queue, no worker pool | PostgreSQL job queue with lease, retry and dead letter ([architecture.md](architecture.md) §4), worker pools per stage, several API processes; the load test of 2026-12-15 measured the current design, and the same test is the check after the queue | W33, W42 |
| Intake continues without the LLM | Built (ADR-148): 20 s an attempt, 1 retry, a breaker and 32 call slots, so a hang no longer takes every thread. Not built: a held stage waits for a person to re-run it, and a slowly dripping reply is not bounded | Model calls as jobs with their own concurrency limit, re-run from the queue when the breaker closes; a wall-clock deadline per call | W113, W242 |
| OCR outage: documents queued and processed on recovery | Nothing re-reads a `pending` or `failed` scan on its own; a person must resend the file | OCR job per stored scan with backoff and a dead-letter list | W33 |
| OCR outage: claim flagged as pending documents | An unread scan does not stop extraction, coverage or a `fast_track` recommendation | Treat a document with unread pages as an unchecked input | W112 |
| Coverage agreement ≥ 80% | Closed on 2026-12-15: 0.887 (47/53) after the prompt fix (ADR-103) and a catalogue per peril (ADR-104), on the owner's re-recording. It was 0.774 (24/31) before | — (met; moved to §1). Remaining gap: the labels are synthetic and agent-written, so the number is agreement with them, not with a claims expert | W108, W94 |
| 100+ alert and rule types | Four rules built: photo reuse, inflated estimate at one garage, payee change before settlement (P0 scope), and accounts or phones shared with other people's claims (ADR-145) | Graph checks over shared garages; late or inconsistent reporting; a route to dismiss a false signal (W226) | W49, W50, W225, W226 |
| 99.9% availability; backups | One process on a laptop; no redundancy, no backup or restore tested | Managed PostgreSQL with point-in-time restore in India; several API instances; a restore test | W128 |
| Recoverability in 15 minutes | Met in one drill of a code release on coverage ([evidence/drill.md](../evidence/drill.md): rollback 10 s, 7 affected claims found and reprocessed). Not shown for production: assessments carry no catalogue stamp, so affected claims were found by stored statement and deploy window (W133); the monitor and rollback are a runbook, not automated (W135); schema changes have no migrations; extraction keeps no run history and damage results are not stored, so a bad release of those stages could not be traced by query | Stamp each assessment with a prompt and catalogue hash; scheduled monitor with automated rollback; Alembic migrations; run history for every stage ([architecture.md](architecture.md) §4.2) | W19, W57, W133, W135 |
| Observability: metrics and dashboards | The AI monitoring view computes model calls, tokens, cost, latency, holds and drift per window (ADR-127), but no claims metrics; no check runs on a schedule and nobody is alerted; a copilot run's cost is not on its trace; traces have no exporter | Claims metrics from audit and run tables; scheduled checks with alert delivery; usage on the `llm.complete` span; OTLP exporter | W88, W77, W91, W126, W169 |
| Compliance: IRDAI timelines, DPDP consent, retention, erasure | Never-reject is enforced; the IRDAI timelines (surveyor within 24 hours, decision within 7 days of the report) are not tracked; lifecycle duties are out of the one-week scope | Timers and alerts for the IRDAI timelines; client's compliance team sets retention and erasure rules; consent capture with real identity | W127 |
| Documents up to 100 pages | A single PDF over 50 pages or 20 MB is refused; text beyond the extraction and coverage limits is not read | Per-page OCR jobs and a higher page limit; retrieve the relevant pages by search instead of truncating; chunked summaries | W42, W90 |
| Commercial vehicles; two-wheeler photos | Scope limits decided by the owner | Wordings, catalogues and plate styles for them | W124, W123 |
| Requirement 2 items | Mostly designed only; partly built where [scope-matrix.md](scope-matrix.md) §5 says so (evaluation harness, hold on an open case, AI side of the operations dashboard, an offline judge for copilot answers run only with the stand-in model) | Build before scale | W125 |
| An OCR-misread identifier stays in clear | OCR reads an IFSC's zero as the letter O, so the recognisers missed it and it stayed in clear in the stored page text (it is not sent to the model: the gateway checks every prompt). Since ADR-138 look-alike misreads are folded: an undeclared IFSC with one misread leaks 12.0% (was 37.0%), a declared one 0.0%; a dropped character still leaks 69.7% undeclared ([evidence/pii-recall.md](../evidence/pii-recall.md) §1). The related chunker fault that held wording text as a person name was fixed on 2026-12-15 (W130) | Misreads outside the look-alike table and dropped characters (W205, W207) | W114, W130, W205, W207 |

### 2.2 Security and data protection

| Requirement | Why it is missed or weak | Plan to close | W |
|---|---|---|---|
| Real authentication (SSO), expiry and revocation of sessions | Hashed bearer tokens without expiry stand in; the workbench picks a demo user | OIDC with short-lived tokens; never serve the demo beyond 127.0.0.1 | W5, W100 |
| Consistent pseudonymisation of names everywhere | Own rule-based recognisers (no NER): names in lower case or capitals without a cue are missed (80 of 160 in the measured hard rows; on synthetic values made realistic, 7.7% of undeclared names as written and 26.3% with one misread are left in clear and pass the gateway, [evidence/pii-recall.md](../evidence/pii-recall.md)); business names can carry a person's name | NER for names; measure recall on real documents | W21, W24, W98, W99, W206 |
| Vehicle identifiers tokenised | Engine numbers without the word "engine" are not found; glued or lower-case split values are missed | Cue-less shapes when the evaluation measures them | W27, W38 |
| Faces blurred before any model call | The real face detector's miss rate is unmeasured (tested with a scripted detector) | A hand-labelled face set through `harness.image_blur.miss_rate` | W48 |
| Plates blurred before any model call | Shape detector tuned on 12 synthetic photos, plus two trained plate models (ADR-137); on 882 real photos (not Indian) 2 of 902 plates sent sharp, both small; blur is not proven irreversible | Small plates (W199); Indian plates (W175); solid fill if a blurred plate is read back | W55, W56, W199 |
| Health data minimum-necessary | An undeclared medical scan is readable by staff and is indexed | Classify documents at extraction and re-mark medical ones | W73, W78 |
| Access through cached results after revocation | There is no result cache, so the case is not exercised | Add the case when anything caches | W7 |
| Committee approval above ₹25 lakh | One user with the `committee` role can approve; authority limits are our assumption | Multi-member committee; limits confirmed by the client | W6 |
| Insider tampering of approvals and audit | Keys and the chain head live with the database | Key Vault, writes only through the service account, signed WORM checkpoints | W9, W12 |
| Approval bound to what the approver saw | The approval is bound to the payee version in force when it is saved, not to the version shown on the approver's screen; a payee change completed between viewing and clicking is approved as the new payee (it was itself verified and approved by two other people) | Send the expected payee version and amount with the approval; 409 on mismatch | W10 |
| Payout only to the policyholder or someone they named | No policyholder record or registered contact exists; the phone and account given at intake are taken as filed, and the out-of-band check covers payee changes only, calling the phone given at intake. An impostor's first claim is stopped only by the people in the approval chain, who have no policyholder record to compare with, or by an investigation | Policyholder contact from the policy admin system; OTP to the registered contact at first notice, a mismatch held for review; out-of-band call to the registered contact (ADR-140, accepted, not built) | W211 |
| Staff access limited to assigned claims | Every staff role can read every claim and payment by id; parties are limited to linked claims | Assignment-based access rules | W11 |
| Party links and role changes | A wrong party link cannot be removed (no route); a role change during a copilot run can mix results of both roles | Unlink route (audited); compare the role read at the start of the run | W72, W89 |
| Full audit trail | Reads of claim lists and claims and request-validation errors are not audit rows | Audit reads of claim data; count validation errors in metrics | — (code: `app/main.py` `list_claims`, `validation_error`) |
| Prompt injection cannot cause a payout | Met (it cannot be paid), but an injected instruction can create one *proposed* payout per run | Show "proposed via copilot" in the approval queue | W79 |
| No sensitive data in logs (test harness) | A failing test can print canary values into the CI log (pytest tracebacks of the fake model) | Spec change: a `__repr__` without the script; scan CI logs for canaries | W107 |
| API surface | `/docs`, `/redoc`, `/openapi.json` are open without authentication | Disable or protect outside development | W14 |
| Secrets scanning | No full-history scan; pushes to main scan nothing | One full-history scan; a CI job for it | W17 |
| Branch protection | Main is protected only by local hooks (GitHub Pro needed for a private repository) | Branch protection if the plan changes | W16 |
| UI code scanned | `ui/` and `scripts/` are not type-checked or scanned by bandit | Spec change for the owner | W104 |

### 2.3 Workflow and workbench (owner's UX handoff, 2026-12-16)

The offline HTML mock shown in the presentation is a mock with simulated replies. It is not
evidence of any row below.

| Requirement | Why it is missed or weak | Plan to close | W |
|---|---|---|---|
| A first notice of loss gets a claim id before the estimate and payee exist | `POST /claims` requires a positive estimate, a payee, full claimant details and the VIN | Designed only (ADR-131, proposed): a first-notice route; estimate and payee added later to the same claim; never zero or a dummy account. Not built before the presentation | W183 |
| No payout while the payee is missing or unverified, with a reason a person can act on | Approval and execution already refuse with no payee in force, but approval answers a bare 404; a form-intake payee is in force without an out-of-band check | Designed only (ADR-132, proposed): 409 `estimate_missing` and `payee_missing`; the first later payee through the ADR-070 workflow | W184 |
| Copilot opened from the claim, beside the claim's views | The panel is built (pinned or unpinned, ADR-130, PR #67; answers tested with a stand-in model, cited answers and proposals not walked in a browser). The claim screen is still one long page: the hub's header and tabs are not built | Build the hub after the presentation (ADR-130) | W182, W190, W192 |
| A conversation the copilot remembers | Each question reaches the model alone; the history is display only | Not planned before the presentation; separate decision | W180 |
| A citation shows only what was read | Built (ADR-130, PR #67): citations to unread pages are dropped and counted, and an unread page opens as "not readable" (`tests/integration/test_copilot_citations.py`). Left: `dropped_citations` is one count for every reason, so the panel cannot say which citation was dropped or why | — | W181, W191 |

## 3. Pending evidence (not done; not claimed)

| Item | Where it will appear | Status |
|---|---|---|
| Seeded vulnerability: found, fixed, regression-tested, verified | `evidence/seeded-vulnerability.md` (planned) | Waiting for the panel's seed pack |

Listed here earlier and done since: the load test ([evidence/load-test.md](../evidence/load-test.md),
real API, one run; copilot P95 failed), the bad-release drill
([evidence/drill.md](../evidence/drill.md), stand-in model), the final AI numbers after the
coverage fix and re-recording ([evidence/metrics.md](../evidence/metrics.md) §1) and a green,
promoted CI run on main (run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213), [evidence/ci-failures.md](../evidence/ci-failures.md)).

## 4. Dataset volume against the assignment

The assignment's dataset table asks for about 100,000 records. The tests, the eval gate and
the demo run on the small committed set (generator v1, 28 claims). The volume set is
generator v2 ([scripts/datagen/v2](../scripts/datagen/v2/README.md), W142): generated outside
git from the three public datasets with seed 20261215 and run through the API offline on
2026-12-15 (fake model and embedder, no model call, SQLite). "Generated" counts come from
[evidence/datagen-v2/manifest.json](../evidence/datagen-v2/manifest.json); "in the app" from
[load-results.json](../evidence/datagen-v2/load-results.json), what the database held after
the run.

| Assignment row | Asked | Generated (v2) | In the app after the run | Verdict |
|---|---|---|---|---|
| Claims (structured), public dataset 1 | About 15,000, CSV, with fraud labels | 15,420 claims, one per Kaggle row, the fraud label kept as ground truth (923 positive); plus 1,000 Mendeley claims (247 positive) and 2,600 Chennai flood claims: 19,020 | 19,020 claims, each with its garage estimate (19,020) and a fraud check | **Met** for volume and labels; the rows are US data relocated (W159), dates rebuilt (W160) |
| Policies and customers, public dataset 2 | About 1,000 detailed records plus synthetic policy numbers and add-ons | 1,000 detailed policies with their customers from the Mendeley rows (synthetic policy numbers, products and add-ons on the ten wordings); 18,020 more claim-level schedules for the Kaggle and flood claims | 19,020 policy schedules loaded; customer detail is in the generated set, not in an app table | **Met** (customer attributes are not loaded into the app) |
| Damage photos, public dataset 3 | About 1,500 JPG, some reused across claims | 1,500 JPG on 1,004 claims from the 814 Roboflow source images: 190 deliberate reuses across claims, 496 close-ups of a claim's own picture | 1,500 photos stored; 310 photo-reuse warnings on 190 claims, all on the deliberate reuses (no accidental match among the 814 pictures) | **Met**; no number plates on them, so plate redaction was not exercised (W162) |
| Fraud and catastrophe scenarios | 5 labelled scenarios with 100+ alerts each | 5 scenarios with 120, 130, 110, 140 (Chennai flood, inside 2,600 claims) and 120 expected alerts | Alerts raised on the expected claims: photo-reuse ring 120 of 120, garage inflation 130 of 130, payee change 110 of 110, Chennai flood 140 of 140, staged accident 0 of 120 (run of 2026-12-15, before ADR-145). Outside the scenarios 447 inflated-estimate alerts, all on Mendeley claims (an artefact of scaling their amounts, W161). Since ADR-145 (2026-12-16, [evidence/shared-accounts.md](../evidence/shared-accounts.md)): the 30 flood claims the generator labelled as sharing six accounts are flagged `shared_bank_account`, so 170 flood claims are flagged: the 140 expected alerts and these 30 scenario members, which the generator left out of its expected list (not false positives), 118 of the 120 staged-accident claims are flagged `shared_phone`, and the 12 canary-identity claims are flagged because the generator also gave them a shared canary account | **Met for detection of injected scenarios**: all five alert; the staged rings only through the phone they were given, not their late reports (ADR-123); every recall here is by construction (W161) |
| Documents | About 1,000 PDF and scanned images | 1,000 PDF: 350 estimates, 250 invoices, 250 police reports, 150 hospital bills; 432 image-only scans, 568 text PDFs; from templates, not an LLM | 1,000 documents stored, every one read (`ocr_status` done; 150 declared medical reports) | **Met** for volume; templates, little variety (W162). Realistic alternative, measured apart (plan B, ADR-164, [evidence/near-real-data.md](../evidence/near-real-data.md) §6): 1,000 near-real documents on 320 claims (estimates 320, invoices 200, FIRs 160, medical 120, licences 100, schedules 100; 556 scans at L1-L3, the rest digital), 66 s to build; medical oversampled on purpose (12%). OCR fields read exactly 0.90 at L1, 0.25 at L2, 0.13 at L3; medical identifiers kept in clear (W317, W318); offline only, no real model |
| Policy wordings | 10 PDF | unchanged: 10 synthetic wordings, each as PDF and JSON | 10 loaded | Met |
| Emails | 2,000 EML | 2,000 EML: 135 payee-change requests, 600 flood notices, 827 first notices, 438 follow-ups | 2,000 emails stored and attached to their claims | **Met** for volume; single messages, no threads or attachments (W162) |
| Total | About 100,000 records | 62,560 top-level records (19,020 claims, 19,020 policies, 1,000 customers, 19,020 estimates, 1,500 photos, 1,000 documents, 2,000 emails); 106,232 when the 62,692 estimate lines are counted instead of the estimates | as above | **Partly met**: the count depends on what a record is |

Not run on the volume set: extraction, coverage, damage, recommendations and the copilot (the
model stages need the owner's key; with the fake model their results would be empty), and
the demo still seeds the reduced set (W103).

