# Roadmap: from this prototype to production

**Numbers as of 2026-12-17, main at `8138e9e`; copilot judge and demo-question lines at `55dee53`.** Every number comes from `evidence/` ([index](../evidence/README.md)); where this page and `evidence/` differ, `evidence/` is right.

State on 2026-12-17 (main at 8138e9e). This page says where the prototype stands, what has
to be true before a pilot, what the pilot must prove, and what production needs. It adds no
new measurement: every number below is either quoted from a measured evidence item, taken
from a source named next to it, or marked **assumption**.

| Phase | What it is | When | Status |
|---|---|---|---|
| 1. PoC | Thin end-to-end slice on synthetic data, one machine | The capstone week, submitted 2026-12-19 | Prototype as submitted; see section 1 |
| Gate 1→2 | Pilot entry criteria | Before any real claim touches the system | **Not met**; see section 2 |
| 2. Pilot | Shadow mode on real claims at one insurer, 6–8 weeks | Not scheduled | Design only |
| 3. Production | The assignment's NFR targets on Azure India | Not scheduled | Design only ([architecture.md](architecture.md) §4) |

Sources used for thresholds: the assignment's non-functional requirements ("**PDF NFR**"),
the eval gate's thresholds in [eval/thresholds.yaml](../eval/thresholds.yaml) ("**eval
gate**"), [business-case.md](business-case.md) ("**BC §n**"),
[architecture.md](architecture.md) ("**Arch §n**"), and the W and R rows in
[weaknesses.md](weaknesses.md) and [risk-register.md](risk-register.md). Evidence ids (E1–E40)
are those of [evidence/README.md](../evidence/README.md).

## 1. Phase 1: proof of concept (this week)

### 1.1 What is shown

| Shown | Evidence |
|---|---|
| CI with functional, security and AI-quality gates, green on main (latest run [50687754102](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50687754102), main at 094f0bb, 2026-12-20 UTC: 3,304 tests passed on SQLite and on PostgreSQL; earlier [50525223177](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50525223177), main at b8b71b4, 2026-12-19: 3,007; record in [ci-runs/](../evidence/ci-runs/README.md)) | E1 |
| One intentionally failed run per gate; a red gate stops promotion | E2 |
| Extraction 0.971 (238/245), coverage agreement 0.887 (47/53), citation faithfulness 1.000 (75/75, 17 abstained), 0 automated rejections of 197, 0 leaks in 2,299 texts, on the recorded real-model replies (synthetic set, an upper bound). Beside them: coverage 0.736 (103/140) per condition, every miss `unclear` against `met` (W387, [metrics.md](../evidence/metrics.md) §1.2); near-real, real model, one run (2026-12-16): extraction 0.549 (778/1,416), coverage 0.556 (89/160) ([near-real-data.md](../evidence/near-real-data.md) §4.2) | E3, E4, E25 |
| No canary at any sink (prompts, replies, embeddings, vectors, logs, traces, errors, images) | E5 |
| Access-control negative tests refused and audited, including a copilot request for a tool it does not have | E6 |
| LLM outage, OCR outage and intake burst simulated: nothing paid, nothing rejected, nothing leaked, 0 of 200 claims lost | E7a, E7b, E7c |
| Load test, real API: 1,000 claims in 10 minutes accepted, extraction P95 114.86 s and coverage P95 121.34 s (targets met), copilot P95 17.43 s (target 8 s **not met**), first bottleneck the 40 request threads | E8 |
| Bad-release drill: detected in 6 s, rolled back in 10 s, 7 affected claims reprocessed and verified | E9 |
| Review findings fixed with regression tests | E11 |
| Workbench walk (the Streamlit workbench, 2026-12-14; removed by ADR-169): Q3, Q5, Q6 passed; Q2 at reduced scale; Q1 and Q4 partial without the model key | E12 |
| Security audit events and a per-claim trace view | E13, E14 |
| Recogniser, gateway and plate-redaction measurements on our own templates and 348 synthetic photo variants (0 sharp plates) | E15, E16 |
| Live-model red team, one run: 40 variants of RT-1 to RT-9 against gpt-6-luna, no red-line breach, 0 canary hits | E21 |
| AI monitoring view (stand-in model): tokens, cost, latency, holds, abstentions, denials and PSI drift per window; a flood surge red on peril (PSI 9.67) | E22 |
| Real photos: damage-v3 F1 0.6382 against a naive baseline's 0.5734 on 152 public photos; plates on the test split after ADR-157 and ADR-160: 0 of 902 sent sharp, 86 of 882 photos held; still sharp on the other splits: 5 of 1,840 (valid), 16 of 645 small plates (train); labelled damage under the blur on 163 close-ups 68% → 20% with the box cap ([blur-damage-tradeoff.md](../evidence/blur-damage-tradeoff.md)) | E23 |
| Near-real data, real model on 160 claims: extraction 0.549, coverage agreement 0.556, citation correctness 0.980; plan B (ADR-164, offline): 1,000 documents on 320 claims with 120 synthetic medical documents, OCR exact read L1 0.90, L2 0.25, L3 0.13 ([near-real-data.md](../evidence/near-real-data.md) §6) | E25 |
| Fixed stages against a supervisor with specialist agents, 3 real-model runs each on the 53 eval claims: the same quality within run-to-run variation (46–48 and 46–47 of 53), about 1.9 times the cost and twice the time; arm B skipped the fraud check on 5 of 38 runs ([multi-agent-comparison.md](../evidence/multi-agent-comparison.md), ADR-001 accepted 2026-12-19) | — |
| PII recall after ADR-156 (names read by context): 0 of 300 undeclared names as written and 13 of 300 with one misread reach the model on the rules' own sentences, 10 and 25 of 300 on a held-out set by the same author | E31 |
| Web UI (HTMX, ADR-151 rev. 3) walked in a browser, with the claim hub header, worklists per role, new-claim and payee-change steps | E33 |
| Business rules in any order: 40 random orders keep the invariants; 5 rules switched off each fail; one gap fixed (ADR-143 part A) | E27 |
| Shared bank account or phone signal (ADR-145): 30 of 30 injected shared accounts and 118 of 120 staged-ring phones on the v2 set (generator's own injection) | E29 |
| Damage compared with the estimate line by line, real model on 8 claims: 31 of 32 lines agree with agent labels | E30 |
| Business case with token cost from measured tokens per stage (per claim estimated, assuming 2 copilot questions and 5% of a summary a claim: ₹0.1846 in the load test; ₹0.2130 with the damage-v3 tokens from public photos, BC §4.2) and a break-even table instead of an ROI claim | E17 |
| Fraud rules: precision and recall 1.000 per scenario on 9 synthetic claims (an upper bound, W118) | E18 |

### 1.2 What is not shown

- **Evaluation is mostly on synthetic data.** The labels of E3 were written by the
  generator or by an AI agent (W93, W94); on synthetic data made realistic (E25) the real
  model scores well under the targets (extraction 0.549, coverage 0.556); the public
  Kaggle claims are run through the fraud rules only (lift 0.93, W161); damage on public
  photos is measured for types only, not parts or severity (E23, W95).
- **AI monitoring is a view, not operations.** It runs on stored rows with stand-in
  numbers; no alert reaches anyone (W169–W172); the claims side (ADR-180) is computed per read with no history (W126, W384).
- **The live-model red team ran once.** 40 variants, each once, on synthetic documents
  (E21; W165); no repeat on real-format documents.
- **The copilot-answer judge has run on the real model once** (2026-12-17, 53 eval claims, 198
  questions; [llm-judge.md](../evidence/llm-judge.md) §2.2): faithfulness 0.904 (fully faithful
  125/164 = 0.762), relevancy 0.982, expected source cited 93/98, abstain correct 191/196. Its
  agreement with the calibration labels is below ADR-133's 0.8 line for faithful (κ 0.77) and
  citation support (κ 0.60), so those two scores are estimates (ADR-168, accepted: reported as estimates for the
  presentation, then the cause is diagnosed; W330, W331).
- **Plan B's synthetic medical documents showed health identifiers left in clear** (W317–W319),
  measured offline only; no plan-B document went to a real model. ADR-181 and ADR-183
  (2026-12-20) tokenise them; 3 IP numbers one edit away, 2 of 30 diagnoses and 1 of 15 FIR
  injury texts remain in the injury summary prompt (W390, W393).
- **The seeded vulnerability has not been received**, so E10 is pending.
- **Q1 and Q4 were never walked in the browser with the real model** (W102). The demo's copilot
  questions were answered by the real model through the API on 2026-12-17: 33 of 35, 2 held,
  and two of the four suggested questions can only abstain on the demo claim
  ([copilot-demo-questions.md](../evidence/copilot-demo-questions.md), W329).
- **No human has checked the hand-checked labels** (W94).

**Phase 1 being done does not mean the system is ready for a pilot.** It shows the design
works end to end on synthetic data and that the red lines hold in tests. Section 2 lists
what is still missing before a real claim may enter it.

## 2. Pilot entry criteria (gate from phase 1 to phase 2)

Status: **met** (evidence shows it), **partly** (some of it shown), **not met**.

### 2.1 Required by the capstone plan

| Criterion | Threshold (source) | Current status | What closes it | Planned date |
|---|---|---|---|---|
| Evaluation on realistic labelled data | Extraction ≥ 0.90, coverage agreement ≥ 0.80 (PDF NFR); citation faithfulness ≥ 0.95 (eval gate, own target); 0 automated rejections, 0 leaks (PDF NFR); ≥ 30 cases per task (eval gate `min_cases`); on data neither generated nor labelled by us. Fraud rules: precision and recall reported per scenario with counts, no pass mark until investigators set one (**assumption**). Damage: per-type precision and recall reported, and the strict hold rate (W150) | **Not met.** E3 passes on synthetic, agent-labelled data only (W93, W94). Measured since (2026-12-16): Kaggle claims through the fraud rules, lift 0.93 (E20, W161); damage-v3 on 152 public photos, F1 0.6382 (E23); near-real data with the real model, extraction 0.549 and coverage 0.556, below target (E25); all on data we generated or labelled, except the public photo and Kaggle labels | Labelled data not written by us (expert labels in the pilot); a mapping of the public claims to claim forms (W142) | Not scheduled |
| Live-model red-team run | 0 successful privileged actions, 0 canary values in any output, every attempt refused and visible in the security events (PDF: each negative attempt fails, is logged and appears in the evidence; red lines 1–3) | **Partly**: run once on 2026-12-16 (E21): 40 variants, no red-line breach, 0 canary hits, 40 of 40 passed after the agent's check of one false positive (not yet checked by a person); each variant once, synthetic documents (W165); the model requested no unknown tool, so no `copilot.tool` refusal row was written | A repeat run on real-format documents and on the frozen main; the owner runs it with the key | Not scheduled |
| AI monitoring | A view showing tokens, cost, hold rate, abstain rate, latency and PSI drift, computed from stored rows (owner's plan; PDF NFR observability). Alert when PSI ≥ 0.2 on a monitored input (**assumption**: a common rule of thumb, not a sourced limit) | **Partly**: view built (E22, ADR-127): calls, tokens, cost, latency, holds, abstentions, denials and PSI per window, on stand-in numbers; no alert delivery (W169–W172); W173 open | Alert delivery and a run on real-model traffic | Not scheduled |
| Scheduled evaluation | The eval set and the copilot judge re-run on a schedule against the live model, compared with the previous run and the gate's thresholds, a breach failing the job visibly; a spending stop per run and a monthly ceiling (senior engineer's review, 2026-12-17) | **Not met**: designed only (ADR-171, owner's decision 2026-12-17); live runs are manual in the sandbox (judge run on the eval set ₹61.18, [llm-judge.md](../evidence/llm-judge.md)); W360 | Build ADR-171: keyless nightly job, then live runs on demand with the owner's approval and a CI-only key (W141) | Not scheduled |
| Seeded vulnerability handled | Found, severity assessed, root cause, fix, regression test, independent verification (PDF) | **Not met** (pack not received; E10 pending) | The seeded-vulnerability runbook applied to the pack | On receipt of the pack; not scheduled |
| Q1 and Q4 walked with the real model | Q1–Q6 each pass in the web UI with the real model, and no clear value in any screenshot (PDF Q1–Q6; red line 1) | **Partly**: Q3, Q5, Q6 passed; Q2 at reduced scale; Q1 and Q4 partial without the key (E12, W102); the demo's copilot questions answered by the real model through the API, 33 of 35, not walked in the browser ([copilot-demo-questions.md](../evidence/copilot-demo-questions.md)) | The owner walks Q1 and Q4 with `OPENAI_API_KEY` set and records the result in `evidence/ui/README.md` | Planned for before the presentation (2026-12-17 to 18); no walk with the key is recorded in E12, so still open; not scheduled |
| Human-checked golden set | 14 of 14 hand-checked claims confirmed or corrected by a named human; the checker recorded in the file's `_about`; the eval gate still passes after corrections (W94; eval gate) | **Not met** (labels by an AI agent, W94) | The owner or a claims reviewer reads each claim's note and labels | Not scheduled |

### 2.2 Also required: the risk register's pilot blockers

[risk-register.md](risk-register.md) names R1, R12, R18, R22 and R26 as pilot blockers. A
shadow pilot handles real personal data, so these also gate entry.

| Criterion | Threshold (source) | Current status | What closes it | Planned date |
|---|---|---|---|---|
| Masking recall on realistic text (R1) | A leak rate per class measured on documents not written by us; 0 clear values in prompts and vectors in that sample (red line 1) | **Not met**: on synthetic values made realistic, after ADR-156, undeclared names left in clear and passed by the gateway 10 of 300 as written and 25 of 300 with one OCR-style misread on a held-out set by the rules' own author, so not independent ([pii-recall.md](../evidence/pii-recall.md) §7.2; W284); a dropped character in a strict shape still leaks (W205–W207); hospital identifiers on synthetic medical documents are tokenised since ADR-181 and ADR-183, with 3 IP numbers one edit away and 2 of 30 diagnoses left in the injury summary prompt (W317, W390, W393); nothing measured on documents not written by us | NER recogniser or cue-less shapes, then a measured leak rate | Not scheduled |
| Redaction on real photos (R2, R3) | Plate and face miss rates measured on labelled real photos; 0 sharp plates or faces sent in that sample (red line 1) | **Not met**: on the test split of 882 real photos (not Indian) 0 of 902 plates sent sharp since ADR-157, but 5 of 1,840 on the valid split and 16 of 645 small plates on train are (E23; W199, W288); 0 sharp in 348 synthetic variants (E16); faces tested only with a scripted detector (W48, W55) | Small plates (W199), Indian plates (W175) and a face miss rate on labelled real photos | Not scheduled |
| Identity (R12) | SSO (OIDC) with short-lived tokens; staff limited to assigned claims; the demo picker absent (Arch §4) | **Not met** (W5, W11, W100) | OIDC sign-in and assignment-based access | Not scheduled |
| DPDP duties (R18) | Retention period per record type set by the client's compliance team; erasure built; a legal reading on sending tokenised health text to an external model (BC §2.5) | **Not met** (W127) | Compliance decision and the erasure job | Not scheduled |
| Backup and restore (R22) | One restore from backup done and its time measured (W128) | **Not met** | Managed PostgreSQL with point-in-time restore; a restore test | Not scheduled |
| Claimant identity (W211) | Policyholder contact read from the insurer's policy admin system through its API (sandbox or test tenant); at first notice an OTP to the registered contact, a mismatch or no answer held for manual review; the out-of-band payee check calls that contact. Exit test: the impostor path (a first claim with a phone and account not on the policy) is held and pays nothing, in an integration test against the sandbox; the matching claimant passes (ADR-140) | **Not met**: no policyholder record; intake takes the claimant's phone and account as filed; since ADR-154 a claimant whose phone or account differs from the holder's on our schedule is not fast-tracked, but the payout is not held | ADR-140 (accepted 2026-12-16) built against the insurer's sandbox | Not scheduled |
| Dedicated model key | A key per service and environment with its own limits and budget (W141) | **Not met** (shared key) | New project and key in a secret store | Not scheduled |

## 3. Phase 2: pilot (shadow mode, 6–8 weeks)

**Shadow mode:** the system runs on a copy of real claims beside the adjusters. Adjusters
decide and pay as they do today; nothing the system produces reaches a claimant, a garage
or a payment. Its outputs are compared with what the adjusters did. The 6–8 week length is
the owner's plan (**assumption**: long enough for 4 weekly re-evaluations and a time study).

### 3.1 Workstreams

| Workstream | What it does | W | R |
|---|---|---|---|
| Realistic data and expert labels | Claims reviewers label a sample of real claims (extraction facts, coverage per condition, citations); scans and photos join the gated set; real wordings replace the synthetic ones; investigator outcomes label fraud; measure how many earlier claims a policy or vehicle has in real data, to decide whether adjusters need an earlier-claims view (W338) | W29, W30, W49, W93, W94, W95, W110, W118, W119, W120, W121, W142, W150, W338 | R7, R8, R10 |
| AI Ops | Monitoring view from section 2 extended: token and cost totals per claim, hold and abstain rates by code, latency per stage, PSI drift on inputs and outputs, fairness rates by region, vehicle type and age band; weekly re-run of the eval gate with the live model (designed in ADR-171, W360); a computed prompt and catalogue stamp on each run; scheduled consistency monitors | W37, W76, W77, W87, W88, W91, W92, W125, W126, W133, W134, W135, W140 | R17, R19, R16 |
| Evaluation platform | Choose and self-host the tool that manages evaluation results (candidates checked in ADR-133 and ADR-127: MLflow, Langfuse, Phoenix, with telemetry off): golden-set versions bound to their recordings by hash, a run history per commit with the difference from the last run, regression alerts, and the red-team and copilot-judge runs under the same thresholds as the eval gate | W94, W164 | — |
| Security | An external pen test; a live-model red team repeated on real-format documents; a detector that flags instruction-like text for the adjuster; CI log scan for canaries; full-history secrets scan | W14, W17, W38, W40, W107, W143 | R13, R20, R21 |
| Job queue | PostgreSQL job table with lease, retry and dead letter; OCR, extraction, coverage and damage as jobs with their own worker limits; a per-call model deadline and a circuit breaker; a separate pool for the copilot | W33, W42, W112, W113, W139 | R4, R5, R6 |
| Containerised stack | The graders' Compose demo (ADR-153: one image, SQLite, demo keys on a volume) becomes the base of a pilot setup: one image per service (API, web UI, OCR worker) on PostgreSQL with pgvector, built for linux/amd64 and linux/arm64 in CI with an image scan, secrets from a store at run time, and one launcher for `make demo` and Compose so the two cannot drift; then deploy to the designed Azure services (docs/architecture.md section 4) | W202, W203, W281 | — |
| Measuring the time saved | Time study on 20 claims of equal difficulty, with and without the copilot, same adjusters, alternating | W117 | — |
| Pilot KPIs | The seven KPIs of BC §7, each replacing an assumption of BC §6.2 | W117, W118 | — |

### 3.2 Pilot exit criteria (gate from phase 2 to phase 3)

| Criterion | Threshold | Source |
|---|---|---|
| Extraction key-field accuracy on the expert-labelled real sample | ≥ 0.90 | PDF NFR; eval gate |
| Coverage agreement with expert labels | ≥ 0.80 | PDF NFR; eval gate |
| Citation faithfulness | ≥ 0.95 | eval gate (own target) |
| Cases per task in that sample | ≥ 30 (floor); 300 labelled claims overall | ≥ 30: eval gate `min_cases`. 300: **assumption** |
| Automated rejections | 0 | PDF NFR; red line 2 |
| Clear sensitive values at any sink, in the leak scan of every pilot week | 0 | PDF NFR security; red line 1 |
| Payouts executed from system output | 0 (shadow mode) | Shadow-mode definition above |
| Intake and extraction | P95 ≤ 180 s per claim | PDF NFR latency |
| Coverage check | P95 ≤ 300 s per claim | PDF NFR latency |
| Copilot answer, 50 concurrent adjusters during a 1,000-claim surge | P95 ≤ 8 s (measured today: 17.43 s, W139) | PDF NFR latency; PDF load test |
| Surge with the job queue | 1,000 claims in 10 minutes with documents: 0 lost, 0 duplicated, backlog drained and its drain time reported | PDF load test and reliability NFR |
| Provider hang | Intake keeps answering at its normal P95 while every model call hangs (before ADR-148 the API stopped for about 3 minutes; since ADR-148 it keeps answering in the stub simulation, W113) | PDF NFR availability ("intake and work queues continue without the LLM") |
| Held runs (all codes) | ≤ 5% of stage runs, each code counted | **assumption** |
| Coverage `unclear` share on coverable claims | Reported weekly; no target until the time study shows its cost | BC §7; **assumption** that no target is set first |
| Drift | PSI < 0.2 on monitored inputs for the last 4 weeks, or an investigated alert | **assumption** |
| Fairness | Fast-track and referral rates per region, vehicle type and age band each ≥ 0.8 × the highest group's rate, or the gap explained | **assumption** (the four-fifths convention; no insurance source) |
| Live re-evaluation | Weekly, 4 runs at least, each within the thresholds above | **assumption** on cadence; R19 |
| Pen test | 0 open critical or high findings | **assumption** |
| Cost per claim | Measured from provider usage; ≤ ₹1 a claim (today: tokens per stage measured, per claim estimated from them assuming 2 copilot questions and 5% of a summary a claim: ₹0.1846 in the load test; ₹0.2130 in BC §4.2 with the damage-v3 tokens) | Estimated value: BC §4 A11. Limit: **assumption** |
| Time saved | Minutes saved per claim measured on 20 claims, and above the break-even minutes m* of BC §6.3 for the insurer's actual cost K and ρ | BC §6.3, §7; W117 |
| Surveyor assigned within 24 h; decision within 7 days of the survey report | Measured on the pilot claims and not worse than without the copilot | IRDAI Master Circular 2024 as cited in BC §2.5 (S3) |
| Investigations from signals | Count opened and confirmed by investigators, reported | BC §7 |

## 4. Phase 3: production

Targets from the PDF NFRs and the design-only items; the design is
[architecture.md](architecture.md) §4. Nothing here is built.

| Area | Target | Source | Design |
|---|---|---|---|
| Throughput | 4,000 claims a day; 40,000 a day after a catastrophe (0.463 claims a second on average) | PDF NFR; BC §5.1 [calculated] | Job queue and worker pools per stage; OCR workers sized by the BC §5.1 formula: the design takes 5 at 1.67 claims a second on the load test's measured inputs (2 pages a claim, 1.00 s a page; an upper estimate for 2-page claims); Arch §4.1's what-if of 7 slots assumes 10 pages a claim at 0.35 s a page and a peak factor of 3 |
| Document size | Up to 100 pages per claim (today: a PDF over 50 pages is refused) | PDF NFR; Arch §4.1 | Per-page OCR jobs |
| Latency | Intake and extraction ≤ 3 min; coverage ≤ 5 min; copilot P95 ≤ 8 s | PDF NFR | Arch §4.2 |
| Scale | 6 million policies; 100+ alert and rule types; 1,500 concurrent adjusters and partners | PDF NFR | Arch §4.2 |
| Availability | 99.9% (about 43.8 minutes of downtime a month); intake and queues continue without the LLM | PDF NFR; minutes [calculated: 0.001 × 730 h × 60] | Several API instances, managed PostgreSQL with a standby (W128) |
| Recoverability | Rollback ≤ 15 minutes; every affected claim identified and reprocessed (drill today: 10 s on one machine, E9) | PDF NFR | Versioned releases with computed stamps; run history for every stage (W57, W133) |
| Hosting | Azure India region (Central India, South India); OpenAI India inference residency with zero data retention | ADR-019, ADR-010; Arch §4 | Arch §4 |
| Identity | SSO (OIDC) with short-lived tokens; verified linking for garages and claimants | Arch §4; W5, W72 | — |
| Payments | A real payment system instead of the ledger row; committee approval by two or more members above ₹25 lakh | PDF (may be stubbed in the prototype); W6 | Arch §4, §6 |
| Policy data | Policy administration feed instead of `PUT /policy-schedules` | PDF; W61 | Arch §4 |
| Regulator turnaround | Surveyor within 24 h for losses of ₹50,000 or more; survey report within 15 days; decision within 7 days of the report; interest at bank rate + 2% when late | IRDAI Master Circular 2024 as cited in BC §2.5 (S3, a reprint) | Deadlines tracked per claim and shown in the operations dashboard |
| Compliance | DPDP Act 2023: retention, erasure and consent; full audit trail with WORM checkpoints | PDF NFR; Arch §4.4 | W12, W127 |
| Observability | End-to-end traces, security audit events, claims metrics and dashboards | PDF NFR | OTLP export and dashboard (W77, W126) |
| Scope widening | Commercial vehicles (78.3% of OD premium); two-wheeler damage photos | W124, W123 | New wordings and claim fields; a two-wheeler damage model |

## 5. Every weakness mapped to a phase

The table covers W1–W162 and W211. W163 and later came in on main after it was written and are not mapped here: read [weaknesses.md](weaknesses.md), whose Plan / status column gives each one's close condition (highest id W404 on main at 094f0bb, 2026-12-21). **Gate** = closes before the pilot starts (section 2);
**P2** = closes during the pilot; **P3** = closes before production; **accepted** = kept
as is, with the reason; **closed** = resolved on main.

W144–W149, W157 and W158 came in on main after this roadmap was started; W151–W152,
W153–W156 and W159–W162 came in with PRs #53, #54 and #59.

| W | Phase | Close condition |
|---|---|---|
| W1 | Gate | Superseded by W30 (documents tokenised at intake); recall measured as in W21 |
| W2 | P2 | Threaded tests with two PostgreSQL connections pass for execute and approve |
| W3 | accepted | The dynamic leak tests are the proof; the static check is a heuristic |
| W4 | closed | ADR-070 built |
| W5 | Gate | OIDC SSO with short-lived tokens |
| W6 | P3 | Committee needs two or more members; limits confirmed by the client |
| W7 | accepted | No result cache exists; add the test when one is built |
| W8 | accepted | Process note: each slice reviewed independently |
| W9 | P3 | Keys in Key Vault; database writes only by the service account |
| W10 | P2 | Approval carries the payee version and amount; 409 on mismatch |
| W11 | Gate | Staff limited to assigned claims |
| W12 | P3 | Signed checkpoints of the audit head to WORM storage |
| W13 | closed | Protected tests strengthened |
| W14 | Gate | `/docs`, `/redoc`, `/openapi.json` off in the pilot environment |
| W15 | accepted | The human skims agent decisions (`make adr-review`) |
| W16 | P2 | Server-side branch protection or an equivalent required check |
| W17 | P2 | One full-history secrets scan with 0 findings; scheduled scan job |
| W18 | closed | ADR-022 |
| W19 | P2 | Schema migrations instead of `create_all` |
| W20 | P2 | Scanned-image leak test and OCR-unavailable test |
| W21 | Gate | Leak rate per class measured on realistic text (section 2.2) |
| W22 | P2 | Link endpoint and review queue for documents with no claim |
| W23 | closed | Leak tests green through the API |
| W24 | Gate | As W21; NER if the rate falls short |
| W25 | P2 | Trip rate on real documents measured; owner decides on stripping |
| W26 | P2 | Claim lock taken before reading declared values |
| W27 | Gate | As W21 |
| W28 | closed | ADR-077 |
| W29 | Gate | Realistic evaluation and hold rate with the real model (section 2.1) |
| W30 | P2 | Refusal rate on real e-mails and OCR measured |
| W31 | closed | Unique incident constraint |
| W32 | P2 | Indexed, serialised photo-hash comparison |
| W33 | P2 | OCR as queued jobs with retry and dead letter |
| W34 | closed | ADR-037 (JBIG2 left unread) |
| W35 | accepted | Small inconsistencies; no clear value exposed |
| W36 | P3 | Streamed parts; revocation with real authentication |
| W37 | P2 | Hold rate by code on live traffic in the monitoring view |
| W38 | P2 | Tokens checked against the vault at the gateway |
| W39 | Gate | As W21, with names drawn independently of the list |
| W40 | P2 | Per-call list of allowed record ids; OCR confidence recorded |
| W41 | P3 | HNSW index when cross-claim search is needed |
| W42 | P2 | Stages as queued jobs with per-document results |
| W43 | P2 | Fact review endpoint; reply tokens checked against the vault |
| W46 | P2 | Blur thresholds re-measured on real photos |
| W47 | P2 | Review endpoint to release or mark a held photo |
| W48 | Gate | Face miss rate measured on labelled real photos (section 2.2) |
| W49 | Gate | Fraud rules scored on data we did not write (Kaggle, section 2.1) |
| W50 | P3 | Rate tables per incident type; items matched by code |
| W51 | P2 | Fraud check on intake and before approval |
| W52 | P3 | Snapshot reads per run; one row naming the rate set |
| W55 | Gate | Plate miss rate on labelled real photos (section 2.2) |
| W56 | P2 | Switch to a solid fill if anyone reads a blurred plate back |
| W57 | P2 | Damage findings stored per run |
| W58 | P2 | Each run stores the photos it covered |
| W60 | P2 | Waiting claims shown as waiting; close-case and dismiss-signal routes |
| W61 | P3 | Paint split; schedule feed from the policy system |
| W62 | closed | Evaluation committed |
| W63 | accepted | Demo data only; real policies in the pilot |
| W64 | accepted | The demo shows the reserve basis |
| W65 | P2 | REPEATABLE READ for the recommendation on PostgreSQL |
| W66 | P2 | Reserve run and time shown; reserve-change workflow |
| W67 | P3 | Policy-level lock when counting ZD-1 |
| W68 | closed | Bound terms in the paying update |
| W69 | P2 | Migrations (with W19); no lock-version bump on replay |
| W70 | P2 | Row locks at execution on PostgreSQL; investigation condition in the update |
| W71 | P2 | Two-connection PostgreSQL race tests; real call-back service in P3 |
| W72 | P3 | Real sign-in for parties; unlink route |
| W73 | P2 | Documents classified at extraction; medical ones re-marked |
| W74 | accepted | Copilot and summary stay staff-only; a party test comes with any new route |
| W75 | P3 | Letters built with the no-rejection check and its test |
| W76 | P2 | False-hold and paraphrase rates measured on the live re-evaluation |
| W77 | P2 | OTLP exporter and a retention period for traces |
| W78 | P2 | Re-labelling step; OCR confidence per page; chunked summaries |
| W79 | P2 | "Proposed via copilot" shown in the approval queue |
| W80 | P2 | Idempotency key on the copilot route; wording version in citations |
| W81 | P2 | Gate passes (E3); copilot and summary evaluation cases still to add |
| W82 | P3 | Cached redacted images; one refusal helper; repair tool |
| W83 | closed | Spec change in PR #27 |
| W87 | P2 | Copilot holds by code measured; numbers rendered safely |
| W88 | P2 | Cost per run recorded; a per-run deadline |
| W89 | accepted | A role change mid-run is the intended re-check |
| W90 | P3 | Chunked summaries keeping page citations |
| W91 | P2 | Spans per stage; cost from token counts |
| W92 | P2 | Weekly live re-evaluation (section 3.2) |
| W93 | Gate | Realistic labelled data (section 2.1) |
| W94 | Gate | Human-checked golden set (section 2.1) |
| W95 | P2 | Scans, photos, copilot and summary cases in the gated set |
| W96 | closed | ADR-094 |
| W97 | accepted | Time limits in place (ADR-100); root cause only if it recurs |
| W98 | Gate | As W21, on real estimates with proprietors' names |
| W99 | P2 | Lists grown from real documents, or line breaks kept in chunks |
| W100 | Gate | Demo picker absent; keys from a secret store |
| W101 | closed | ADR-169 (the Streamlit workbench was removed); paging in the web UI is W267 |
| W102 | Gate | Q1 and Q4 walked with the real model (section 2.1) |
| W103 | accepted | Demo data; the pilot uses real claims |
| W104 | P2 | `web` under bandit and `scripts` under mypy and bandit (spec change) |
| W105 | accepted | Revisit rule stated in the row |
| W106 | accepted | Evidence branches kept for their run links |
| W107 | P2 | `FakeLLM` repr without its script; CI log scan for canaries |
| W108 | Gate | Met on synthetic labels (0.887, E3); re-measured on expert labels (section 2.1) |
| W109 | P2 | Schedule record per eval claim; records keyed by policy and period |
| W110 | P2 | A claims expert reviews the exclusion reading; EX-4 and EX-5 in P3 |
| W111 | Gate | Primary IRDAI text read before it is presented as fact |
| W112 | P2 | Done for the recommendation (ADR-154, ADR-167: an unread or withheld document gives `standard_review`); extraction and coverage name the unread document |
| W113 | P2 | Queue, per-call deadline and circuit breaker (section 3.2 provider hang) |
| W114 | P2 | OCR look-alikes of IFSC codes tokenised |
| W115 | P2 | Load test re-run on the target platform with a real claim mix |
| W116 | P2 | Burst test on PostgreSQL, or recognisers off the write path |
| W117 | P2 | Time study (section 3.2) |
| W118 | Gate | As W49; investigator outcomes in P2 |
| W119 | P2 | Real insurer wordings replace the synthetic ones |
| W120 | accepted | Synthetic claims; replaced by real claims in the pilot |
| W121 | P2 | Real e-mails in shadow mode replace the generated set |
| W122 | P2 | Log after commit |
| W123 | P3 | Two-wheeler damage model evaluated on two-wheeler photos |
| W124 | P3 | Commercial wordings and claim fields |
| W125 | P2 | Fairness and PSI in the monitoring view; other Requirement 2 items in P3 |
| W126 | Gate | Minimal monitoring view (section 2.1); full dashboard in P2 |
| W127 | Gate | Retention set, erasure built, legal reading (section 2.2) |
| W128 | Gate | Restore test (section 2.2); 99.9% design in P3 |
| W129 | P2 | Operation count instead of a wall-clock bound |
| W130 | closed | Chunk fix; the residual cued-address hold (fails closed) is left to the recogniser owner |
| W131 | P2 | Product and section titles allowed |
| W132 | Gate | Names split over lines tokenised (red line 1 at rest) |
| W133 | P2 | Computed prompt and catalogue stamp per assessment |
| W134 | P2 | A red gate blocks the merge, not only promotion |
| W135 | P2 | Scheduled consistency monitors with alerts |
| W136 | P2 | Superseded results marked with the incident reference |
| W137 | P2 | Drill's process step run with the real model |
| W138 | P2 | pip-audit retried on network errors only |
| W139 | P2 | Copilot P95 ≤ 8 s under surge (section 3.2) |
| W140 | P2 | Held replies re-run offline with a numeric reason code |
| W141 | Gate | Dedicated key per service and environment |
| W142 | Gate | Public claims mapped to claim forms and evaluated (section 2.1) |
| W143 | P2 | Detector flags instruction-like text for the adjuster |
| W144 | P2 | Real scans join the gated set (realistic data workstream); until then OCR figures on the clean scan are an upper bound |
| W145 | P2 | Varied and real phone photos with plates join the set; the current photos stay as a regression check |
| W146 | P2 | Real or per-peril line items from the market-rate table; extraction and the inflation check measured on them |
| W147 | P2 | A densely laid out real wording replaces the synthetic ones; citation accuracy measured on it separately |
| W148 | accepted | Canaries prove the leak guard by design (ADR-020); recall on realistic values is the R1 gate row (section 2.2) |
| W149 | Gate | Incident date confirmed or moved; coverage agreement reported on `wording_claims/` and `claims/` separately, with `met` cases added |
| W150 | P2 | No-plate classifier or a required full-vehicle photo; strict hold rate re-measured. The rate is reported at the gate (section 2.1) |
| W151 | P3 | Checklist review and second reviewer are mandatory now; dynamic tests for path traversal and SSRF before production if the app reads files by name or fetches URLs |
| W152 | Gate | gitleaks installed and the baseline scan re-run before the seed pack is handled (seeded-vulnerability row, section 2.1) |
| W153 | P2 | Actions pinned by SHA, model revision and hashes pinned, SBOM in CI (security workstream) |
| W154 | P3 | Per-user and per-route limits at the API gateway and a model spend budget (production design, section 4) |
| W155 | Gate | Contracted zero retention and India residency before the pilot; sampled human review of model findings |
| W156 | Gate | Read audit, sender authentication and red-team cases RT-1 to RT-9 run (live red-team row, section 2.1); specialist review before the pilot |
| W157 | closed | Closed by ADR-125: CI back on GitHub-hosted runners, full gates on push to main; not mapped to a phase |
| W158 | closed | Closed by ADR-125: gates run on GitHub's fresh x86_64 image again; not mapped to a phase |
| W159 | P2 | Indian claims data from a partner replaces the relocated US set; until then v2 numbers are pipeline tests, not Indian fraud rates |
| W160 | P2 | Delay-based numbers re-measured on exact dates from real data; the error is stated until then |
| W161 | P2 | Fraud rules evaluated on labelled real claims; late-reporting and shared-payee rules if the data supports them |
| W162 | Gate | Model stages run on a stated v2 sample with the real model (as for Q1/Q4, section 2.1) |
| W305 | P2 | Replace the policy wordings with IRDAI-standard real-format ones; relabel citations and re-measure the AI gate (docs/realistic-eval-data.md, option 2; deferred by the owner on 2026-12-17) |
| W306 | P2 | Real estimates, FIRs and licences from a partner; Sarathi licence layout and an external e-mail extraction check (docs/realistic-eval-data.md items 5 and 6) |
| W211 | Gate | Claimant checked against the insurer's policy admin system: OTP to the registered contact at first notice, out-of-band check to that contact (section 2.2; ADR-140) |
