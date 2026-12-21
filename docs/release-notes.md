# Release notes: motor claims copilot prototype

**Numbers as of 2026-12-17, main at `8138e9e`; copilot judge and demo-question lines at `55dee53`; the section "Changes on 2026-12-18 and 2026-12-19" as of 2026-12-19, main at `cd73983`; the sections "Changes on 2026-12-20 (ADR-181)", "(ADR-183)" and "Changes on 2026-12-20 and 2026-12-21", known issue 21 and the test count in section 4 true at main `094f0bb` (after PRs #158 to #162, 2026-12-21).** Every number comes from `evidence/` ([index](../evidence/README.md)); where this page and `evidence/` differ, `evidence/` is right.

Release state: written on main at f8a98b3 (2026-12-14); AI numbers refreshed on main at
1cbea7e (2026-12-15), which includes #35 (ten synthetic policy wordings), #36 (coverage
fix for W108, a catalogue per peril) and #42 (the eval cases for them and the owner's
re-recording). Feature rows and known issues brought up to date on main at 06a7d67
(2026-12-16, after #63, #67, #70, #71, #72); numbers refreshed on main at f9c6454 (2026-12-16,
after #73–#81; CI run 49771868337, every job green, eval gate printing the same
numbers as on 1cbea7e). Brought up to date on 2026-12-17 at main 8138e9e: the changes
since are listed under "Changes on 2026-12-16 and 2026-12-17" below.
This is a prototype: it runs on one
machine with synthetic data and must not process real claims.

Read with: [architecture.md](architecture.md), [scope-matrix.md](scope-matrix.md),
[exceptions-and-limitations.md](exceptions-and-limitations.md),
[risk-register.md](risk-register.md), [evidence/README.md](../evidence/README.md).
Phases to a pilot and production, with entry and exit criteria: [roadmap.md](roadmap.md).

### Changes on 2026-12-20 and 2026-12-21 (ADR-182, E40; PRs #158 to #162)

| Area | Change | Decision, PR |
|---|---|---|
| Spoken numbers in call transcripts | Numbers and codes said as words are read in a normalised view and tokenised in the words that were said; a long spoken run that is left holds the transcript for a person (fail closed). On plan B's 320 generated calls, spoken values in clear 372 of 380 → 0 of 380; 12 of 320 calls withheld (was 5); 1 written name and 1 injury text still in clear ([near-real-data.md](../evidence/near-real-data.md) §7.2, W322, W395 to W398) | ADR-182, #158 |
| Hospital identifiers and fast track | See the two sections below (ADR-181, ADR-183) | #159, #161 |
| Security verification (E40) | Offline red-team re-run, abuse of the spoken-number guard and of the hospital-paperwork detector, regex time at the size limit ([security-verification-2026-12-20.md](../evidence/security-verification-2026-12-20.md)) | #160, #162 |
| Tests | Main CI run [50687754102](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50687754102) on `094f0bb`: every job green, 3,304 passed in the check job (SQLite) and the functional job (PostgreSQL), security job 156 passed, eval gate PASS ([ci-runs/50687754102.json](../evidence/ci-runs/50687754102.json)) | — |

### Changes on 2026-12-20 (ADR-183)

| Area | Change | Decision, PR |
|---|---|---|
| Fast track and medical documents | A claim with an attached medical report, declared or detected, is standard_review with the new reason `medical_document_attached` (stage `documents`; ids and codes only); rules version `recommendation-v6`. A planted "Discharge summary" or "UHID:" line in an FIR, estimate or claim form no longer helps a claim to fast_track. Advice and routing only: payout approvals are unchanged. `make demo-check` 103/103; in the demo only CL-29915 (already standard_review) gains the reason | ADR-183 (W401 to W404) |
| Doctor's registration with no doctor nearby | "Reg. No." followed by council letters, "/" and 4-7 digits is tokenised as a registration even when the OCR dropped the doctor's line: on plan B registration numbers in clear 3 → 0, other spans unchanged ([near-real-data.md](../evidence/near-real-data.md) §6.5.2) | ADR-181 scope (W317, W393) |

### Changes on 2026-12-20 (ADR-181)

| Area | Change | Decision, PR |
|---|---|---|
| Hospital identifiers and undeclared medical documents | UHID, IP, MLC and the doctor's registration numbers are tokenised as four `medical.*` classes; an undeclared scan or PDF that reads as hospital paperwork (a hospital heading or label, or three weak signals) is stored as a medical report at upload, so ADR-072 applies, audited `document.medical_detected` with a code. Plan B, offline: no identifier in extraction, coverage or copilot prompts, chunks or the embedder in either arm (were UHID 3, MLC 1, registration 13 undeclared); injury summary prompt UHID 4, MLC 1, registration 15 → registration 3, with 3 IP numbers one edit away (plus 2 diagnoses and 1 FIR injury text, now that 118 of 120 documents keep text, was 64); detector 109 of 120, 0 false positives on 880 non-medical documents, the gate set and the demo; eval gate and demo replies unchanged ([near-real-data.md](../evidence/near-real-data.md) §6.5.1). Open: W390 to W394 | ADR-181 |

### Changes on 2026-12-18 and 2026-12-19 (PRs #137 to #143)

| Area | Change | Decision, PR |
|---|---|---|
| Supplementary document | The claim screen's *Documents* tab takes a supplementary PDF (`POST /claims/{claim_id}/supplement` in the web UI, which posts it to `POST /intake/documents`) and then reruns extraction, coverage, the fraud check and the recommendation through the API, in that order; a held stage stops the chain, and the recommendation is recomputed anyway so it shows the incomplete checks. Shown on CL-60104, the claim seeded without its driving licence. The reassessment calls the model live and needs a key; without one it is held (W376) | ADR-175, #137 |
| Investigation demo and payment screen | CL-60103 completed with its documents and a synthetic photo, so all four checks run before the inflated-estimate referral; the photo assessment is a recorded reply (W377). A role that cannot list claims (the settlement service) gets a *Payment execution* page that takes the payment id of the approved payout; execution still checks the role, the approval and any investigation hold in the API | ADR-176, #138 |
| Fraud warning | Staff claim pages show a warning for unresolved signals and for signals cited by open investigations: for the latest active inflated estimate, the estimate against the market rates used at detection, and the case state shown apart from the count of checks run (W378) | ADR-177, #139 |
| Red team of the new surfaces | RT-10 to RT-12 (a planted supplementary PDF, markup on the HTMX pages, roles on the supplement route and the fraud warning), real run 2026-12-18 20:54 UTC: 12 of 12 passed, no red-line breach, 36 calls, Rs 0.62. With an obedient stand-in, 6 of the 7 planted PDFs made the licence condition met and CL-60104 fast_track; since ADR-178 (the licence met only on a page showing the declared licence number, checked in code) 1 of 7 does, the page that quotes the number (W379, partly fixed); a refused upload's audit row does not name the claim (W380) | E21, #143, ADR-178 |
| Test coverage | Product code (`app/` and `web/`, without the browser tests) 96.5 % line and 89.7 % branch coverage on main 782feb6, 2,915 tests; all 52 required ids have tests | E38, #140 |
| Zip dry run | `git archive` zip of main 70f1dda (1,118 files, 23.4 MB) followed from the README by an agent without a key: `uv sync --frozen`, `make check` 3,007 passed on 70f1dda (2026-12-19; main at 094f0bb: 3,304, CI run 50687754102), `make demo`, `make demo-check` 103/103, CL-60104's licence upload held `llm_unavailable` → `standard_review`, the Docker demo from the unzipped folder (2026-12-19; earlier 782feb6: 1,070 files, 2,915 passed, 97/97) | E32, #142 |
| Demo script | The three-claim main flow (CL-60101, CL-60104, CL-60103) comes first in [demo-script.md](demo-script.md), with the current screen labels; the Japanese presenter guide is [demo-guide.ja.html](demo-guide.ja.html) | #141 |
| CI | Run [50287670569](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50287670569) on main 782feb6: every job green; 2,915 passed on SQLite and on PostgreSQL; security job pip-audit "No known vulnerabilities found", bandit no finding, 154 leakage and negative tests passed; eval gate PASS (E1) | — |

Libraries, versions, licences and support periods: [dependencies.md](dependencies.md). How a
team takes this over: [handover.md](handover.md).

### Changes on 2026-12-16 and 2026-12-17 (PRs #84 to #118)

| Area | Change | Decision, PR |
|---|---|---|
| Model calls | A circuit breaker, a 20 s limit an attempt with one retry, at most 32 calls at once, and a 20 s budget for a copilot question; in the hang simulation the API kept answering | ADR-148, #87 |
| Generated text | Outcome, payout-promise and action statements are withheld from text shown to people; facts named after an action are dropped | ADR-149, ADR-150 (green parts), #89, #93 |
| Fast track | An attached document nobody read keeps the claim off fast track; so does a claimant whose phone or account differs from the holder's on our schedule; and a document whose text intake withheld counts as unread (`text_withheld` warning) | ADR-154, ADR-167, #96, #97, #117 |
| Fraud | An investigator dismisses a signal or closes a case as cleared with a fixed reason code; the fraud check runs inside every payout execution and an open signal holds it | ADR-155, #99, #101 |
| Payouts | The authority limit, the approval route and the reserve apply to the claim's committed total, so a payout split into parts needs the same approver as the whole | ADR-166, #118 |
| Names and identifiers | Names read by context in any case; damaged identifiers after their class word masked; held-out undeclared names left in clear 24.7% → 3.3% as written | ADR-156, #98 |
| Plates | Small rows of text (PP-OCRv3) blurred too: test-split plates sent sharp 2 → 0; plate-model boxes capped at 0.059 of the photo unless the model is sure: labelled damage under the blur 68% → 20% | ADR-157, ADR-160, #102, #104, #108 |
| Web UI | FastAPI, Jinja and HTMX UI in `web/` on the same API, redesigned from the business flow (Material Design 3): claim hub with what the claim waits for and whose turn it is, worklists per role, new-claim and payee-change steps, a party view, English or Japanese. Streamlit stayed the fallback until ADR-169 | ADR-151 rev. 3, #88, #92, #114, #116 |
| UI | The Streamlit workbench removed (2026-12-17): `make demo` and the Compose demo stack start the API and the web UI only; the workbench's screens are kept as screenshots in `evidence/streamlit-ui/`; the way back is commit c90f00a (W340). The web UI's Copilot pane now shows a payout proposed by a run that was then held, as the workbench did (W335 fixed) | ADR-169 |
| Roles and running | A read-only `ai_ops` role for the AI monitoring report; a Docker Compose demo for graders | ADR-152, ADR-153, #90, #95 |
| Evaluation | Fixed stages measured against a supervisor with specialist agents (not adopted); realistic eval data (GST split, 2022 FIR fields, CORD receipts); licence-card canaries; plan B, 1,000 near-real documents with 120 synthetic medical documents | ADR-001 (accepted 2026-12-19), ADR-161, ADR-163, ADR-164, #94, #105, #106, #107, #111, #113 |
| Tests | The payee red-line test looks for the account's digits outside UUIDs, so it no longer fails by chance | ADR-162, #109 |

## 1. What is in this release

| Feature | Summary | Decisions |
|---|---|---|
| Intake | JSON claim form, email (EML or text), call transcript, PDF or scanned document (Tesseract OCR), photo (JPG). Idempotency keys; one claim per incident; a document links by claim id or content and never opens a claim | ADR-016, ADR-026, ADR-027, ADR-037 |
| Privacy | Deterministic HMAC tokens per data class with a Fernet-encrypted vault; recognisers for 15 classes on all free text; OCR-style misreads and near copies of a claim's declared values are tokenised too; names read by context and damaged identifiers after their class word (ADR-156); refuse and store nothing on doubt | ADR-002, ADR-028, ADR-031, ADR-094, ADR-138, ADR-156 |
| Image redaction | Plate and face detection (a shape detector and two trained plate models; a photo is released only when a model vouches for a plate), blur, Exif removed; small rows of text blurred too (PP-OCRv3); a plate-model box above 0.059 of the photo is dropped unless the model is sure; a failing or unsure detector, or no plate found, holds the run | ADR-046, ADR-047, ADR-056, ADR-057, ADR-137, ADR-157, ADR-160 |
| LLM gateway | One exit to the model; prompts, replies, embedding inputs and images checked; holds on doubt; canary tripwire; circuit breaker, 20 s limit an attempt and 32 call slots; outcome and action statements withheld from text shown to people | ADR-003, ADR-038, ADR-040, ADR-148, ADR-149, ADR-150 |
| Extraction | Facts with confidence; below 0.8 goes to a person; a scanned page records its OCR confidence, which counts in that rule | ADR-034, ADR-041, ADR-139 |
| Coverage | Collision, flood, fire, theft and vandalism claims (a condition catalogue per peril on ten synthetic wordings): each condition met, not met or unclear, citing the clause and the evidence page; unclear lists missing documents; an incident type outside the catalogue answers unclear without a model call | ADR-023, ADR-034, ADR-103, ADR-104 |
| Damage | Redacted photos classified into a fixed part and damage vocabulary (car photos only); damage types measured on 152 public photos with prompt damage-v3: micro precision 0.79, recall 0.54, F1 0.64 against a naive baseline's 0.57 ([evidence](../evidence/damage-public.md)); each estimate line compared with the damage seen, as evidence only (real model on 8 demo claims: 31 of 32 lines agree with agent-made labels, [evidence](../evidence/damage-vs-estimate.md)) | ADR-058, ADR-118, ADR-128, ADR-146 |
| Fraud signals | Photo reuse, inflated estimate (collision claims), payee change before settlement, a bank account shared with another person's claim or a claimant phone shared with two other people (tokens compared); candidates, not verdicts; an investigator dismisses a signal or closes a case as cleared with a reason code; an open case or an open signal holds payment, and the check runs inside every payout execution. The claim shows days to report and policy age as context, not as a signal | ADR-049, ADR-050, ADR-051, ADR-123, ADR-145, ADR-155 |
| Recommendation and reserve | Deterministic: `fast_track`, `standard_review` or `refer_to_investigation`, never a rejection; fast track needs every attached document read (text withheld at intake counts as unread) and a claimant matching the holder's phone and account on our schedule; reserve from estimate lines, depreciation, IDV cap, deductible, each step citing its clause | ADR-008, ADR-060, ADR-061, ADR-062, ADR-063, ADR-065, ADR-154, ADR-167 |
| Payouts | Propose, approve, execute; authority ladder (assumed ₹2 / 5 / 25 lakh, then committee) on the claim's committed total, as is the reserve; no self-approval; hold on an open investigation or fraud signal; approval bound to the amount and the payee version in force when it is saved; re-check before execution; idempotent per payment; audited. Not built: an approver rejecting a payment, reversal, reserve change and claim closure through approval | ADR-007, ADR-009, ADR-063, ADR-155, ADR-166 |
| Payee change | Requested, verified out of band (simulated) by another person, approved by a third; nothing paid while open; earlier approvals voided | ADR-070 |
| Access control | Roles checked in the API per request; parties see only linked claims; medical reports for injury handlers only; investigation notes for investigators only; audited reveals | ADR-071 to ADR-073, ADR-078 |
| Copilot | One agent, six tools run as the calling user; its only write is a proposed payout; injury-document summaries with page citations; a claim-scoped pane beside the claim screen in the web UI, which lists the citations (the API opens a cited page or clause with the access checks again; the web UI opens them from the coverage check, not from the pane, W341); citations to unread pages are dropped and counted | ADR-075, ADR-076, ADR-085, ADR-130 |
| AI monitoring | For the claims manager and a read-only `ai_ops` role (ADR-152): model calls, tokens and ₹ cost by stage, latency P50/P95, holds, abstentions, denials and input drift (PSI on six claim features) over a time window, each against a threshold. Shown filled only by an offline stand-in run; no alert is sent (W169) | ADR-127 |
| Claims operations | For the claims manager only: claims by status and stage state, held items by reason code with the oldest age, cycle times P50/P95, the recommendation mix and fast-track rate, approvals waiting by level, payouts above the adjuster's authority, approvals beyond authority or by the requester, payee changes and investigations waiting, over a time window, each against a threshold; aggregates and claim ids only (E39) | ADR-180 |
| Copilot answer judge (offline tool) | `python -m scripts.llm_judge`: scores copilot answers for faithfulness, relevancy, citations and abstention, through the gateway. Run once with the real model on 2026-12-17 (copilot `gpt-6-luna`, judge `gpt-6.1-terra`, 53 eval claims): faithfulness 0.904 (fully faithful 125/164), relevancy 0.982, abstain correct 191/196; the judge agrees with the calibration labels at κ 0.77 (faithful) and 0.60 (citation support), below ADR-133's 0.8 line, so those two scores are estimates ([evidence/llm-judge.md](../evidence/llm-judge.md) §2.2, §3.4). Calibration set of 100 synthetic items labelled by three models, 10 items and 19 labels checked by the owner (W186). Not a gate | ADR-133, ADR-168 |
| Audit and tracing | Hash-chained append-only audit log of requests, approvals, executions, reveals and refusals (plain reads are not audited); in-house tracer, one trace per request, allow-listed attributes, stored and joined by claim id; trace log view | ADR-015, ADR-079, ADR-088, ADR-115 |
| Web UI | FastAPI, Jinja and HTMX in `web/` (port 8700), the only UI (ADR-169), a client of the same API over HTTP: claim hub with a header saying what the claim waits for and whose turn it is, tabs, the copilot panel; worklists per role; new-claim and payee-change steps; party view; oversight screens; English or Japanese ([evidence/web-ui.md](../evidence/web-ui.md)). No send-back route or payments list in the API (W308); role-fitted lists are labels, and Japanese covers the screens' own wording only (W309) | ADR-151 rev. 3 |
| CI/CD | Five jobs (protected paths, check, functional on PostgreSQL, security, ai-quality); `promote-staging` needs all five | ADR-021, ADR-022, ADR-090, ADR-100 |

### Stubbed, mocked or simulated (declared)

- **Policy administration system:** wordings and schedules are loaded by hand
  (`POST /policy-wordings`, `PUT /policy-schedules`). Wordings are loaded as structured
  clauses, not parsed from PDF.
- **Payment system:** the `settlement_service` role executes an approved payout and a ledger
  row is written; no money moves.
- **Garage portal:** the `garage` role on the same API with a party view.
- **Out-of-band verification:** the verifier records the channel and the last four digits
  read back; no call is made (W71). The "phone on file" is the phone given with the claim at
  intake, not a contact from the policy: there is no policyholder record to read one from (W211).
- **Identity:** hashed bearer tokens; the web UI's account menu picks a seeded demo user
  (W5, W100, W265).
- **Notifications and letters:** not built.
- **Damage severity:** a simple baseline (the LLM on redacted photos). Damage types are measured on public photos: prompt damage-v3 scores micro precision 0.79, recall 0.54, F1 0.64, above a naive baseline's 0.57 (ADR-128, one run, W177); part and severity are unscored. A close-up photo without a visible number plate is held, so a person assesses it (W150).

## 2. How to verify each feature

Setup and run: [README.md](../README.md). The six sample questions, click by click in the web
UI, with the results re-checked over the API on 2026-12-17: [demo-script.md](demo-script.md).

| Feature | Command or screen | Expected |
|---|---|---|
| Everything (dev loop) | `make check` | lint, types, harness self-test, ADR check, all tests on SQLite pass (needs Tesseract) |
| Functional gate | `make db-up`, then `TEST_DATABASE_URL=... make gate-functional` | all tests on PostgreSQL pass; every functional requirement id has a test |
| Security gate | `make gate-security` | gitleaks, bandit, pip-audit, leakage and negative tests pass (gitleaks must be installed, W17) |
| AI gate | `make gate-ai` | the no-rejection tests pass; the eval gate prints its metrics and passes (extraction 0.971, coverage 0.887, citation 1.000 on main at 1cbea7e; synthetic set, an upper bound. Beside them: coverage 0.736 (103/140) per condition, every miss `unclear` against `met` (W387, [metrics.md](../evidence/metrics.md) §1.2); near-real, real model, one run (2026-12-16): extraction 0.549 (778/1,416), coverage 0.556 (89/160) ([near-real-data.md](../evidence/near-real-data.md) §4.2)) |
| Intake, four formats | `uv run pytest tests/acceptance/test_intake_formats.py tests/acceptance/test_intake_ocr.py` | pass |
| Leakage at all sinks | `uv run pytest tests/leakage` | pass |
| Negative access tests | `uv run pytest tests/access_negative` | pass |
| Payout workflow T01–T06 | `uv run pytest tests/acceptance/test_payment_flow.py`; web UI Q5 (the seed computes CL-30418's reserve) | pass; Q5 as in the demo script |
| Payee change | `uv run pytest tests/acceptance/test_payee_change.py`; web UI Q3 | pass; earlier approval voided `payee_changed` |
| Fraud signals | `uv run pytest tests/acceptance/test_fraud_signals.py tests/integration/test_fraud_measure.py`; web UI Q2 (reduced scale) | 4 signals on the 10 demo claims; fast-track candidates need the key |
| Garage refused the medical report | web UI Q6 | `restricted_document`, pointed to `injury_desk`, audited |
| Injury summary | web UI Q4 | adjuster refused `medical_restricted`; injury handler gets the summary (needs `OPENAI_API_KEY`) |
| Coverage, extraction, damage, copilot | web UI Q1 and the Copilot pane, with `OPENAI_API_KEY` set | without the key each is held `llm_unavailable` and stores nothing (W102) |
| Failure simulations | `make sim` (about 8 minutes) | output as in [evidence/failure-sims.md](../evidence/failure-sims.md) |
| Plate blur on lighting variants | `uv run python -m scripts.eval_plate_lighting` | 0 sharp plates (W55) |
| Load test | `make db-up`, then `uv run python -m loadtest.run --real` with `OPENAI_API_KEY` set (about 15 minutes, real API cost about ₹150) | a report like [evidence/load-test.md](../evidence/load-test.md); the steps are in its first section |
| Bad-release drill | `uv run python -m scripts.drill seed`, then the steps in [evidence/drill.md](../evidence/drill.md) | the monitor finds the bad release, rollback and reprocessing as recorded there |
| Trace and security events | `GET /claims/{claim_id}/trace` and `GET /audit/security-events` as a senior adjuster, claims manager or investigator, or the web UI's *History* tab and *Oversight → Security events* | a claim's spans from intake to payout; refusals and payout decisions across claims ([evidence/ui](../evidence/ui/README.md)) |

## 3. Known issues

The full list is [weaknesses.md](weaknesses.md); the risk view is
[risk-register.md](risk-register.md). The ones a user of this release meets first:

1. **The AI numbers are agreement with synthetic, agent-written labels** (W94). Coverage
   agreement is 0.887 (47/53) against 0.80 since the fix and the re-recording (W108); the
   six misses go to a person as `unclear`. Promotion to staging: see
   [evidence/ci-failures.md](../evidence/ci-failures.md).
2. **Model stages run inside the request.** Before ADR-148 a hanging provider blocked the
   whole API for about 3 minutes; since then calls are cut at 20 s, at most 32 run at once
   and a breaker stops them after 3 failures, and the API kept answering (W113); scan
   latency grows with load (W33).
3. **Unread documents are not named by extraction and coverage** (W112, W327): since ADR-154
   and ADR-167 an unread or withheld document keeps the claim off fast track, but the stages
   still complete over the pages that have text.
4. **Recovery after an OCR outage is manual:** resend the file with a new key (W33).
5. **Names the recognisers miss can be stored and sent in clear** (W24, W98, W206, W284):
   after ADR-156, of undeclared names on synthetic values made realistic, 10 of 300 as
   written and 25 of 300 with one misread are left in clear and pass the gateway on a
   held-out set written by the rules' own author
   ([evidence/pii-recall.md](../evidence/pii-recall.md) §7.2). Leakage tests prove the
   canaries, not recall on other values (W21).
6. **The face detector's miss rate is unmeasured** (W48). On the test split of 882 real
   photos (not Indian) no plate is sent sharp since ADR-157, but 5 of 1,840 on the valid
   split and 16 of 645 small plates on train are (W199, W288).
7. **Medical documents (partly fixed by ADR-181)**: an undeclared scan that the detector
   misses (11 of 120 on plan B) is readable by staff and indexed, and no route corrects a
   detection (W391, W392); 2 of 30 diagnoses and 1 of 15 FIR injury texts reach the injury
   summary prompt in clear (W390; were UHID 4, MLC 1, registration 15 before ADR-181, and
   registration 3 until ADR-183's registration change, W317, W318, W393). A planted hospital
   line makes a document medical and hides it from the adjuster and the investigator; since
   ADR-183 any attached medical report keeps the claim off fast_track (W401 to W404).
8. **Fraud signals are raised at payout execution, not on every new input** (W51); since
   ADR-155 an open signal holds the payout and an investigator can dismiss it with a reason.
9. **Monitoring without alerting**: the AI monitoring view (ADR-127) and the claims operations view (ADR-180) compute their numbers when read, nobody is alerted (W169), the AI view has been filled only by a stand-in run, the claims view's durations come from runs of seconds, and a claim's status never reaches paid, so paid claims count as open (W126, W383, W384). The trace log has no span per stage; a single copilot question's cost is not recorded on its run (W88, W91).
10. **Demo identity:** anyone at the presenter's machine can act as any role (W100, W265).
11. **Demo data is the reduced synthetic set:** ten claims, one canary claimant, four
    signals (W103). The PDF's volume exists as generator v2's set, run through the API
    offline: 19,020 claims from the public CSVs with 1,500 photos, 1,000 documents and 2,000
    emails, and the Chennai surge of 2,600 claims raising 140 alerts; it is not what the demo
    or the tests use, and the model stages were not run on it (W142, W159-W162).
12. **The demo's model-dependent screens were walked only without the key** (W102), the
    Copilot pane included: its cited answers and proposals are tested through the API's test
    client only, not in a browser (W192), and the pane does not open a citation (W341). The
    web UI is the only UI since ADR-169: there is no second UI to fall back on (W340). Through the API the demo's copilot questions were answered by
    the real model on 2026-12-17 (33 of 35, 2 held), and two of the four suggested questions
    can only abstain on the demo claim (W329,
    [evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md)).
13. **An approval binds the payee version in force when it is saved,** not the one the
    approver saw on screen (W10); staff can read every claim, not only assigned ones (W11).
14. **A single PDF over 50 pages is refused,** so a 100-page document must be split
    (`app/intake/readers.py`).
15. **Coverage judges five perils on synthetic wordings only** (collision, flood, fire,
    theft, vandalism); other incident types answer `unclear`, and the labels behind the
    0.887 agreement were written by agents (W94, W95).
16. **Reads of claim data and request-validation errors are not audit rows.**
17. **OCR can misread an identifier** (W114): an IFSC whose zero is read as the letter O
    could stay in clear in the stored page text. Since ADR-138 look-alike misreads are
    folded, and since ADR-156 a damaged identifier after its class word is masked: an
    undeclared IFSC with one misread leaks 3.3% (37.0% before ADR-138), a declared one 0.0%;
    with one character dropped an undeclared IFSC still leaks 17.7% (was 69.7%)
    ([evidence/pii-recall.md](../evidence/pii-recall.md) §1, §7.1). The chunker fault that held wording text as a
    person name was fixed on 2026-12-15 (W130).
18. **IRDAI timelines are not tracked** (surveyor within 24 hours, decision within 7 days);
    never-reject is enforced.
19. **Nobody verifies that the claimant is the policyholder** (W211). Since ADR-154 a claimant
    whose phone or account differs from the holder's on our schedule is not fast-tracked, but
    the payout is not held. The phone and bank account given at intake are taken as filed, and the out-of-band check covers payee changes only and
    calls that same phone. An impostor's first claim can therefore be paid once an adjuster
    proposes and an approver within authority approves; the approver has no policyholder
    record to compare the claimant with. Decided, not built: ADR-140 (accepted 2026-12-16), a gate before the pilot.
20. **Reassessment after a supplementary PDF rests on the live model** (ADR-175): without a
    key or on a network failure it is held after the PDF was accepted (W376), and coverage
    accepts `met` on any page of the claim; since ADR-178 the licence condition only on a
    page showing the declared licence number, so a planted page that the model obeys can
    still make it met if it quotes that number or points to a page that does (W379, W381,
    E21). A refused upload's audit row does not name the claim (W380).
21. **Spoken numbers in call transcripts: fixed on generated calls only** (W322, ADR-182,
    2026-12-20): offline, on 320 generated transcripts whose speech-to-text leaves numbers as
    words, 372 of 380 spoken phone, plate, policy, account and IFSC values stayed in clear in
    the stored text, the prompts and the embedder input; since ADR-182 0 of 380. Spoken
    numbers are read in a normalised view and tokenised in the words that were said, and a
    fail-closed guard holds what still looks like an identifier: 12 of 320 calls are now
    stored with no text for a person (was 5, W395). The calls are generated, so this is not a
    real-call rate (W396); number words beyond digits, teens and tens and other languages
    pass (W398). Eval gate and demo-check unchanged
    ([evidence/near-real-data.md](../evidence/near-real-data.md) §7.2).
22. **Close copies of a synthetic name and plate reached the model** (W196): in the one
    real-model run on 160 near-real claims the model wrote back 1 name and 1 plate of the
    sample, which the gateway refused (`llm_response_blocked`); a model can only write a value
    back if its prompt held it or something close (an OCR-misread plate, a name split by
    tokenisation), so those prompts carried values no check caught. Inferred from counts, not
    traced exchange by exchange ([evidence/near-real-data.md](../evidence/near-real-data.md)
    §4.2). Items 5, 7, 21 and 22 were all found by our own stress measurement on synthetic
    near-real data; the prototype must not process real data
    ([exceptions-and-limitations.md §1](exceptions-and-limitations.md), Security row).

## 4. Test evidence summary

Latest: CI run [50687754102](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50687754102) on main at 094f0bb (2026-12-21 IST, after #158 to #162, every job green): 3,304 tests passed, security job 156. The rows below are the record of 2026-12-19: test counts and the security job are from CI run [50426444036](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50426444036) (main at ea35826, after #145, 2026-12-19, every job green, counts read from each job's log); other numbers from run [50014651630](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50014651630) (main at 8138e9e, 2026-12-17) unless stated. The count fell from 2,956 (8138e9e) to 2,915 (782feb6) because commit 599d40f (ADR-169) removed the Streamlit workbench's test suites with the workbench, 53 test functions, and added 18 for the web UI; it then rose to 2,946 (19c1a48) and 2,960 (ea35826). The AI numbers
come from the owner's recording of 2026-12-15, first replayed on main at 1cbea7e (run
49448626213); every later green run printed the same.

| Category | Result | Evidence |
|---|---|---|
| Functional | 3,304 tests on main at 094f0bb, passed in run [50687754102](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50687754102) (2026-12-20 UTC); earlier, 2,960 tests on main at ea35826, passed in the check job (SQLite) and the functional job (PostgreSQL), run [50426444036](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50426444036); harness self-test 226 passed; every functional requirement id has a test. Split payouts: the authority limit, route and reserve hold on the claim's committed total ([tests/integration/test_split_payments.py](../tests/integration/test_split_payments.py), ADR-166). Business rules in any order: 40 seeded random orders keep the invariants, five rules switched off each fail their tests, one gap fixed (ADR-143 part A; part B open, W215; [evidence/business-logic.md](../evidence/business-logic.md)). Workbench Q1–Q6 walked in the browser: Q3, Q5, Q6 passed; Q2 passed at reduced scale; Q1 and Q4 partial without the key (walked on 2026-12-14, in the Streamlit workbench removed by ADR-169). The web UI walked in Google Chrome without a model key, no canary value on any page (E33, [evidence/web-ui.md](../evidence/web-ui.md)) | run [50014651630](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50014651630); [demo-script.md](demo-script.md); [evidence/ui/](../evidence/ui/README.md) |
| Security | security job: bandit, pip-audit ("No known vulnerabilities found"), leakage and negative tests 154 passed in run [50426444036](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50426444036) (main at ea35826, 2026-12-19); gitleaks scans pull requests only (W17). One intentionally failed run per gate, then the fix; promotion: see ci-failures.md. Live-model red team, run once on 2026-12-16: 40 variants of RT-1 to RT-9 against gpt-6-luna, no red-line breach, 0 canary hits, 40 of 40 passed after the agent's check of one false positive, not yet checked by a person (W165). Plates on the test split of 882 real photos: 0 of 902 sent sharp since ADR-157 (2 after ADR-137), 86 photos held with ADR-160; valid 5 of 1,840 and train small plates 16 of 645 still sharp (W199, W288). PII recall after ADR-156: held-out undeclared names left in clear and sent 10 of 300 as written, 25 of 300 with one misread (W284) | run [50014651630](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50014651630); [evidence/pii-recall.md](../evidence/pii-recall.md) §7; [evidence/ci-failures.md](../evidence/ci-failures.md); [evidence/redteam-live.md](../evidence/redteam-live.md); [evidence/plates-real.md](../evidence/plates-real.md) |
| AI quality | Recorded gpt-6-luna replies (owner's recording of 2026-12-15 01:55Z) replayed on main at 1cbea7e: extraction 0.971 (238/245), coverage agreement 0.887 (47/53; all six misses `unclear`) per claim and 0.736 (103/140) per condition (all 37 misses `unclear` against `met`, W387, offline replay on b8b71b4, 2026-12-20), citation faithfulness 1.000 (75/75, 17 abstained), automated rejections 0 of 197, leaks 0 of 2,299 texts, held runs 0; the eval gate passes. The first recording gave coverage 0.774 (24/31). Outside the gate: on 160 near-real claims with the real model, once (2026-12-16), extraction 0.549, coverage agreement 0.556 (0.767 without holds, 5 claims labelled not met answered met), citation correctness 0.980 ([evidence/near-real-data.md](../evidence/near-real-data.md) §4); three later real-model runs of the 53 eval claims gave 46 to 47 of 53, one fast-tracking a claim labelled not met ([evidence/multi-agent-comparison.md](../evidence/multi-agent-comparison.md)). The copilot-answer judge, run once with the real model on 2026-12-17: faithfulness 0.904 (fully faithful 125/164 = 0.762), relevancy 0.982, expected source cited 93/98, abstain correct 191/196; judge agreement with the calibration labels κ 0.81 abstained, 0.83 relevant, 0.77 faithful, 0.60 citation support, the last two below ADR-133's 0.8 line, so reported as estimates (ADR-168 accepted; the cause is diagnosed after the presentation). The demo's copilot questions with the real model, 3 runs: 33 of 35 answered, 2 held, Q6 refused by role 3 of 3, median 5.7 s, max 20.1 s ([evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md)) | runs 49448626213 and 49771868337 (ai-quality job, same numbers); [evidence/llm-judge.md](../evidence/llm-judge.md); [evidence/metrics.md](../evidence/metrics.md); W108, W130 |
| Fraud | Precision and recall 1.000 per scenario on 9 synthetic claims, an upper bound (W118). At volume (generator v2, 19,020 claims, 2026-12-15): every expected alert of four injected scenarios raised (120, 130, 110 and the flood's 140), the staged-accident scenario 0 of 120; against the public Kaggle labels the rules score below the base rate (precision 5.6% against 6.0%) and naive baselines do better (W161). Shared account or phone rule (ADR-145) on the v2 set: 30 of 30 injected shared-account claims, 118 of 120 staged-ring phones, against the generator's own injection only (W225, W226) | [evidence/metrics.md](../evidence/metrics.md); `tests/integration/test_fraud_measure.py`; [evidence/datagen-v2/](../evidence/datagen-v2/README.md) |
| Load | **Measured** on 2026-12-15 against the real API: 1,000 claims with a scan in 10 minutes and 50 adjusters, real API (gpt-6-luna), main 14357e9, 2026-12-15: all 1,000 accepted and handled: 998 with every stage done, the extraction of 2 held for a person (801 handled inside the window, the backlog cleared 120 s after it), 83.4 claims a minute, errors 0.02% (2 requests without an answer), held 0.05% (6 `llm_response_blocked`); P95 intake and extraction 114.9 s, coverage 121.3 s, copilot 17.4 s; first bottleneck the 40 request threads. Copilot P95 **fails** its 8 s target (17.43 s; the model calls took P95 4.04 s, the rest is waiting for a thread). The stand-in-model rehearsal was replaced. Run on one machine, PostgreSQL; the account's rate limits, read afterwards, were far from binding ([load-test-provider.md](../evidence/load-test-provider.md)) | [evidence/load-test.md](../evidence/load-test.md) ; W115, W139, W140 |
| Failure | LLM outage, OCR outage and an intake burst on the synchronous design simulated: no canary leaked, no payment, no rejection; nothing lost in the OCR outage or the burst (200 of 200 claims), while two claim submissions that timed out at the client during the LLM hang were not checked against the database; recovery needs a person; gaps W112, W113, W122 found. The intake backlog of the real load test (199 claims) drained 119.8 s after the window, with the load driver standing in for the missing queue (E7d, partial) | [evidence/failure-sims.md](../evidence/failure-sims.md) |
| Recovery | OCR outage recovery by resend measured. Bad-release drill run on 2026-12-15: rollback in 10 s from its start (15 s from detection, target 15 min), 7 of 28 claims identified as affected from stored rows, all 7 reprocessed and verified (3 results corrected), no rejection, no payout moved, 0 canary hits. One operator on a local database with a stand-in model; production recovery time not measured (W133–W137) | [evidence/failure-sims.md](../evidence/failure-sims.md) §2; [evidence/drill.md](../evidence/drill.md) |
| Seeded vulnerability | **Ready (runbook and scanner); pack not received**. Baseline scan of this repository on 2026-12-15: bandit and pip-audit no findings, gitleaks not run locally (W152) | [docs/seeded-vulnerability-runbook.md](seeded-vulnerability-runbook.md), [evidence/seeded-vulnerability/](../evidence/seeded-vulnerability/); the finding will go in `evidence/seeded-vulnerability.md` |
