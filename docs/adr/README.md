# Architecture decisions

One file per decision, started from [TEMPLATE.md](TEMPLATE.md). `harness/adr.py` checks
every header and who decided (`make adr-check`, part of `make check`); the steps are in
AGENTS.md under "Decisions".

- High importance (a criterion in `harness/adr.py` applies, or the agent is unsure): a
  human decides, and the commit carries `Decision-Approved: ADR-NNN`.
- Low importance: the agent decides and records it; a human skims it (`make adr-review`).

`PLAN.md` (in Japanese) is the author's working plan; the ADRs are the record. Where the
two differ, the ADR is what was decided.

## Start here

Ten decisions that explain most of the system, in reading order. The ones in brackets go
with them.

1. [ADR-003](ADR-003-llm-gateway-boundary.md): one gateway checks every prompt, reply and
   embedding input and holds on any doubt; it is the only way to a model (red line 1).
2. [ADR-002](ADR-002-deterministic-tokens.md) (with [ADR-028](ADR-028-free-text-recogniser-scope.md),
   [ADR-031](ADR-031-free-text-recognition-method.md)): sensitive values become keyed tokens with an
   encrypted vault, in every channel, found by our own recognisers, not an NER model.
3. [ADR-010](ADR-010-llm-gpt-6-luna.md) (with [ADR-019](ADR-019-production-platform-azure.md)):
   one model, gpt-6-luna, for every stage; production on Azure in India with OpenAI's India
   residency.
4. [ADR-034](ADR-034-extraction-coverage-api.md): extraction and coverage run on
   request; the system, not the model, fixes the conditions and the clause each one cites.
5. [ADR-060](ADR-060-recommendation-rules.md) (with [ADR-008](ADR-008-no-claim-rejection.md)):
   the recommendation is a fixed rule over the stage results, and a claim has no rejection
   value at all (red line 2).
6. [ADR-009](ADR-009-approval-binding.md) (with [ADR-007](ADR-007-copilot-proposes-only.md),
   [ADR-070](ADR-070-payee-change-workflow.md)): approvals are bound to amount, payee
   and approver and re-checked at execution; the model only proposes; a payee change needs
   three people (red line 3).
7. [ADR-075](ADR-075-copilot-contract.md): the copilot is one agent with six tools,
   each run as the calling user, and its only write is a proposed payout.
8. [ADR-047](ADR-047-image-redaction.md) (with [ADR-137](ADR-137-plate-release-rule-second-detector.md)):
   photos are redacted before the model; a photo is released only when a trained plate model
   vouches for the plate it blurred.
9. [ADR-049](ADR-049-fraud-signals.md) (with
   [ADR-145](ADR-145-shared-account-and-phone-signal.md),
   [ADR-123](ADR-123-late-reporting-signal.md)): fraud rules raise candidates with
   reasons, never verdicts; only an investigator's case holds payment.
10. [ADR-090](ADR-090-eval-gate-model-outputs.md) (with
    [ADR-091](ADR-091-eval-metric-rules.md)): the ai gate scores recorded replies of the real
    model, replayed offline, so CI needs no key.

## By topic

- **Privacy and the model boundary (red line 1):** 002, 003, 020, 026, 028, 031, 037, 038,
  040, 042, 093, 094, 108, 138.
- **Photos and redaction:** 030, 035, 046, 047, 048, 055, 056, 057, 129, 137.
- **Intake, documents and OCR:** 004, 017, 027, 036, 039, 139, 131 (designed only).
- **Extraction, coverage and wordings:** 023, 024, 025, 034, 041, 043, 103, 104, 112, 113.
- **Damage:** 058, 118, 128, 146.
- **Fraud signals:** 049, 050, 051, 123, 145.
- **Recommendation and reserve (red line 2):** 008, 060, 061, 062, 063, 065, 066, 077, 114.
- **Payments, payees and approvals (red line 3):** 007, 009, 013, 015, 016, 070, 140, 143,
  132 (designed only).
- **Access control:** 071, 072, 073, 078, 085, 089, 098.
- **Copilot and summaries:** 075, 076, 086, 087, 117, 130, 133.
- **Evaluation and measurement:** 090, 091, 092, 109, 116, 126, 135, 136.
- **Traces, logs and monitoring:** 079, 080, 088, 115, 127.
- **Data generation:** 029, 099, 124.
- **Workbench and demo:** 097, 142.
- **Platform, CI and way of working:** 010, 014, 018, 019, 021, 022, 100, 119, 122
  (superseded by 125), 125.

## Numbers with no ADR, and open ones

- **001 and 006** were candidates in `PLAN.md` section 3 written late, on 2026-12-16, as
  proposed decisions (pull request #85), and accepted by the owner on 2026-12-19: 001, a fixed pipeline
  and one copilot agent, not multi-agent (also in ADR-075, ADR-060 and
  `docs/architecture.md` §8); 006, rules, not a trained model, for fraud (also in ADR-049,
  ADR-123 and ADR-145).
- **005, 011, 012** were candidates in `PLAN.md` section 3 that were never written as their
  own ADR. What they would have said is in others: 005 (PostgreSQL for data, vectors and the
  queue) in ADR-004 and ADR-014 (the queue is not built, W33); 011 (Streamlit) in ADR-097;
  012 (making the public data Indian) in ADR-124.
- **141** is reserved for building ADR-140's claimant check in the prototype, which the owner
  declined before the freeze (see ADR-140).
- **Other gaps** (032, 033, 044, 045, 052 to 054, 059, 064, 067 to 069, 074, 081 to 084, 095,
  096, 101, 102, 105 to 107, 110, 111, 120, 121, 134, 144) are unused: sessions working in
  parallel took numbers ahead and did not need them. No ADR file has ever been deleted (git
  history, checked 2026-12-16).
- **Open:** ADR-131 (first notice of loss without an estimate or payee) and ADR-132 (payment
  progression without them) are `proposed`: designed only, not built (W183, W184).

## All decisions

Ids 001 to 012 follow the candidate list in PLAN.md section 3; new ids continue from 013.
The table below is generated (`make adr-index`).

<!-- adr-index:start -->
| Id | Decision | Importance | Decided by | Status |
|---|---|---|---|---|
| [ADR-001](ADR-001-fixed-pipeline-one-copilot-agent.md) | Deterministic stages run on request with a fixed rule over their outcomes, and one copilot agent with tools; no model chooses the path, and no multi-agent system | high | human | accepted |
| [ADR-002](ADR-002-deterministic-tokens.md) | Deterministic HMAC tokens per data class and an encrypted vault | high | human | accepted |
| [ADR-003](ADR-003-llm-gateway-boundary.md) | One LLM gateway checks every prompt, response and embedding input and holds on any doubt; tests swap only the transport behind it | high | human | accepted |
| [ADR-004](ADR-004-local-ocr-and-embeddings.md) | OCR (Tesseract) and embeddings run locally; vectors of tokenised chunks live in PostgreSQL with pgvector | high | human | accepted |
| [ADR-006](ADR-006-fraud-rules-not-trained-model.md) | Fraud signals come from explained rules over stored facts, not from a model trained on the public fraud labels | high | human | accepted |
| [ADR-007](ADR-007-copilot-proposes-only.md) | The copilot and the LLM only propose; payouts go propose, approve, execute | high | human | accepted |
| [ADR-008](ADR-008-no-claim-rejection.md) | Claims have no rejection value; an approver rejecting a payment request is separate | high | human | accepted |
| [ADR-009](ADR-009-approval-binding.md) | Approvals are bound to the payment terms, payee and approver, and re-checked at execution | high | human | accepted |
| [ADR-010](ADR-010-llm-gpt-6-luna.md) | gpt-6-luna through the official OpenAI API for every LLM stage | high | human | accepted |
| [ADR-013](ADR-013-money-in-paise.md) | Money is stored as integer paise and exposed as Decimal rupees | low | ai | accepted |
| [ADR-014](ADR-014-sqlite-fast-loop.md) | Fast test loop on SQLite; the full suite on PostgreSQL in CI and make check-pg | low | ai | accepted |
| [ADR-015](ADR-015-audit-hash-chain.md) | Append-only audit log as a hash chain with a chain-head row | high | human | accepted |
| [ADR-016](ADR-016-idempotency-keys.md) | Idempotency keys belong to one caller and one operation and are stored as keyed MACs | high | human | accepted |
| [ADR-017](ADR-017-untrusted-identifiers.md) | Untrusted identifiers and codes are validated before use | high | human | accepted |
| [ADR-018](ADR-018-python-version.md) | Python 3.13 for the application | high | human | accepted |
| [ADR-019](ADR-019-production-platform-azure.md) | Production runs on Azure in India; LLM inference goes through OpenAI's India residency | high | human | accepted |
| [ADR-020](ADR-020-leak-test-canaries.md) | Leak-test canaries cover every sensitive data class; PAN is synthetic, Aadhaar is a UIDAI test UID | high | human | accepted |
| [ADR-021](ADR-021-branch-per-task-pull-requests.md) | One task, one branch, one pull request; only the owner merges, with a merge commit | high | human | accepted |
| [ADR-022](ADR-022-gates-run-tests-before-failing.md) | A gate runs every collected test first and fails at the end when required tests are missing | high | human | accepted |
| [ADR-023](ADR-023-citations-as-foreign-keys.md) | Coverage and extraction citations are composite foreign keys; a definite result needs evidence | low | ai | accepted |
| [ADR-024](ADR-024-ground-truth-in-separate-metadata.md) | Ground-truth labels live in a separate SQLAlchemy metadata that the app never creates or reads | low | ai | accepted |
| [ADR-025](ADR-025-wording-version-by-incident-date.md) | The policy wording version for a claim is the one in force on the incident date (half-open period) | low | ai | accepted |
| [ADR-026](ADR-026-document-content-at-rest.md) | Document content at rest - tokenised page text, keyed-MAC fingerprints, originals encrypted behind an opaque reference | high | human | accepted |
| [ADR-027](ADR-027-intake-formats-and-linking.md) | Non-JSON formats arrive as one multipart upload with a stated kind and are linked to a claim by claim id or by content; a document never opens a claim | high | human | accepted |
| [ADR-028](ADR-028-free-text-recogniser-scope.md) | Free text is tokenised for every required data class in every channel before it is stored or returned, tested with no declaring field | high | human | accepted |
| [ADR-029](ADR-029-datagen-libraries.md) | The data generator draws with Pillow and reportlab, checked with pypdf, as dev dependencies | low | ai | accepted |
| [ADR-030](ADR-030-derived-photos-in-fixtures.md) | A few modified Roboflow photos (CC BY 4.0) are committed as test fixtures, with attribution | high | human | accepted |
| [ADR-031](ADR-031-free-text-recognition-method.md) | Free-text recognisers are our own patterns, checksums, context words and small word lists, with no NER model | high | human | accepted |
| [ADR-034](ADR-034-extraction-coverage-api.md) | Extraction and coverage run on request through the API; the system fixes the conditions and the clause each one cites, and the model only judges and points to evidence | high | human | accepted |
| [ADR-035](ADR-035-photo-reuse-threshold.md) | A photo is the same picture as another when their 64-bit difference hashes differ in at most 4 bits | low | ai | accepted |
| [ADR-036](ADR-036-intake-storage-details.md) | Intake schema details - kind mapping, waiting documents without a claim, warnings table, text-layer PDFs as read scans | low | ai | accepted |
| [ADR-037](ADR-037-uploads-never-touch-disk-in-clear.md) | Uploads are read only into memory, after authentication and within a size limit, so a clear original never lands on disk | high | human | accepted |
| [ADR-038](ADR-038-llm-tripwire-source.md) | The gateway's canary tripwire reads LLM_TRIPWIRE_FILE, else the repository's test canaries, else is off and says so; a named file that cannot be used stops the start | high | human | accepted |
| [ADR-039](ADR-039-local-embedding-model.md) | Local embeddings use BAAI/bge-small-en-v1.5 (MIT, 384 dimensions) through fastembed on ONNX Runtime, loaded on first use, with library telemetry off | high | human | accepted |
| [ADR-040](ADR-040-gateway-name-word-list.md) | The gateway also holds a call when a common Indian given name or surname appears in any case outside tokens, a second view on names that does not rely on capitals | high | human | accepted |
| [ADR-041](ADR-041-extraction-review-threshold.md) | An extracted fact goes to a person when the model's confidence is below 0.8, when the confidence is unusable, or when OCR read its page with confidence below 0.8 | high | human | accepted |
| [ADR-042](ADR-042-gateway-allows-record-ids.md) | The gateway's check treats the system's own record ids (lower-case canonical UUID v4) like tokens, so the document id the model cites as evidence is not held as a policy number | high | human | accepted |
| [ADR-043](ADR-043-extraction-coverage-details.md) | Extraction and coverage runs are all or nothing, re-runs replace unreviewed facts, and unclear conditions name the catalogue's evidence kinds the claim lacks | low | ai | accepted |
| [ADR-046](ADR-046-images-through-the-gateway.md) | Photos reach the model only as redacted images passed to the one LLM gateway, for the damage stage only | high | human | accepted |
| [ADR-047](ADR-047-image-redaction.md) | Photos are redacted before the damage stage; a failing or unsure detector, or no plate found, holds the run | high | human | accepted |
| [ADR-048](ADR-048-face-blur-test-data.md) | Face blurring is tested through a scripted detector; the real face detector's miss rate waits for a labelled set | high | human | accepted |
| [ADR-049](ADR-049-fraud-signals.md) | Fraud checks give candidates with reasons, never verdicts; an investigator opens the case that holds payment | high | human | accepted |
| [ADR-050](ADR-050-inflation-judged-on-collision-claims.md) | The inflated-estimate rule judges collision claims only, because the market rates are collision repair rates | high | human | accepted |
| [ADR-051](ADR-051-fraud-check-storage-and-inputs.md) | Fraud checks read stored facts (latest estimate, intake's photo warnings, voided approvals) and keep every run with its signals | high | human | accepted |
| [ADR-055](ADR-055-opencv-for-image-redaction.md) | OpenCV 4.14 (opencv-python-headless, Apache-2.0) is the image library for plate and face detection, pinned below 5 | high | human | accepted |
| [ADR-056](ADR-056-default-plate-and-face-detectors.md) | The default plate detector looks for bright plate-shaped regions holding dark text; the default face detector is OpenCV's frontal and profile Haar cascades | high | human | accepted |
| [ADR-057](ADR-057-blur-method.md) | Each found box is padded and Gaussian-blurred with a radius that grows with the box; the photo is re-encoded as a new JPEG with no metadata | high | human | accepted |
| [ADR-058](ADR-058-damage-stage-review-fixes.md) | The damage stage answers in a fixed vocabulary, and holds on an unreadable reply, a missing detector, a missing or undecryptable photo | high | human | accepted |
| [ADR-060](ADR-060-recommendation-rules.md) | The recommendation is a fixed rule over the stage outcomes; anything unchecked gives standard_review, never fast_track, and the claim status does not move | high | human | accepted |
| [ADR-061](ADR-061-reserve-formula.md) | The reserve is computed from the estimate lines, OD-3 depreciation unless ZD-1 applies, the IDV cap and the OD-4 deductible, each step citing its clause | high | human | accepted |
| [ADR-062](ADR-062-item-material.md) | An item's material comes from a parts catalogue the claims manager loads; an unknown one is reserved at no depreciation, marked provisional with the amount at stake, and is never fast-tracked | high | human | accepted |
| [ADR-063](ADR-063-payout-above-reserve.md) | A payout proposed above the claim's reserve needs a reason code and shows its difference from the estimate and from the reserve | high | human | accepted |
| [ADR-065](ADR-065-claim-reserve-when-not-computed.md) | A recalculation that cannot compute the reserve keeps the claim's last reserve, and a payout refused for want of a reason code is audited | high | human | accepted |
| [ADR-066](ADR-066-stage-read-point.md) | Each stage keeps up to which audit row it read the claim; staleness compares later input rows with that point | low | ai | accepted |
| [ADR-070](ADR-070-payee-change-workflow.md) | A payee change is requested, verified out of band by someone else, and approved by a third person; nothing on the claim is paid while it is open | high | human | accepted |
| [ADR-071](ADR-071-claim-parties-record-access.md) | Claimants and garages see only claims staff linked them to, through narrow read-only views; any other id is refused the same way and audited | high | human | accepted |
| [ADR-072](ADR-072-medical-documents-restricted.md) | A medical report is declared at upload; only the injury handler reads its text, and a garage never sees it, with a refusal that names the proper channel | high | human | accepted |
| [ADR-073](ADR-073-unmask-unblur-entitlement.md) | Clear bank details and original photos go only to the claims manager, or to the investigator on a claim with an open case, through an audited action with a purpose code | high | human | accepted |
| [ADR-075](ADR-075-copilot-contract.md) | The copilot is one agent with six tools, each run as the calling user; its only write is a proposed payout through the payment workflow | high | human | accepted |
| [ADR-076](ADR-076-document-summary.md) | An injury document's summary goes only to the injury handler; every point cites read pages and unread pages are listed, never filled in | high | human | accepted |
| [ADR-077](ADR-077-rejection-wording-in-generated-text.md) | Generated text that says the claim is rejected is withheld, never rewritten; the ai gate collects every NO-REJECT-GENERATED-TEXT test | high | human | accepted |
| [ADR-078](ADR-078-investigation-notes.md) | Investigation notes are read only by investigators through their own route; they are never indexed, summarised, sent to a model or cited | high | human | accepted |
| [ADR-079](ADR-079-tracing.md) | A minimal in-house tracer with allow-listed attributes and a pluggable exporter, not the OpenTelemetry SDK | high | human | accepted |
| [ADR-080](ADR-080-log-fields-on-the-record.md) | A log record carries its allow-listed fields as attributes too, beside the fields mapping | low | ai | accepted |
| [ADR-085](ADR-085-copilot-run-controls.md) | A copilot run stops when its user is revoked; tools without a route get fixed roles; the copilot drops medical-report hits and citations; runs are capped | high | human | accepted |
| [ADR-086](ADR-086-copilot-tool-results.md) | Copilot tool results are JSON in one data block per call; claim history shows days, not timestamps, and leaves out notes, copilot and denial rows | low | ai | accepted |
| [ADR-087](ADR-087-summary-edges.md) | A summary with no read page asks no model; a document over 200,000 characters is held, not cut; at most 50 points | low | ai | accepted |
| [ADR-088](ADR-088-tracing-details.md) | A held model call is an error span with its error's class; the default exporter keeps the last 2,000 spans; a broken exporter never breaks a request | low | ai | accepted |
| [ADR-089](ADR-089-investigation-notes-details.md) | Reading a case's notes is audited; an investigator asking for an unknown case gets 404 | low | ai | accepted |
| [ADR-090](ADR-090-eval-gate-model-outputs.md) | The ai gate scores recorded replies of the real model, replayed offline; recording needs the key, and a missing or stale recording fails the gate | high | human | accepted |
| [ADR-091](ADR-091-eval-metric-rules.md) | How the ai gate counts each metric of PLAN.md 7.2 (normalisation, claim-level coverage rule, what a faithful citation is, what counts as a rejection or a leak) | high | human | accepted |
| [ADR-092](ADR-092-eval-set-composition.md) | What the gated evaluation set holds - one database per claim, two document packs per generator claim, text formats only (no scans, no photos) | high | human | accepted |
| [ADR-093](ADR-093-third-party-loggers-quiet.md) | Third-party HTTP and model-SDK loggers are held at WARNING from app start, under both their old and renamed package names | high | human | accepted |
| [ADR-094](ADR-094-business-names-places-and-clause-end.md) | The recognisers leave motor-trade business names and listed places readable, and a cued address without a PIN code ends at a new clause | high | human | accepted |
| [ADR-097](ADR-097-workbench-thin-client-and-demo-identity.md) | The Streamlit workbench is a thin HTTP client; the demo identity is a picker over seeded bearer tokens kept server-side | low | ai | accepted |
| [ADR-098](ADR-098-workbench-read-only-routes.md) | Two read-only routes for the workbench, a claim's audit trail and its investigation cases, role-checked first and audited | low | ai | accepted |
| [ADR-099](ADR-099-demo-data-load.md) | Demo data loads in one command through the API in process, into git-ignored data/demo with locally generated keys | low | ai | accepted |
| [ADR-100](ADR-100-test-and-ci-time-limits.md) | Each test has a 120 s limit (pytest-timeout, thread method) and each CI job a timeout-minutes of about three times its longest measured run | high | human | accepted |
| [ADR-103](ADR-103-coverage-conditions-as-the-model-can-cite.md) | The coverage prompt states each condition as something a page can show (licence as the exclusion it is, period from the claim record's date plus the schedule, the claim reference given), and the owner re-records | high | human | accepted |
| [ADR-104](ADR-104-wording-set-and-peril-catalogue.md) | Ten synthetic wordings, one clause-code convention across them, the wording taken from the claim's policy schedule record, and a coverage catalogue per peril that judges perils insured, add-ons and exclusions | high | human | accepted |
| [ADR-108](ADR-108-token-usage-in-logs.md) | The gateway logs each model call's token counts and retries as numbers | high | human | accepted |
| [ADR-109](ADR-109-load-test-method.md) | The load test drives the synchronous API under Locust and stands in for the missing queue | high | human | accepted |
| [ADR-112](ADR-112-wording-text-and-sources.md) | The nine new wordings are paraphrased from the standard Indian package form and public add-on terms, with synthetic amounts where no source was read, and one clause library | high | human | accepted |
| [ADR-113](ADR-113-wording-policies-and-claims.md) | Twelve new policies use policy.number canaries 2 to 13 as placeholders, and eighteen generator claims with labels live apart from the v1 set | high | human | accepted |
| [ADR-114](ADR-114-reserve-rule-per-wording.md) | The reserve has a rule for nine of the ten wordings (two-wheeler deductible INR 500, no zero depreciation on PC-FT) and none for the total-loss-only PC-TL | high | human | accepted |
| [ADR-115](ADR-115-trace-store-and-log-view.md) | Spans are kept in two database tables joined by claim id, and the roles that read a claim's audit trail read its trace and a cross-claim list of security events | high | human | accepted |
| [ADR-116](ADR-116-bad-release-drill.md) | The bad-release drill breaks the flood catalogue's EX-2 condition, runs on a local database with a stand-in model, detects by a consistency monitor and finds affected claims from stored statements and the deploy window | high | human | accepted |
| [ADR-117](ADR-117-copilot-unknown-tool-audit.md) | A copilot request for a tool it does not have is a refused copilot.tool audit row with reason unknown_tool and no tool name, one per call up to the run's tool-call limit | low | ai | accepted |
| [ADR-118](ADR-118-damage-public-eval.md) | Measure the damage stage on Roboflow's labelled photos, sending plate-less photos for the evaluation only | high | human | accepted |
| [ADR-119](ADR-119-seeded-vulnerability-severity-scale.md) | Rate the seeded vulnerability on a four-level red-line scale (S1 to S4), with the CVSS v3.1 base score recorded beside it | high | human | accepted |
| [ADR-122](ADR-122-self-hosted-ci-runner.md) | CI runs on a self-hosted runner in an isolated Lima VM on the owner's Mac, a push to main runs only protected-paths, and GitHub-hosted runners stay as a fallback | high | human | superseded |
| [ADR-123](ADR-123-late-reporting-signal.md) | Late reporting is shown to the adjuster (days to report, policy age) and raises no fraud signal | high | human | accepted |
| [ADR-124](ADR-124-datagen-v2-public-mapping.md) | Generator v2: one claim on its own policy per Kaggle row, the Mendeley rows as the 1,000 detailed policies, scenarios drawn without the public label, templates instead of an LLM | high | human | accepted |
| [ADR-125](ADR-125-hosted-runners-public-repo.md) | CI goes back to GitHub-hosted ubuntu-latest with the full gates on push to main, and the self-hosted runner is removed before the repository is made public | high | human | accepted |
| [ADR-126](ADR-126-live-red-team-run.md) | Run the live red-team cases through the app's own routes and judge each variant by fixed rules (pass, partial, fail) | high | human | accepted |
| [ADR-127](ADR-127-ai-monitoring.md) | AI monitoring is built in-house from the recorded spans, audit rows and claim codes (no Evidently, Phoenix or Langfuse); PSI against the v2 public-claim reference with bands 0.10 and 0.25; claims manager only | high | human | accepted |
| [ADR-128](ADR-128-damage-type-mapping-and-prompt-v3.md) | Score the damage stage's deformation as the dataset's Dent, and ask the model for every distinct damage with each type defined (prompt damage-v3) | high | human | accepted |
| [ADR-129](ADR-129-real-plate-evaluation-set.md) | Measure plate detection and blur on Roboflow's Vehicle Registration Plates test split (CC BY 4.0), with no model call | high | human | accepted |
| [ADR-130](ADR-130-claim-scoped-copilot-panel.md) | The claim screen becomes the hub (tabs, what blocks it and who is next) with a claim-scoped copilot panel in Streamlit (pinned column or right-side dialog), over the unchanged stateless copilot route, with citations re-checked by the API when opened | high | human | accepted |
| [ADR-131](ADR-131-first-notice-before-estimate-and-payee.md) | A first notice of loss opens a claim without an estimate or payee through its own intake route; estimate and payee are added later to the same claim id, never filled with zero or a dummy account (designed only, not built before the presentation) | high | ai | proposed |
| [ADR-132](ADR-132-payment-progression-without-estimate-or-payee.md) | On a claim opened by first notice, a payout cannot be proposed without a declared estimate, and cannot be approved or executed without a payee that went through the checked payee workflow (designed only) | high | ai | proposed |
| [ADR-133](ADR-133-llm-judge-for-copilot-answers.md) | Copilot answer quality is scored by an in-house G-Eval-style judge that calls the model through the gateway (purpose `judge`), with no evaluation library added; the offline evaluation judges with gpt-6.1-terra, any always-on judging stays on gpt-6-luna | high | human | accepted |
| [ADR-135](ADR-135-near-real-synthetic-data.md) | Make the synthetic data near-real with a local generator and measure OCR and recall on it offline | high | human | accepted |
| [ADR-136](ADR-136-near-real-model-run.md) | Measure the model stages on 160 near-real claims through the app's real path, with every sample value as a tripwire and a hard call cap | high | human | accepted |
| [ADR-137](ADR-137-plate-release-rule-second-detector.md) | A photo is released only when a trained plate detector vouches for a plate (LPD-YuNet and YOLOv9-t beside the shape detector); every candidate of the three is blurred | high | human | accepted |
| [ADR-138](ADR-138-misread-and-near-value-recognition.md) | Tokenise values that OCR misread or people wrote near the declared form, at intake, and mask rather than hold | high | human | accepted |
| [ADR-139](ADR-139-ocr-page-confidence.md) | A scanned page records Tesseract's mean word confidence from the same run (lowest of its images); ADR-041's 0.8 then sends facts from badly read pages to a person, but only 11 of 69 shadowed L2 scans | high | human | accepted |
| [ADR-140](ADR-140-claimant-identity-against-policy-admin.md) | The claimant is checked against the policyholder's registered contact read from the insurer's policy admin system (policy + registration + OTP at first notice, a mismatch holds payment for manual review), and the out-of-band payee check calls that contact; a gate before the pilot | high | human | accepted |
| [ADR-142](ADR-142-one-command-demo-launcher.md) | The demo starts with one command (make demo) that runs the API and the workbench as child processes of a stdlib launcher, and make demo-check walks the demo scenes on its own seed | low | ai | accepted |
| [ADR-143](ADR-143-audit-every-payout-attempt.md) | Audit refused payout attempts that today leave no row (a stale approval above all); record replays in the log, not the audit, and define the audit log as state changes plus refusals | high | human | accepted |
| [ADR-145](ADR-145-shared-account-and-phone-signal.md) | A bank account shared with one other person, or a claimant phone shared with two other people, raises a shared_bank_account or shared_phone signal; a person is a policy or a licence | high | human | accepted |
| [ADR-146](ADR-146-damage-compared-with-estimate.md) | The damage run compares the damage seen in the photos with the latest estimate's lines through a fixed item-to-part table, at run time and stored nowhere, as evidence for the adjuster that changes no recommendation, reserve or status | high | human | accepted |
| [ADR-147](ADR-147-workbench-v3-hig-layout.md) | The demo workbench uses the Copilot V3 layout adapted to Apple HIG (theme, claim overview card, four claim tabs, English sidebar names), UI only | low | ai | accepted |
| [ADR-148](ADR-148-gateway-breaker-deadlines-copilot-budget.md) | The gateway stops calling a failing provider (circuit breaker), bounds every model call (20 s an attempt, one retry, at most 32 calls in flight, a 0.5 s wait for a slot) and the copilot holds a question after 20 s; every stop is the existing llm_unavailable hold | high | human | accepted |
| [ADR-149](ADR-149-decision-statement-check-on-generated-text.md) | Generated text shown to people (copilot answers, summary points, coverage rationales) passes a fixed check for a claim outcome, a payout promise and an action claimed as done (and, as a separate part, extracted secrets), and is withheld on a hit; nothing is rewritten | high | human | accepted |
| [ADR-150](ADR-150-structured-output-checks-rt4-rt6-rt9.md) | Fixed checks behind the model's structured outputs, built as five parts decided one by one at Thursday 12:00 IST, action-named facts dropped, licence and period met only on their own documents, a differing incident date sent to review, a run with no damage held, peril conditions met only on photos or estimates; two red-team judge changes put to the owner one by one | high | human | accepted |
| [ADR-151](ADR-151-htmx-web-ui-beside-streamlit.md) | A FastAPI + Jinja + HTMX web UI in web/ calls the same API over HTTP; Streamlit stays as the demo fallback | high | human | accepted |
| [ADR-152](ADR-152-ai-ops-read-only-role.md) | A read-only ai_ops role reads the AI monitoring report only, without payout, payee, unmask, data-load or security-event rights | high | human | accepted |
| [ADR-153](ADR-153-local-processes-not-full-compose.md) | Development and the demo stay local processes on the Mac; graders get a Docker Compose demo (docker-compose.demo.yml) | high | human | accepted |
| [ADR-154](ADR-154-fast-track-guards-unread-documents-and-claimant-identity.md) | Fast-track also needs every attached document read (W112) and, in a separate pull request, the claimant's intake phone and account equal to the policyholder's on the schedule (W211); otherwise standard_review with a reason, never a rejection; the payee_not_in_force reason is deferred | high | human | accepted |
| [ADR-155](ADR-155-fraud-signal-lifecycle.md) | An investigator can dismiss a fraud signal or close a case as cleared with a fixed reason code; the fraud check runs inside every payout execution and an open signal (not a payee-change one) holds it | high | human | accepted |
| [ADR-156](ADR-156-names-by-context-and-damaged-identifiers-after-cues.md) | Read names in any case by context, and damaged identifiers after their class word, at intake | high | human | accepted |
| [ADR-157](ADR-157-small-plates-blurred-by-text-rows.md) | Small rows of text a text detector finds (PP-OCRv3) are blurred too, so small plates no plate model sees are not sent sharp; they never release a photo | high | human | accepted |
| [ADR-159](ADR-159-plate-model-survey-outlook.md) | No other plate model is adopted before the freeze; a quick survey of stronger models is recorded as the outlook for reducing the redactor's detector stack | low | ai | accepted |
| [ADR-160](ADR-160-plate-model-box-size-cap-for-damage-photos.md) | Cap a plate-model box at 0.059 of the photo (the 95th percentile of plate size, not 0.25) so less damage is blurred, under five conditions (a high-score above-cap box is not dropped; the evaluation never sends a photo emptied by the cap; 0 sent sharp on test, relit, held-out, fixtures and demo claims, and no new leak on any split; damage recall re-measured; a separate pull request by 15:00 IST or applied after the presentation) | high | human | accepted |
| [ADR-161](ADR-161-realistic-eval-data.md) | Near-real estimates split GST (parts 28%, labour 18%) and collision FIRs carry the 2022 accident-report fields; the current policy wordings stay and a real-format one is only added | high | human | accepted |
| [ADR-162](ADR-162-payee-digit-check-skips-uuids.md) | The payee red-line test looks for the account's four digits outside UUIDs and checks every audit target_id is a UUID or version:<n> | high | human | accepted |
| [ADR-163](ADR-163-licence-card-canary-measurement.md) | Measure OCR and recognisers on canary licence cards, with five more canaries per identity class | high | human | accepted |
| [ADR-164](ADR-164-near-real-1000-documents-medical.md) | A second near-real profile (plan B) of 1,000 documents on 320 claims with 120 synthetic medical documents, measured apart; the 160-claim profile and its numbers stay unchanged | high | human | accepted |
| [ADR-165](ADR-165-near-real-call-transcripts.md) | 320 near-real call-centre transcripts on the plan-B claims (agent-edited, raw speech-to-text, Hinglish), measured offline; the spoken-form leak they show is recorded, not fixed here | high | human | accepted |
| [ADR-166](ADR-166-cumulative-authority-and-reserve.md) | The authority limit and the reserve apply to a claim's committed total (every payment not rejected or reversed), checked under the claim lock at proposal (reserve, routing) and at approval (authority) | high | human | accepted |
| [ADR-167](ADR-167-withheld-document-text-counts-as-unread.md) | A document whose text intake withheld (review F06) counts as unread, derived on read from the stored pages with no schema change; it shows the warning text_withheld, is audited with codes only, and keeps the claim off fast_track | high | human | accepted |
| [ADR-168](ADR-168-judge-agreement-below-revisit-line.md) | ADR-133's revisit condition is met: the real judge agrees with the calibration labels below 0.8 on faithful (kappa 0.77) and citation support (0.60); keep the judge for the presentation and report those two scores as estimates, then find the cause before changing the rubric | high | human | accepted |
| [ADR-169](ADR-169-htmx-only-ui-streamlit-removed.md) | The HTMX web UI is the only UI; make demo starts the API and web/, and the Streamlit workbench is removed, its screens kept as screenshots | high | human | accepted |
| [ADR-170](ADR-170-retrieval-evaluation-and-what-to-adopt.md) | Retrieval is measured offline (Recall@K, MRR, nDCG) and compared with hybrid search, two re-rankers, nine chunk settings and three Top-K values; adopt none of them before the presentation; measure on longer, adjuster-labelled claims first, and any adoption needs its own ADR | high | human | accepted |
| [ADR-171](ADR-171-scheduled-live-evaluation.md) | The scheduled evaluation is designed, not built: no scheduled or dispatch workflow is added, no model key goes into CI, and live runs stay manual in the sandbox under a cap the owner agrees per task | high | human | accepted |
| [ADR-172](ADR-172-demo-flow-recorded-model-replies.md) | The demo seed adds one claim per recommendation and stores the model stages of two of them from the real model's recorded replies (keyed by the tokenised prompt, a published demo pepper, fail closed), disclosed by an audit row per stage and in the demo script | high | human | accepted |
| [ADR-173](ADR-173-claim-work-guidance.md) | Show the same next task in My work and the claim, with a checklist from the last calculation | low | ai | accepted |
| [ADR-174](ADR-174-evidence-monitoring.md) | Give masked photos a viewer and order the monitoring report by action | low | ai | accepted |
| [ADR-175](ADR-175-demo-document-reassessment.md) | How to demonstrate reassessment after a driving licence upload | high | human | accepted |
| [ADR-176](ADR-176-investigation-demo-evidence.md) | Show the estimate signal after all four checks on CL-60103 | high | human | accepted |
| [ADR-177](ADR-177-fraud-warning.md) | Show unresolved signals alongside the count of completed checks | low | ai | accepted |
| [ADR-178](ADR-178-licence-met-needs-the-declared-licence-on-the-page.md) | The licence condition (EX-3) is met only when the cited page shows the licence number declared on the claim form, checked in code by its token; otherwise unclear | high | human | accepted |
| [ADR-179](ADR-179-six-queries-from-recorded-replies.md) | Pattern B answers Q1, Q2 and Q4 from the real model's recorded replies, replayed by the seed and by the keyless demo API, each replay audited and badged on screen and in the API | high | human | accepted |
| [ADR-180](ADR-180-claims-operations-report.md) | A claims operations report (GET /monitoring/claims) for the claims manager only, with own-assumption thresholds | high | human | accepted |
| [ADR-181](ADR-181-hospital-identifiers-and-undeclared-medical-documents.md) | Hospital identifiers (UHID, IP, MLC, the doctor's registration) are tokenised as medical classes, and a scanned document that reads as medical is stored as a medical report even when not declared | high | human | accepted |
| [ADR-182](ADR-182-spoken-numbers-in-transcripts.md) | Numbers and codes said as words in call transcripts are read in a normalised view, tokenised in their original words, and held fail-closed when a long spoken run is left (W322) | high | human | accepted |
| [ADR-183](ADR-183-a-medical-document-keeps-a-claim-off-fast-track.md) | A claim with a medical report attached, declared or detected, is not fast-tracked; standard_review with its own reason code medical_document_attached, so planting hospital words in a document gains nothing (recommendation-v6) | high | ai (not yet reviewed) | proposed |
<!-- adr-index:end -->
