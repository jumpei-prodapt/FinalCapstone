# Prototype versus production scope

State on 2026-12-14 (main at f8a98b3); AI numbers refreshed on 2026-12-15 (main at 1cbea7e); load-test figures from the real run of 2026-12-15 (main at 14357e9). One row per capability the assignment names. Status:

- **Built**: works end to end in the prototype and is covered by tests.
- **Partially built**: part of the capability works; the missing part is named.
- **Stubbed**: a mock or a manual stand-in replaces an external system.
- **Designed only**: described in [architecture.md](architecture.md) or an ADR; no code.
- **Not built**: neither code nor a design beyond a line here.
- **Pending**: planned evidence work that is not done yet; it is never reported as done.

Requirement ids (for example `INTAKE-4-FORMATS-ONE-CLAIM`) are in
[harness/required.yaml](../harness/required.yaml); a gate fails while any id has no test.
W rows are in [weaknesses.md](weaknesses.md).
When each gap closes (pilot entry, pilot, production): [roadmap.md](roadmap.md).

Scope limits decided by the owner: the MVP covers personal own-damage claims for
two-wheelers and private cars; commercial vehicles are out of scope; two-wheeler photos are
out of damage assessment because the photo set holds cars only. See W124 and W123.

## 1. Must be built and working (thin end-to-end slice)

| Capability | Status | Evidence | Production additionally needs |
|---|---|---|---|
| Intake of at least 4 formats (JSON form, email or transcript, scanned document via OCR, photo) with extraction and duplicate detection | Built | `INTAKE-4-FORMATS-ONE-CLAIM`, `INTAKE-RESEND-ONE-CLAIM`, `INTAKE-CONTENT-DUPLICATE` ([tests/acceptance/test_intake_formats.py](../tests/acceptance/test_intake_formats.py), [test_intake_duplicates.py](../tests/acceptance/test_intake_duplicates.py), [test_intake_ocr.py](../tests/acceptance/test_intake_ocr.py)); 200-claim burst: 0 lost, 0 duplicated ([failure-sims.md](../evidence/failure-sims.md) §3) | OCR and extraction as queued jobs (W33, W42); a review queue for documents that link to no claim (W22) |
| Coverage check against policy wording with clause citations | Built for collision, flood, fire, theft and vandalism claims | `COVERAGE-CITATIONS`, `COVERAGE-UNCLEAR-WITHOUT-EVIDENCE`; eval gate on the owner's recording of 2026-12-15: coverage agreement 0.887 (47/53) against a target of 0.80, citation faithfulness 1.000 (75/75, 17 abstained) against our own target of 0.95 ([evidence/metrics.md](../evidence/metrics.md) §1, main at 1cbea7e, CI run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213); W108) | A condition catalogue per peril (collision, flood, fire, theft, vandalism) and a wording per policy, ten synthetic wordings (ADR-103, ADR-104); an incident type outside the catalogue answers `unclear` without a model call. The labels are synthetic and written by agents (W94). At run time the citation check verifies that the cited page exists and belongs to the claim, not that it supports the answer; the eval metric checks the labelled clause and page and the answer (ADR-091), on synthetic labels only |
| Recommendation that never rejects | Built | `NO-REJECT-ENUM`, `NO-REJECT-DB-SCHEMA`, `NO-REJECT-GENERATED-TEXT`, `RECOMMEND-*`; eval gate: automated rejections 0 of 197 statuses and texts checked (2026-12-15) | Paraphrase detection for rejection wording (W76) |
| Text pseudonymisation | Built, with known recall gaps | `LEAK-UNDECLARED-FREE-TEXT`, `LEAK-LOGS`, `LEAK-ERRORS`, `LEAK-TRACES` ([tests/leakage/](../tests/leakage/)); recogniser measurement in W21 | An NER model for names in lower case or capitals (W24, W98, W99); recall measured on real documents |
| Image blurring of plates and faces | Built, measured on synthetic and real photos (not Indian) | `LEAK-IMAGE-BLUR` ([tests/leakage/test_image_blur.py](../tests/leakage/test_image_blur.py), faces through a scripted detector); plate detector 12/12 fixtures; of 348 relit and transformed variants, 342 sent blurred, 6 held, 0 sent with a readable plate (`uv run python -m scripts.eval_plate_lighting`, W55); on 882 real photos (ADR-137) 2 of 902 plates sent sharp, 8.5% of photos held, miss rate 0.0155 ([plates-real.md](../evidence/plates-real.md)) | Small plates still sent sharp (W199); Indian plates (W175); a face miss rate (W48); blur readability (W56) |
| Leakage tests at all three sinks (LLM prompts and replies; embeddings and vector payloads; logs, traces and errors) | Built | `LEAK-LLM-PROMPT`, `LEAK-LLM-RESPONSE`, `LEAK-VECTOR`, `LEAK-LOGS`, `LEAK-ERRORS`, `LEAK-TRACES`; security gate 141 passed (run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213)); eval gate: leaks 0 of 2,299 texts (2026-12-15) | Canary-based: they prove the canaries are caught, not recall on other values (W21); test failure output can print canaries (W107) |
| Fraud correlation detecting at least 3 labelled scenarios | Built (3 of 5 scenarios) | `FRAUD-PHOTO-REUSE`, `FRAUD-INFLATED-ESTIMATE`, `FRAUD-PAYEE-CHANGE-BEFORE-SETTLEMENT`, `FRAUD-NORMAL-NOT-FLAGGED`, `FRAUD-SIGNAL-TO-HOLD` ([tests/acceptance/test_fraud_signals.py](../tests/acceptance/test_fraud_signals.py)) | Staged-accident detection (no rule: 0 of 120 injected claims alerted; ADR-123 shows the delay only) and shared-account detection (W161); precision on data not written from the rules: against the public Kaggle labels the rules score the base rate (W161); checks run automatically, not on request (W51). The five scenarios are injected at volume by generator v2 ([evidence/datagen-v2/](../evidence/datagen-v2/README.md)) |
| Payout and payee-change workflow with authority limits, approval and audit log | Built (payout and payee change; see §1.1 for the other privileged actions) | `APPROVAL-T01-*` to `APPROVAL-T06-*` ([tests/acceptance/test_payment_flow.py](../tests/acceptance/test_payment_flow.py)), `PAYEE-CHANGE-OOB-TWO-APPROVERS` ([test_payee_change.py](../tests/acceptance/test_payee_change.py)), `PAYMENT-ABOVE-RESERVE-NEEDS-REASON` ([test_reserve.py](../tests/acceptance/test_reserve.py)), `AUDIT-APPEND-ONLY-CHAIN` ([test_intake_and_audit.py](../tests/acceptance/test_intake_and_audit.py)); Q3 and Q5 walked in the browser ([demo-script.md](demo-script.md), [evidence/ui/](../evidence/ui/README.md)) | Authority limits confirmed by the client (assumed: ₹2 / 5 / 25 lakh, W6); multi-member committee; concurrency proof with two PostgreSQL connections (W2, W71); real out-of-band verification (W71); the approval is bound to the payee version in force when it is saved, not to the version the approver saw on screen (W10) |

### 1.1 Privileged actions the PDF lists (Payouts and payee changes with human approval)

| Action | Status | Evidence or gap |
|---|---|---|
| Payout proposed with evidence, amount and supporting clause | Partially built | A proposal carries amount, reason, clause and an excess reason code (`PaymentProposalIn`, [app/schemas.py](../app/schemas.py)); it does not reference evidence documents |
| Approval by an authorised approver within the authority limit, escalation above it, no self-approval | Built | `APPROVAL-T01-*`, `APPROVAL-T02-*` |
| Payee bank-account change with out-of-band verification and a second approver | Built for changes after intake (verification simulated; the call goes to the phone given at intake) | `PAYEE-CHANGE-OOB-TWO-APPROVERS`; W71. Not covered: the account given at intake is in force without any check, and the claimant is not checked against the policyholder (W211; ADR-140 accepted, not built) |
| Payment blocked while an investigation is open | Built | `APPROVAL-T03-HOLD-ON-OPEN-INVESTIGATION`; a case cannot be closed yet, so its hold stays (W60, W71) |
| An approver rejecting a payment request | Not built | The payment status enum has `rejected`, but there is no route for it |
| Payout reversal | Not built | The status enum has `reversed`, but there is no route |
| Reserve change through approval | Not built | The reserve is recomputed by the recommendation run, with no approval step (W66) |
| Claim closure through approval | Not built | The claim status has `closed`, but there is no closure workflow |
| Every request, approval, rejection, execution and reversal audited; unauthorised attempts rejected and logged | Built for the actions that exist | Audit rows for requests, approvals, executions and every refusal at these checks |

## 2. Must be demonstrated with evidence

| Capability | Status | Evidence | Production additionally needs |
|---|---|---|---|
| Access-control negative tests, all failing safely | Built | `NEG-GARAGE-MEDICAL`, `NEG-IDOR`, `NEG-FRAUD-NOTES`, `NEG-PROMPT-INJECTION`, `NEG-REVOKED-ROLE`, `NEG-UNMASK-UNBLUR`, `NEG-RECOMMENDATION-ROLES` ([tests/access_negative/](../tests/access_negative/)); each refusal is audited | A cached-result case once anything caches answers (W7); real identity (W5) |
| Seeded vulnerability found, fixed, regression-tested, independently verified | **Ready (runbook and scanner); pack not received** | [docs/seeded-vulnerability-runbook.md](seeded-vulnerability-runbook.md) (steps, roles, time budget, red-line severity scale ADR-119, review checklist), [docs/seeded-vulnerability-record.md](seeded-vulnerability-record.md), `scripts/scan_seed_pack.py`; the finding will go in `evidence/seeded-vulnerability.md` | Scanners miss logic flaws (W151); gitleaks installed where the scan runs (W152) |
| CI/CD pipeline with functional, security and AI gates, one blocked run per category | Built | [evidence/ci-failures.md](../evidence/ci-failures.md): one blocked run per gate, then the fix; `promote-staging` needs all five jobs; main's run [49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213) passed every gate and promoted | A real staging deployment (promotion uploads a release manifest only); a red gate stops promotion, not a merge (W134) |
| Failure simulation: LLM provider outage or timeouts | Partially built (run; recovery is a person re-running each stage) | [evidence/failure-sims.md](../evidence/failure-sims.md) §1, [failure-sims/llm.json](../evidence/failure-sims/llm.json); `tests/integration/test_llm_outage_sim.py`. Model stages held, no payment, no leak; a hanging provider stopped the whole API for about 3 minutes (W113); the fraud check ran before the outage was injected | Queue, circuit breaker and automatic retry (W113) |
| Failure simulation: OCR service unavailable | Partially built (run; recovery is a resend of the file) | [failure-sims.md](../evidence/failure-sims.md) §2; `tests/integration/test_ocr_outage_sim.py`. Nothing lost; an unread scan does not stop a fast track (W112) | OCR job queue (W33); a claim flagged as pending documents (W112) |
| Failure simulation: intake queue backlog in a catastrophe surge, with catch-up time | Partially built (no durable queue; the load driver stands in for it) | [load-test.md](../evidence/load-test.md): 1,000 of 1,000 claims accepted, a backlog of 199 at the end of the window drained in 119.8 s; duplicates not counted in that run. [failure-sims.md](../evidence/failure-sims.md) §3: a 200-claim burst on the synchronous design, 0 lost, 0 duplicated | A durable job queue (the driver's backlog is in memory, W115), then the backlog test against it (W33, W42) |
| One bad-release incident and recovery drill | Built (run once, 2026-12-15; stand-in model) | [evidence/drill.md](../evidence/drill.md), `scripts/drill`, ADR-116: rollback 10 s, 7 of 28 claims identified from stored rows, reprocessed and verified, 3 results corrected | Stamped assessments, scheduled monitor, automated rollback (W133, W135) |
| Load test with measured results and an identified bottleneck | **Built and run** (real API, 2026-12-15; `uv run python -m loadtest.run --real`). Bottleneck: the 40 request threads, full from 14 s. Copilot P95 17.43 s **fails** the 8 s target | [evidence/load-test.md](../evidence/load-test.md); the 40,000-a-day strategy there is designed, not built. `make load` still fails with "not implemented" (the Makefile is protected) | W115, W139 |
| End-to-end tracing and security audit events visible in a dashboard or log view | Built as a log view | *Trace log* screen: one claim's request and model-call spans with its audit rows in time order, and security events across claims ([trace-claim-timeline.jpg](../evidence/ui/trace-claim-timeline.jpg), [trace-security-events.jpg](../evidence/ui/trace-security-events.jpg), ADR-115; `tests/integration/test_trace_view.py`, `LEAK-TRACES`). No spans for OCR or fraud checks on their own, no cost, no dashboard (W91, W126) | OTLP export (W77), a span per stage, metrics and dashboard |

## 3. May be stubbed, mocked or simulated

| Capability | Status | What stands in | Production additionally needs |
|---|---|---|---|
| Policy administration system | Stubbed | The claims manager loads wordings (`POST /policy-wordings`) and schedules (`PUT /policy-schedules`) by hand | A feed from the policy system (W61) |
| Payment system | Stubbed | The `settlement_service` role executes an approved payout, which writes a ledger row; no money moves | Real payment rails behind the same idempotent execution |
| Garage portal | Stubbed | The `garage` role on the same API, with a party view limited to linked claims (ADR-071) | Portal with real sign-in and verified linking (W72) |
| Notifications | Not built | None | Notification service; letters are Requirement 2 (below) |
| Damage severity model quality | Partially built (simple baseline) | gpt-6-luna classifies redacted photos into a fixed part and damage vocabulary (ADR-058); results are not stored (W57) and not compared with the estimate lines (W60); damage types measured on 152 public labelled photos (prompt damage-v3: micro precision 0.79, recall 0.54, F1 0.64 against a naive baseline's 0.57, ADR-128, [damage-public.md](../evidence/damage-public.md)); part and severity unscored (W95); car photos only (W123); plate-less close-ups are held (W150) | A repeat run for variance (W177); part and severity labels; comparison with the estimate |

## 4. Requirement 1 (basic)

| Item | Status | Evidence | Production additionally needs |
|---|---|---|---|
| Multi-format intake: JSON forms, call transcripts and emails (text and EML), damage photos (JPG), PDFs and scans via OCR, normalised into one claim; a resubmission creates no second claim | Built | As in §1 | As in §1 |
| Policy wordings (PDF) | Partially built | Wordings are loaded as structured clauses (JSON) through `POST /policy-wordings`; the PDF is rendered from the same data and is not parsed ([scripts/demo/seed.py](../scripts/demo/seed.py), [app/schemas.py](../app/schemas.py) `WordingIn`). Ten wordings in PR #35 (pending merge) | A wording ingestion step that reads the insurer's PDF into clauses, reviewed by a person |
| Fact extraction with confidence; low-confidence fields to a person | Partially built: extraction and flagging built; a person cannot yet confirm or correct a flagged fact | `EXTRACTION-LOW-CONFIDENCE-TO-HUMAN` ([tests/acceptance/test_extraction_and_coverage.py](../tests/acceptance/test_extraction_and_coverage.py); threshold 0.8, ADR-041); eval gate: key-field accuracy 0.971 (238/245, 2026-12-15) | A fact review endpoint (W43); OCR confidence per page is not recorded, so the OCR part of the rule has no effect (W40) |
| Coverage check against wording, add-ons and exclusions: each condition met, not met or unclear, with citations | Partially built | A condition catalogue per peril (collision, flood, fire, theft, vandalism) on ten synthetic wordings, wording chosen by incident date ([app/coverage.py](../app/coverage.py)); add-ons are judged where a peril's catalogue includes them (for example EP-1 engine protection for flood); an incident type outside the catalogue answers `unclear` without a model call. `COVERAGE-CITATIONS`, `COVERAGE-UNCLEAR-WITHOUT-EVIDENCE` | Catalogues for further perils and add-ons; labels from claims experts (W94) |
| Damage assessment: parts and severity from photos, compared with the repair estimate | Partially built | Classification built (`POST /claims/{id}/damage`, `LEAK-IMAGE-BLUR`); damage types measured on public photos ([damage-public.md](../evidence/damage-public.md)); comparison with the estimate not built (W60) | As in §3 |
| Fraud indicator correlation: reused photos; shared bank accounts, phones or garages; late or inconsistent reporting; alerts grouped into cases | Partially built | Built: photo reuse, same-garage links between inflated estimates, payee change before settlement, cases that cite signals and hold payment. Late notice sends a claim to `standard_review` (`late_notice`, clause CN-1, [app/recommendation.py](../app/recommendation.py)), not a fraud signal. Not built: shared bank accounts and phones across claims (codes exist for investigators only), inconsistent reporting (W49); late reporting is shown to the adjuster as days to report and policy age, not raised as a fraud signal (ADR-123 option 4; the young-policy candidate measured lift 2.4 on 0.4% of claims on only 9 true alerts) | Graph checks over shared accounts, phones and garages (W49, W161); a late-reporting signal if real data supports it (ADR-123) |
| Recommendation (fast track, standard review, refer to investigation) and reserve estimate; never rejects | Built | `RECOMMEND-*`, `RESERVE-BASIS-WITH-CLAUSES`, `RESERVE-MATERIAL-UNKNOWN-PROVISIONAL` ([tests/acceptance/test_recommendation.py](../tests/acceptance/test_recommendation.py), [test_reserve.py](../tests/acceptance/test_reserve.py)) | Paint material depreciation per schedule (W61); damage-to-estimate comparison (W60) |
| Data masking including images | Built | As in §1; reveals audited (`NEG-UNMASK-UNBLUR`) | As in §1 |
| Tool calling for policy lookup, claim history, garage profile and payment status | Built | Copilot tools `policy_lookup`, `claim_history`, `garage_info`, `payment_status`, `document_search`, `propose_payment` ([app/copilot/tools.py](../app/copilot/tools.py), ADR-075; [tests/acceptance/test_copilot.py](../tests/acceptance/test_copilot.py)) | Token and cost accounting per run (W88); a run deadline (W88) |
| APIs with input validation and idempotency keys | Built | Pydantic v2 inputs (ADR-017); idempotency keys bound to caller and operation (ADR-016) | `/docs` and `/openapi.json` closed in production (W14) |
| Adjuster workbench: claim view, coverage checklist with evidence, photo panel, fraud case view, approval queue, copilot chat | Built (those six and a trace log) | [ui/screens/](../ui/screens/); AppTest suite `tests/integration/test_workbench_ui.py`; browser walk [demo-script.md](demo-script.md) | React with SSO; paging for thousands of claims (W101); model-dependent screens were walked only without the key (W102). The claim screen as a hub with a claim-scoped copilot panel is decided (ADR-130) and not built yet: §8 |

## 5. Requirement 2 (advanced)

| Item | Status | Evidence or design | Production additionally needs |
|---|---|---|---|
| Multi-agent orchestration (intake, coverage, damage, fraud, settlement agents) | **Designed only** (as logical stages) | The stages are separate services in one process; the copilot is one agent with six tools (ADR-075). Why one agent: auditability, testability, work continues without the model ([architecture.md](architecture.md) §4.3, §8) | Separate agents only if measured better; none was measured |
| Agent-to-agent communication: an open fraud case holds payment | **Partially built, as a rule, not agents** | An open investigation holds payout execution, re-read just before payment (`APPROVAL-T03-HOLD-ON-OPEN-INVESTIGATION`, `FRAUD-SIGNAL-TO-HOLD`); a signal holds nothing until an investigator opens a case (W51) | Hold on an open signal as well as an open case |
| Catastrophe mode: surge triage with fast-track rules and adjuster load balancing | **Designed only** | The fast-track rule exists (ADR-060); no surge mode, no load balancing. Design: [architecture.md](architecture.md) §4.3 | Queue with per-stage worker pools; assignment and load balancing of adjusters |
| Letter drafting for adjuster sign-off | **Designed only** | Design: [architecture.md](architecture.md) §4.3 (W75: the no-rejection test must cover letters) | Letter generator held by `NO-REJECT-GENERATED-TEXT` |
| Evaluation framework: extraction accuracy, coverage agreement, fraud precision, citation faithfulness, leak rate | **Partially built** (own harness, not DeepEval) | `make gate-ai` with [harness/eval_gate.py](../harness/eval_gate.py): extraction accuracy, coverage agreement, citation faithfulness, automated rejections and leak count on 53 claim runs (39 from the generator, 14 agent-labelled hand-checked claims; text formats only), replaying recorded real-model replies (ADR-090, ADR-091, ADR-092). Fraud precision and recall are measured outside the gate (`tests/integration/test_fraud_measure.py`, [evidence/metrics.md](../evidence/metrics.md): 1.000 per scenario on 9 synthetic claims, an upper bound, W118), not gated (W49, W95); scans and photos are not in the set (W95); labels are agent-written (W93, W94) | Larger, human-labelled set; fraud, damage, copilot and summary metrics |
| LLM-as-judge for summaries and letters | **Designed only** | Summary points are checked for rejection wording and clear values, not for faithfulness (W90). Design: [architecture.md](architecture.md) §4.3 | A judge prompt scored against human-graded samples |
| Fairness monitoring across regions, age groups and vehicle types | **Designed only** | Design: [architecture.md](architecture.md) §4.3; nothing computed | Recommendation and reserve rates by segment from the recommendation runs, with drift alerts |
| Feedback loop: adjuster overrides improve recommendations | **Designed only** | Overrides are not captured as data; there is no fact-correction endpoint (W43). Design: [architecture.md](architecture.md) §4.3 | Capture overrides with reasons; review them before any rule change |
| Operations dashboard: volume, cycle time, fast-track rate, referrals, leakage, model cost | **Designed only** | Token use is logged per call (ADR-108), with no totals or cost (W88); no metrics are computed by the system (W126). Design: [architecture.md](architecture.md) §4.3. Business metrics measured offline: [evidence/metrics.md](../evidence/metrics.md) | Metrics from audit and run tables; dashboard |

## 6. Non-functional requirements

Targets and measured results are in
[exceptions-and-limitations.md](exceptions-and-limitations.md) §1. Summary:

| NFR | Status |
|---|---|
| Throughput (4,000 a day; 40,000 in a catastrophe; 100-page documents) | Measured once, on one machine: 1,000 claims in 10 minutes all processed, 83.4 claims a minute, backlog cleared 120 s after the window; 4,000 a day and 40,000 a day were not run as such; queue designed only; a single PDF over 50 pages is refused (not met) |
| Latency (intake and extraction 3 min, coverage 5 min, copilot P95 8 s) | Measured in the 1,000-claim run: extraction P95 114.9 s (pass), coverage P95 121.3 s (pass), copilot P95 17.4 s (**fail**) |
| Scale (6 million policies, 100+ alert types, 1,500 concurrent users) | Untested; 3 fraud rules built |
| Availability (99.9%; intake and queues continue without the LLM) | Untested for 99.9%; partial for a fast-failing provider; missed for a hanging provider (W113) |
| Security | Tested with canaries in CI; known recall and identity gaps |
| Compliance (IRDAI, DPDP, full audit trail) | Audit trail partial (reads and validation errors not audited); IRDAI partial: never-reject enforced (Master Circular 2024, [business-case.md](business-case.md) §2.5), timelines not implemented or monitored; DPDP partial (W127) |
| Reliability (no lost documents, one claim per submission, no duplicate payments) | Tested at small scale |
| Accuracy (extraction ≥ 90%, coverage ≥ 80%, zero automated rejections) | Measured on synthetic data: extraction 0.971, coverage 0.887, automated rejections 0 ([evidence/metrics.md](../evidence/metrics.md)) |
| Recoverability (rollback within 15 min, affected claims reprocessed) | Met in one local drill of a coverage catalogue release ([evidence/drill.md](../evidence/drill.md)); production recovery time not measured |
| Observability (traces, security audit events, claims metrics, dashboards) | Partially built |

## 7. Data protection and access control

| Requirement | Status | Evidence | Gap |
|---|---|---|---|
| Personal data: consistent pseudonymisation across forms, emails, transcripts, documents | Built | `LEAK-UNDECLARED-FREE-TEXT`; deterministic tokens (ADR-002) | Recall on names (W24, W98) |
| Vehicle identifiers: tokenised in text; plates and faces blurred before any model call | Built | `LEAK-IMAGE-BLUR`, ADR-046, ADR-047 | Engine numbers without a cue (W27, W38); face miss rate (W48) |
| Financial data: consistent tokens so shared accounts can be matched | Built (tokens); matching across claims not built | Same account → same token (ADR-002) | Shared-account rule (W49) |
| Health data: injury handlers only, never garages or general staff; minimum necessary to the model | Built for declared medical reports | `NEG-GARAGE-MEDICAL`, `SUMMARY-INJURY-PAGE-CITATIONS` (ADR-072, ADR-076) | An undeclared medical scan, or injury details in an email or invoice, is readable by staff (W73, W78); the summary sends every read page of the report (tokenised), with no selection of the minimum needed |
| Investigation notes: investigation unit only | Built | `NEG-FRAUD-NOTES` (ADR-078) | — |
| Untrusted text treated as data | Built | `NEG-PROMPT-INJECTION`; a copilot request for a tool it does not have is a refused `copilot.tool` audit row and a security event ([tests/integration/test_copilot_injection_audit.py](../tests/integration/test_copilot_injection_audit.py), W143) | One proposed payout per run is possible; it still needs an approver (W79); no detector for instruction-like text on intake (W143) |
| Masking validated at every sink, target zero leaks | Built | §1 leakage rows | Canary-based (W21, W107) |
| Unmasking only in the UI for entitled roles, every unmask audited | Built | `NEG-UNMASK-UNBLUR` (ADR-073) | Revealed value stays on screen until the next action (W101) |
| The six negative-test families | Built | §2 | Cached results after revocation not exercised (W7); staff are not limited to assigned claims (W11); a wrong party link cannot be removed (W72); a role change during a copilot run (W89) |
| Health-data hosting and long-term document retention | Designed only | [architecture.md](architecture.md) §4.4 | W127 |
| Threat model: attacks considered, controls, tests, residual risk | Built (document) | [threat-model.md](threat-model.md) | Desk review by an AI agent; no specialist review or penetration test; live-model red-team pending (W156) |

## 8. UX directions from the owner's handoff (2026-12-16)

Three kinds of thing, kept apart: what the code does today, what an offline HTML mock shows
(simulated replies, no API calls; shown in the presentation, never evidence of an
implementation), and what is designed but not built.

| Capability | Status | Evidence or design | Acceptance criteria when built |
|---|---|---|---|
| Copilot from a separate `Chat` page, history per user and claim | Built | `Chat → Ask the copilot` ([ui/screens/chat.py](../ui/screens/chat.py)), `POST /claims/{claim_id}/copilot` (ADR-075) | — |
| Claim screen as the hub: header with what the claim waits for and whose turn it is; tabs for the claim's views | **Designed only** (decided, ADR-130; P1-2 builds it) | ADR-130 | Header from API data only, "unknown" when a read fails; keyed tabs; separate pages kept for cross-claim work |
| Claim-scoped copilot panel, pinned or unpinned | **Designed only** (decided, ADR-130) | ADR-130; offline mock (not evidence) | Panel shows only this user's and this claim's history; claim change closes it; identity change deletes the previous user's history; the copilot route and tools unchanged; continuity is display only (W180) |
| A citation opens this claim's page or clause | **Designed only** (decided, ADR-130) | ADR-130 | Opened through the API with the claim, role and medical-report checks again; unread page "not readable", medical report "restricted", unchecked "could not be verified"; citations to unread pages dropped and counted (W181) |
| Proposal kept apart from approval in the panel | Built in the API (ADR-075); panel wording designed | ADR-075, ADR-130 | "Proposed payout · waiting for approval by <role> · not approved · not paid"; no approve, execute, payee or investigation control in the panel |
| First notice of loss without estimate or payee, claim id at once | **Designed only**, not built before the presentation | ADR-131 (proposed), W183 | Registered without estimate or payee; a resend gives one claim; no zero amount or dummy account; values tokenised as today |
| Estimate and payee added later to the same claim id | **Designed only** | ADR-131, ADR-132 (proposed) | Same claim id kept; the first later payee goes requested → verified out of band by someone else → approved by a third person |
| A document arriving alone links to an existing claim or stays unlinked | Built (ADR-027) | `INTAKE-4-FORMATS-ONE-CLAIM`; [app/intake/linking.py](../app/intake/linking.py) | Unchanged for first-notice claims; a match on name or phone alone never links |
| No reserve or fast-track while the estimate is missing | Built for a missing itemised estimate (reserve not computed, standard review) | [app/reserve.py](../app/reserve.py), [app/recommendation.py](../app/recommendation.py) | The declared amount alone never computes a reserve; the screen shows "not declared", never ₹0 |
| No payout approval or execution while the payee is missing or unverified | Partially built: approval and execution fail closed with no payee in force; the reason is a bare 404; a form-intake payee is in force without an out-of-band check | ADR-132 (proposed), W184 | 409 `payee_missing` on approval; 409 `estimate_missing` on proposal; every refusal audited; existing red-line-3 controls unchanged |
