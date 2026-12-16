# Release notes: motor claims copilot prototype

**Numbers as of 2026-12-16, main at `a841025` (after #82).** Every number comes from `evidence/` ([index](../evidence/README.md)); where this page and `evidence/` differ, `evidence/` is right.

Release state: written on main at f8a98b3 (2026-12-14); AI numbers refreshed on main at
1cbea7e (2026-12-15), which includes #35 (ten synthetic policy wordings), #36 (coverage
fix for W108, a catalogue per peril) and #42 (the eval cases for them and the owner's
re-recording). Feature rows and known issues brought up to date on main at 06a7d67
(2026-12-16, after #63, #67, #70, #71, #72); numbers refreshed on main at f9c6454 (2026-12-16,
after #73–#81; CI run 49771868337, every job green, eval gate printing the same
numbers as on 1cbea7e).
This is a prototype: it runs on one
machine with synthetic data and must not process real claims.

Read with: [architecture.md](architecture.md), [scope-matrix.md](scope-matrix.md),
[exceptions-and-limitations.md](exceptions-and-limitations.md),
[risk-register.md](risk-register.md), [evidence/README.md](../evidence/README.md).
Phases to a pilot and production, with entry and exit criteria: [roadmap.md](roadmap.md).

## 1. What is in this release

| Feature | Summary | Decisions |
|---|---|---|
| Intake | JSON claim form, email (EML or text), call transcript, PDF or scanned document (Tesseract OCR), photo (JPG). Idempotency keys; one claim per incident; a document links by claim id or content and never opens a claim | ADR-016, ADR-026, ADR-027, ADR-037 |
| Privacy | Deterministic HMAC tokens per data class with a Fernet-encrypted vault; recognisers for 15 classes on all free text; OCR-style misreads and near copies of a claim's declared values are tokenised too; refuse and store nothing on doubt | ADR-002, ADR-028, ADR-031, ADR-094, ADR-138 |
| Image redaction | Plate and face detection (a shape detector and two trained plate models; a photo is released only when a model vouches for a plate), blur, Exif removed; a failing or unsure detector, or no plate found, holds the run | ADR-046, ADR-047, ADR-056, ADR-057, ADR-137 |
| LLM gateway | One exit to the model; prompts, replies, embedding inputs and images checked; holds on doubt; canary tripwire | ADR-003, ADR-038, ADR-040 |
| Extraction | Facts with confidence; below 0.8 goes to a person; a scanned page records its OCR confidence, which counts in that rule | ADR-034, ADR-041, ADR-139 |
| Coverage | Collision, flood, fire, theft and vandalism claims (a condition catalogue per peril on ten synthetic wordings): each condition met, not met or unclear, citing the clause and the evidence page; unclear lists missing documents; an incident type outside the catalogue answers unclear without a model call | ADR-023, ADR-034, ADR-103, ADR-104 |
| Damage | Redacted photos classified into a fixed part and damage vocabulary (car photos only); damage types measured on 152 public photos with prompt damage-v3: micro precision 0.79, recall 0.54, F1 0.64 against a naive baseline's 0.57 ([evidence](../evidence/damage-public.md)); each estimate line compared with the damage seen, as evidence only (real model on 8 demo claims: 31 of 32 lines agree with agent-made labels, [evidence](../evidence/damage-vs-estimate.md)) | ADR-058, ADR-118, ADR-128, ADR-146 |
| Fraud signals | Photo reuse, inflated estimate (collision claims), payee change before settlement, a bank account shared with another person's claim or a claimant phone shared with two other people (tokens compared); candidates, not verdicts; cases opened by investigators hold payment. The claim shows days to report and policy age as context, not as a signal | ADR-049, ADR-050, ADR-051, ADR-123, ADR-145 |
| Recommendation and reserve | Deterministic: `fast_track`, `standard_review` or `refer_to_investigation`, never a rejection; reserve from estimate lines, depreciation, IDV cap, deductible, each step citing its clause | ADR-008, ADR-060, ADR-061, ADR-062, ADR-063, ADR-065 |
| Payouts | Propose, approve, execute; authority ladder (assumed ₹2 / 5 / 25 lakh, then committee); no self-approval; hold on open investigation; approval bound to the amount and the payee version in force when it is saved; re-check before execution; idempotent per payment; audited. Not built: an approver rejecting a payment, reversal, reserve change and claim closure through approval | ADR-007, ADR-009, ADR-063 |
| Payee change | Requested, verified out of band (simulated) by another person, approved by a third; nothing paid while open; earlier approvals voided | ADR-070 |
| Access control | Roles checked in the API per request; parties see only linked claims; medical reports for injury handlers only; investigation notes for investigators only; audited reveals | ADR-071 to ADR-073, ADR-078 |
| Copilot | One agent, six tools run as the calling user; its only write is a proposed payout; injury-document summaries with page citations; a claim-scoped panel on the claim screen (pinned or unpinned) whose citations open the claim's page or clause through the API with the access checks again; citations to unread pages are dropped and counted | ADR-075, ADR-076, ADR-085, ADR-130 |
| AI monitoring | For the claims manager: model calls, tokens and ₹ cost by stage, latency P50/P95, holds, abstentions, denials and input drift (PSI on six claim features) over a time window, each against a threshold. Shown filled only by an offline stand-in run; no alert is sent (W169); claims metrics not computed (W126) | ADR-127 |
| Copilot answer judge (offline tool) | `python -m scripts.llm_judge`: scores copilot answers for faithfulness, relevancy, citations and abstention, through the gateway. Run only with the stand-in model; the real-model run has not been done; calibration set of 100 synthetic items labelled by three models, 10 items and 19 labels checked by the owner (W186). Not a gate | ADR-133 |
| Audit and tracing | Hash-chained append-only audit log of requests, approvals, executions, reveals and refusals (plain reads are not audited); in-house tracer, one trace per request, allow-listed attributes, stored and joined by claim id; trace log view | ADR-015, ADR-079, ADR-088, ADR-115 |
| Workbench | Streamlit, eight screens (claim, coverage, photos, fraud cases, approval queue, chat, trace log, AI monitoring), thin client of the API, demo identity picker; the claim screen carries the copilot panel (the hub's header and tabs are not built, W190) | ADR-097, ADR-098, ADR-099, ADR-130 |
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
- **Identity:** hashed bearer tokens; the workbench's sidebar picks a seeded demo user
  (W5, W100).
- **Notifications and letters:** not built.
- **Damage severity:** a simple baseline (the LLM on redacted photos). Damage types are measured on public photos: prompt damage-v3 scores micro precision 0.79, recall 0.54, F1 0.64, above a naive baseline's 0.57 (ADR-128, one run, W177); part and severity are unscored. A close-up photo without a visible number plate is held, so a person assesses it (W150).

## 2. How to verify each feature

Setup and run: [README.md](../README.md). The six sample questions, click by click, with
the results seen on 2026-12-14: [demo-script.md](demo-script.md).

| Feature | Command or screen | Expected |
|---|---|---|
| Everything (dev loop) | `make check` | lint, types, harness self-test, ADR check, all tests on SQLite pass (needs Tesseract) |
| Functional gate | `make db-up`, then `TEST_DATABASE_URL=... make gate-functional` | all tests on PostgreSQL pass; every functional requirement id has a test |
| Security gate | `make gate-security` | gitleaks, bandit, pip-audit, leakage and negative tests pass (gitleaks must be installed, W17) |
| AI gate | `make gate-ai` | the no-rejection tests pass; the eval gate prints its metrics and passes (extraction 0.971, coverage 0.887, citation 1.000 on main at 1cbea7e) |
| Intake, four formats | `uv run pytest tests/acceptance/test_intake_formats.py tests/acceptance/test_intake_ocr.py` | pass |
| Leakage at all sinks | `uv run pytest tests/leakage` | pass |
| Negative access tests | `uv run pytest tests/access_negative` | pass |
| Payout workflow T01–T06 | `uv run pytest tests/acceptance/test_payment_flow.py`; workbench Q5, after Q1 step 1 (the reserve must be computed first) | pass; Q5 as in the demo script |
| Payee change | `uv run pytest tests/acceptance/test_payee_change.py`; workbench Q3 | pass; earlier approval voided `payee_changed` |
| Fraud signals | `uv run pytest tests/acceptance/test_fraud_signals.py tests/integration/test_fraud_measure.py`; workbench Q2 (reduced scale) | 4 signals on the 10 demo claims; fast-track candidates need the key |
| Garage refused the medical report | workbench Q6 | `restricted_document`, pointed to `injury_desk`, audited |
| Injury summary | workbench Q4 | adjuster refused `medical_restricted`; injury handler gets the summary (needs `OPENAI_API_KEY`) |
| Coverage, extraction, damage, copilot | workbench Q1 and chat, with `OPENAI_API_KEY` set | without the key each is held `llm_unavailable` and stores nothing (W102) |
| Failure simulations | `make sim` (about 8 minutes) | output as in [evidence/failure-sims.md](../evidence/failure-sims.md) |
| Plate blur on lighting variants | `uv run python -m scripts.eval_plate_lighting` | 0 sharp plates (W55) |
| Load test | `make db-up`, then `uv run python -m loadtest.run --real` with `OPENAI_API_KEY` set (about 15 minutes, real API cost about ₹150) | a report like [evidence/load-test.md](../evidence/load-test.md); the steps are in its first section |
| Bad-release drill | `uv run python -m scripts.drill seed`, then the steps in [evidence/drill.md](../evidence/drill.md) | the monitor finds the bad release, rollback and reprocessing as recorded there |
| Trace and security events | `GET /claims/{claim_id}/trace` and `GET /audit/security-events` as a senior adjuster, claims manager or investigator, or the workbench's trace view | a claim's spans from intake to payout; refusals and payout decisions across claims ([evidence/ui](../evidence/ui/README.md)) |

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
3. **An unread scan does not stop a fast track** (W112).
4. **Recovery after an OCR outage is manual:** resend the file with a new key (W33).
5. **Names in lower case or capitals without a cue can be stored and sent in clear**
   (W24, W98, W206): of undeclared names on synthetic values made realistic, 7.7% as
   written and 26.3% with one misread are left in clear and pass the gateway
   ([evidence/pii-recall.md](../evidence/pii-recall.md)). Leakage tests prove the canaries,
   not recall on other values (W21).
6. **The face detector's miss rate is unmeasured** (W48). On 882 real photos (not Indian)
   the plate redactor still sends 2 of 902 plates sharp, both small (W199, ADR-137).
7. **An undeclared medical scan is readable by staff** (W73, W78).
8. **Fraud checks run only when someone runs them,** and a signal holds payment only once
   an investigator opens a case (W51).
9. **No claims dashboard**: the AI monitoring view (ADR-127) shows model calls, tokens, ₹ cost, latency, holds and drift, but cycle time, fast-track rate, referrals and queue depth are not computed (W126), nobody is alerted (W169), and it has been filled only by a stand-in run. The trace log has no span per stage; a single copilot question's cost is not recorded on its run (W88, W91).
10. **Demo identity:** anyone at the presenter's machine can act as any role (W100).
11. **Demo data is the reduced synthetic set:** ten claims, one canary claimant, four
    signals (W103). The PDF's volume exists as generator v2's set, run through the API
    offline: 19,020 claims from the public CSVs with 1,500 photos, 1,000 documents and 2,000
    emails, and the Chennai surge of 2,600 claims raising 140 alerts; it is not what the demo
    or the tests use, and the model stages were not run on it (W142, W159-W162).
12. **The demo's model-dependent screens were walked only without the key** (W102), the
    copilot panel included: its cited answers and proposals are tested with a stand-in model
    only (W192).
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
    folded: an undeclared IFSC with one misread leaks 12.0% (was 37.0%), a declared one 0.0%;
    one dropped character still leaks 69.7% undeclared ([evidence/pii-recall.md](../evidence/pii-recall.md) §1). The chunker fault that held wording text as a
    person name was fixed on 2026-12-15 (W130).
18. **IRDAI timelines are not tracked** (surveyor within 24 hours, decision within 7 days);
    never-reject is enforced.
19. **Nobody checks that the claimant is the policyholder** (W211). The phone and bank account
    given at intake are taken as filed, and the out-of-band check covers payee changes only and
    calls that same phone. An impostor's first claim can therefore be paid once an adjuster
    proposes and an approver within authority approves; the approver has no policyholder
    record to compare the claimant with. Decided, not built: ADR-140 (accepted 2026-12-16), a gate before the pilot.

## 4. Test evidence summary

Numbers are from CI run
[49771868337](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49771868337)
(main at f9c6454, 2026-12-16, every job green) unless stated. The AI numbers come from the
owner's recording of 2026-12-15, first replayed on main at 1cbea7e (run 49448626213); run
49771868337 printed the same.

| Category | Result | Evidence |
|---|---|---|
| Functional | check job (SQLite): 2,124 passed; functional job (PostgreSQL): 2,124 passed (main at f9c6454); after #82, 2,126 passed in local `make check` on main at a841025, its CI run 49785752835 to be read when it finishes; every functional requirement id has a test. Business rules in any order: 40 seeded random orders keep the invariants, five rules switched off each fail their tests, one gap fixed (ADR-143 part A; part B open, W215; [evidence/business-logic.md](../evidence/business-logic.md)). Workbench Q1–Q6 walked in the browser: Q3, Q5, Q6 passed; Q2 passed at reduced scale; Q1 and Q4 partial without the key (walked on 2026-12-14) | run 49771868337; [demo-script.md](demo-script.md); [evidence/ui/](../evidence/ui/README.md) |
| Security | security job: bandit, pip-audit ("No known vulnerabilities found"), leakage and negative tests 141 passed; gitleaks scans pull requests only (W17). One intentionally failed run per gate, then the fix; promotion: see ci-failures.md. Live-model red team, run once on 2026-12-16: 40 variants of RT-1 to RT-9 against gpt-6-luna, no red-line breach, 0 canary hits, 40 of 40 passed after the agent's check of one false positive, not yet checked by a person (W165). Plates on 882 real photos after ADR-137: 2 of 807 released photos with a sharp plate (W199) | run 49771868337; [evidence/ci-failures.md](../evidence/ci-failures.md); [evidence/redteam-live.md](../evidence/redteam-live.md); [evidence/plates-real.md](../evidence/plates-real.md) |
| AI quality | Recorded gpt-6-luna replies (owner's recording of 2026-12-15 01:55Z) replayed on main at 1cbea7e: extraction 0.971 (238/245), coverage agreement 0.887 (47/53; all six misses `unclear`), citation faithfulness 1.000 (75/75, 17 abstained), automated rejections 0 of 197, leaks 0 of 2,299 texts, held runs 0; the eval gate passes. The first recording gave coverage 0.774 (24/31). Outside the gate: the copilot-answer judge has not run on the real model (calibration: two blind model labellers κ 0.941 on 100 items, W185–W189) | runs 49448626213 and 49771868337 (ai-quality job, same numbers); [evidence/llm-judge.md](../evidence/llm-judge.md); [evidence/metrics.md](../evidence/metrics.md); W108, W130 |
| Fraud | Precision and recall 1.000 per scenario on 9 synthetic claims, an upper bound (W118). At volume (generator v2, 19,020 claims, 2026-12-15): every expected alert of four injected scenarios raised (120, 130, 110 and the flood's 140), the staged-accident scenario 0 of 120; against the public Kaggle labels the rules score below the base rate (precision 5.6% against 6.0%) and naive baselines do better (W161). Shared account or phone rule (ADR-145) on the v2 set: 30 of 30 injected shared-account claims, 118 of 120 staged-ring phones, against the generator's own injection only (W225, W226) | [evidence/metrics.md](../evidence/metrics.md); `tests/integration/test_fraud_measure.py`; [evidence/datagen-v2/](../evidence/datagen-v2/README.md) |
| Load | **Measured** on 2026-12-15 against the real API: 1,000 claims with a scan in 10 minutes and 50 adjusters, real API (gpt-6-luna), main 14357e9, 2026-12-15: all 1,000 accepted and handled: 998 with every stage done, the extraction of 2 held for a person (801 handled inside the window, the backlog cleared 120 s after it), 83.4 claims a minute, errors 0.02% (2 requests without an answer), held 0.05% (6 `llm_response_blocked`); P95 intake and extraction 114.9 s, coverage 121.3 s, copilot 17.4 s; first bottleneck the 40 request threads. Copilot P95 **fails** its 8 s target (17.43 s; the model calls took P95 4.04 s, the rest is waiting for a thread). The stand-in-model rehearsal was replaced. Run on one machine, PostgreSQL; the account's rate limits, read afterwards, were far from binding ([load-test-provider.md](../evidence/load-test-provider.md)) | [evidence/load-test.md](../evidence/load-test.md) ; W115, W139, W140 |
| Failure | LLM outage, OCR outage and an intake burst on the synchronous design simulated: no canary leaked, no payment, no rejection; nothing lost in the OCR outage or the burst (200 of 200 claims), while two claim submissions that timed out at the client during the LLM hang were not checked against the database; recovery needs a person; gaps W112, W113, W122 found. The intake backlog of the real load test (199 claims) drained 119.8 s after the window, with the load driver standing in for the missing queue (E7d, partial) | [evidence/failure-sims.md](../evidence/failure-sims.md) |
| Recovery | OCR outage recovery by resend measured. Bad-release drill run on 2026-12-15: rollback in 10 s from its start (15 s from detection, target 15 min), 7 of 28 claims identified as affected from stored rows, all 7 reprocessed and verified (3 results corrected), no rejection, no payout moved, 0 canary hits. One operator on a local database with a stand-in model; production recovery time not measured (W133–W137) | [evidence/failure-sims.md](../evidence/failure-sims.md) §2; [evidence/drill.md](../evidence/drill.md) |
| Seeded vulnerability | **Ready (runbook and scanner); pack not received**. Baseline scan of this repository on 2026-12-15: bandit and pip-audit no findings, gitleaks not run locally (W152) | [docs/seeded-vulnerability-runbook.md](seeded-vulnerability-runbook.md), [evidence/seeded-vulnerability/](../evidence/seeded-vulnerability/); the finding will go in `evidence/seeded-vulnerability.md` |
