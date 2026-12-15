# Release notes: motor claims copilot prototype

Release state: main at f8a98b3 (2026-12-14), plus these documents. Open pull requests
that are **not** in this release until merged: #35 (ten synthetic policy wordings) and
#36 (coverage fix for W108, a catalogue per peril). This is a prototype: it runs on one
machine with synthetic data and must not process real claims.

Read with: [architecture.md](architecture.md), [scope-matrix.md](scope-matrix.md),
[exceptions-and-limitations.md](exceptions-and-limitations.md),
[risk-register.md](risk-register.md), [evidence/README.md](../evidence/README.md).

## 1. What is in this release

| Feature | Summary | Decisions |
|---|---|---|
| Intake | JSON claim form, email (EML or text), call transcript, PDF or scanned document (Tesseract OCR), photo (JPG). Idempotency keys; one claim per incident; a document links by claim id or content and never opens a claim | ADR-016, ADR-026, ADR-027, ADR-037 |
| Privacy | Deterministic HMAC tokens per data class with a Fernet-encrypted vault; recognisers for 15 classes on all free text; refuse and store nothing on doubt | ADR-002, ADR-028, ADR-031, ADR-094 |
| Image redaction | Plate and face detection, blur, Exif removed; a failing or unsure detector, or no plate found, holds the run | ADR-046, ADR-047, ADR-056, ADR-057 |
| LLM gateway | One exit to the model; prompts, replies, embedding inputs and images checked; holds on doubt; canary tripwire | ADR-003, ADR-038, ADR-040 |
| Extraction | Facts with confidence; below 0.8 goes to a person | ADR-034, ADR-041 |
| Coverage | Collision claims: each of three conditions met, not met or unclear, citing the clause and the evidence page; unclear lists missing documents; other perils answer unclear without a model call | ADR-023, ADR-034 |
| Damage | Redacted photos classified into a fixed part and damage vocabulary (car photos only) | ADR-058 |
| Fraud signals | Photo reuse, inflated estimate (collision claims), payee change before settlement; candidates, not verdicts; cases opened by investigators hold payment | ADR-049, ADR-050, ADR-051 |
| Recommendation and reserve | Deterministic: `fast_track`, `standard_review` or `refer_to_investigation`, never a rejection; reserve from estimate lines, depreciation, IDV cap, deductible, each step citing its clause | ADR-008, ADR-060, ADR-061, ADR-062, ADR-063, ADR-065 |
| Payouts | Propose, approve, execute; authority ladder (assumed ₹2 / 5 / 25 lakh, then committee); no self-approval; hold on open investigation; approval bound to the amount and the payee version in force when it is saved; re-check before execution; idempotent per payment; audited. Not built: an approver rejecting a payment, reversal, reserve change and claim closure through approval | ADR-007, ADR-009, ADR-063 |
| Payee change | Requested, verified out of band (simulated) by another person, approved by a third; nothing paid while open; earlier approvals voided | ADR-070 |
| Access control | Roles checked in the API per request; parties see only linked claims; medical reports for injury handlers only; investigation notes for investigators only; audited reveals | ADR-071 to ADR-073, ADR-078 |
| Copilot | One agent, six tools run as the calling user; its only write is a proposed payout; injury-document summaries with page citations | ADR-075, ADR-076, ADR-085 |
| Audit and tracing | Hash-chained append-only audit log of requests, approvals, executions, reveals and refusals (plain reads are not audited); in-house tracer, one trace per request, allow-listed attributes, stored and joined by claim id; trace log view | ADR-015, ADR-079, ADR-088, ADR-115 |
| Workbench | Streamlit, seven screens (claim, coverage, photos, fraud cases, approval queue, chat, trace log), thin client of the API, demo identity picker | ADR-097, ADR-098, ADR-099 |
| CI/CD | Five jobs (protected paths, check, functional on PostgreSQL, security, ai-quality); `promote-staging` needs all five | ADR-021, ADR-022, ADR-090, ADR-100 |

### Stubbed, mocked or simulated (declared)

- **Policy administration system:** wordings and schedules are loaded by hand
  (`POST /policy-wordings`, `PUT /policy-schedules`). Wordings are loaded as structured
  clauses, not parsed from PDF.
- **Payment system:** the `settlement_service` role executes an approved payout and a ledger
  row is written; no money moves.
- **Garage portal:** the `garage` role on the same API with a party view.
- **Out-of-band verification:** the verifier records the channel and the last four digits
  read back; no call is made (W71).
- **Identity:** hashed bearer tokens; the workbench's sidebar picks a seeded demo user
  (W5, W100).
- **Notifications and letters:** not built.
- **Damage severity:** a simple baseline (the LLM on redacted photos), unscored.

## 2. How to verify each feature

Setup and run: [README.md](../README.md). The six sample questions, click by click, with
the results seen on 2026-12-14: [demo-script.md](demo-script.md).

| Feature | Command or screen | Expected |
|---|---|---|
| Everything (dev loop) | `make check` | lint, types, harness self-test, ADR check, all tests on SQLite pass (needs Tesseract) |
| Functional gate | `make db-up`, then `TEST_DATABASE_URL=... make gate-functional` | all tests on PostgreSQL pass; every functional requirement id has a test |
| Security gate | `make gate-security` | gitleaks, bandit, pip-audit, leakage and negative tests pass (gitleaks must be installed, W17) |
| AI gate | `make gate-ai` | the no-rejection tests pass; the eval gate prints its metrics and is **red** today (coverage 0.774 < 0.80, W108) |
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

## 3. Known issues

The full list is [weaknesses.md](weaknesses.md); the risk view is
[risk-register.md](risk-register.md). The ones a user of this release meets first:

1. **The ai gate is red, so nothing has been promoted to staging.** Coverage agreement
   0.774 against 0.80 (W108). The fix (PR #36) needs the owner's re-recording.
2. **Model stages run inside the request.** A hanging provider blocks the whole API for
   about 3 minutes (W113); scan latency grows with load (W33).
3. **An unread scan does not stop a fast track** (W112).
4. **Recovery after an OCR outage is manual:** resend the file with a new key (W33).
5. **Names in lower case or capitals without a cue can be stored and sent in clear**
   (W24, W98). Leakage tests prove the canaries, not recall on other values (W21).
6. **The face detector's miss rate is unmeasured** (W48); the plate detector was tuned on
   12 synthetic photos (W55).
7. **An undeclared medical scan is readable by staff** (W73, W78).
8. **Fraud checks run only when someone runs them,** and a signal holds payment only once
   an investigator opens a case (W51).
9. **No dashboard and no cost accounting**; the trace log has no span per stage; token counts are shown per model call, without totals (W88, W91, W126).
10. **Demo identity:** anyone at the presenter's machine can act as any role (W100).
11. **Demo data is the reduced synthetic set:** ten claims, one canary claimant, four
    signals, not the PDF's 2,600 claims and 140 alerts (W103).
12. **The demo's model-dependent screens were walked only without the key** (W102).
13. **An approval binds the payee version in force when it is saved,** not the one the
    approver saw on screen (W10); staff can read every claim, not only assigned ones (W11).
14. **A single PDF over 50 pages is refused,** so a 100-page document must be split
    (`app/intake/readers.py`).
15. **Coverage judges collision claims only** on main (three conditions); other perils are
    `unclear` (W95). PR #36 adds catalogues for other perils; its numbers are pending the re-recording.
16. **Reads of claim data and request-validation errors are not audit rows.**
17. **Wording text can be held as a person name** (W114, being fixed): the vector chunker
    joins lines with spaces, so extraction is held for the 19 wording-set claims and for
    CL-30418 with its invoice scan.
18. **IRDAI timelines are not tracked** (surveyor within 24 hours, decision within 7 days);
    never-reject is enforced.

## 4. Test evidence summary

Numbers are from CI run
[49280105814](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49280105814)
(main at f8a98b3) unless stated.

| Category | Result | Evidence |
|---|---|---|
| Functional | check job (SQLite): 1,442 passed; functional job (PostgreSQL 16): 1,442 passed; every functional requirement id has a test. Workbench Q1–Q6 walked in the browser: Q3, Q5, Q6 passed; Q2 passed at reduced scale; Q1 and Q4 partial without the key | run 49280105814; [demo-script.md](demo-script.md); [evidence/ui/](../evidence/ui/README.md) |
| Security | security job: bandit, pip-audit ("No known vulnerabilities found"), leakage and negative tests 140 passed; gitleaks scans pull requests only (W17). One intentionally failed run per gate, then the fix; no fix run could be promoted, as ai-quality is red (W106) | run 49280105814; [evidence/ci-failures.md](../evidence/ci-failures.md) |
| AI quality | Recorded gpt-6-luna replies replayed: extraction 0.987 (151/153), coverage agreement 0.774 (24/31, below 0.80), citation faithfulness 0.958 (23/24, 21 abstained), automated rejections 0 of 115, leaks 0 of 1,015 texts, held runs 0. **Final numbers after the coverage fix: pending** (PR #36 and re-recording) | run 49280105814; W92, W108 |
| Fraud | Precision and recall 1.000 per scenario on 9 synthetic claims, an upper bound (W118) | [evidence/metrics.md](../evidence/metrics.md); `tests/integration/test_fraud_measure.py` |
| Load | **Pending** (not started). A partial burst of 200 claims is in the failure evidence; it is not a load test | planned `evidence/load-test.md` |
| Failure | LLM outage, OCR outage and an intake burst on the synchronous design simulated: nothing lost, no canary leaked, no payment, no rejection; recovery needs a person; gaps W112, W113, W122 found. The queue-backlog simulation needs a queue, which is not built | [evidence/failure-sims.md](../evidence/failure-sims.md) |
| Recovery | OCR outage recovery by resend measured. Bad-release drill run on 2026-12-15: rollback in 10 s from its start (15 s from detection, target 15 min), 7 of 28 claims identified as affected from stored rows, all 7 reprocessed and verified (3 results corrected), no rejection, no payout moved, 0 canary hits. One operator on a local database with a stand-in model; production recovery time not measured (W133–W137) | [evidence/failure-sims.md](../evidence/failure-sims.md) §2; [evidence/drill.md](../evidence/drill.md) |
| Seeded vulnerability | **Pending** (waiting for the panel's seed pack) | planned `evidence/seeded-vulnerability.md` |
