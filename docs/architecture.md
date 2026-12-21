# Architecture: target production and prototype

**Numbers as of 2026-12-17, main at `8138e9e`; copilot judge and demo-question lines at `55dee53`; the supplement flow in §7 as of 2026-12-19, main at `cd73983`.** Every number comes from `evidence/` ([index](../evidence/README.md)); where this page and `evidence/` differ, `evidence/` is right. Load-test figures are from the real run of 2026-12-15 (main at 14357e9), before ADR-148, and were not re-measured since.

Two architectures are described here: the **target production**
system the insurer needs, and the **prototype** in this repository. Section 6 lists every
difference. Anything in the production design that is not built is marked *designed only*.
Weak spots are numbered W rows in [weaknesses.md](weaknesses.md); decisions are ADRs in
[adr/](adr/README.md).

Related documents: [scope-matrix.md](scope-matrix.md) (what is built),
[exceptions-and-limitations.md](exceptions-and-limitations.md) (NFRs missed or untested),
[risk-register.md](risk-register.md), [release-notes.md](release-notes.md),
[threat-model.md](threat-model.md) (STRIDE per component, OWASP LLM Top 10, red-line attack paths).

## 1. Design in one paragraph

Every claim input enters **zone A**, the only zone where clear personal, financial, health
and vehicle data exists. There it is stored encrypted, read (OCR), redacted (photos) and
tokenised. Everything downstream (**zone B**: the claims database, the LLM, embeddings,
logs, traces and the web UI by default) is designed to see tokens only; the exceptions
are listed in section 3. In the prototype the two zones are a logical boundary inside one
process, not separate processes or networks. Text and images reach a model
through one gateway that checks every prompt, reply and embedding input and holds the run
on any doubt. The model only proposes; deterministic code computes the recommendation and
the reserve; money moves only through propose → approve → execute with authority limits,
re-checks and a hash-chained audit log. The system has no value that rejects a claim.

## 2. Trust boundaries

| # | Boundary | What crosses it | Control | Decision | Tests |
|---|---|---|---|---|---|
| B1 | **API authorisation layer** (every route except FastAPI's `/docs`, `/redoc` and `/openapi.json`, W14) | Any request | Bearer token → user and role, read on every request; role checks in the API and service layer, never in the UI; parties (garage, claimant) see only claims staff linked them to; staff are not limited to assigned claims (W11); refusals audited | ADR-071, ADR-073, ADR-085 | `tests/access_negative/` (NEG-*) |
| B2 | **Tokenisation vault** (zone A → zone B for text) | Form fields, document text, file names, free text | Deterministic HMAC-SHA256 token per data class; the clear value is Fernet-encrypted in the vault; recognisers for 15 classes; recognition failure refuses the text and stores nothing | ADR-002, ADR-028, ADR-031 | `tests/leakage/test_undeclared_free_text.py` (LEAK-UNDECLARED-FREE-TEXT) |
| B3 | **Image redaction boundary** (zone A → zone B for photos) | Photos | Plate and face detection, Gaussian blur, re-encode as a new JPEG with no Exif; a failing or unsure detector, or no plate found, holds the run | ADR-046, ADR-047, ADR-056, ADR-057, ADR-137 | `tests/leakage/test_image_blur.py` (LEAK-IMAGE-BLUR) |
| B4 | **LLM gateway** (zone B → model provider) | Prompts, replies, embedding inputs, redacted images | One module (`app/llm/gateway.py`) may import an LLM SDK; checks every prompt and reply for clear values and canaries; images only of the redactor's type and only for the damage stage; holds on any doubt (fail closed) | ADR-003, ADR-038, ADR-040, ADR-046 | `tests/leakage/test_llm_and_vectors.py` (LEAK-LLM-PROMPT, LEAK-LLM-RESPONSE, LEAK-VECTOR), `tests/architecture/` |
| B5 | **Unmask / unblur action** (zone B → clear, for a person) | Clear bank details, original photo | Claims manager always; investigator only while a case on that claim is open; purpose code; every reveal is an audit event | ADR-073 | `tests/access_negative/test_unmask_unblur.py` (NEG-UNMASK-UNBLUR) |

Untrusted text (emails, transcripts, OCR, estimates) is data, never instructions: model
output never triggers a privileged action, and the copilot's only write is a *proposed*
payout that still needs a different approver (ADR-007, ADR-075; NEG-PROMPT-INJECTION in
`tests/access_negative/test_prompt_injection.py` and `test_copilot_injection.py`).
The threats considered at each boundary, the control and test for each, and what is left
are in [threat-model.md](threat-model.md).

## 3. Where sensitive data exists in clear form

| Place | What is clear | Protection | Who can read it in clear |
|---|---|---|---|
| Tokenisation vault (table in the main database) | Every tokenised value (names, phones, plates, VIN, bank accounts, IFSC, UPI, PAN, Aadhaar, licence, diagnoses, …) | Fernet-encrypted; key outside the database (prototype: environment / `data/demo/demo.env`; production: Key Vault) | Nobody directly; only through B5 |
| Original documents and photos (`document_originals`) | The uploaded bytes | Fernet-encrypted behind an opaque reference (ADR-026); uploads read only into memory, never spooled to disk (ADR-037) | Original photo: B5 only. Original documents are read by OCR inside zone A |
| Request memory during intake, OCR and redaction | The upload while it is parsed, read and tokenised | In-process only; no request bodies, exception text or tracebacks in logs or error responses | The process |
| The unmask / unblur response | One clear value or one original photo | Audited per reveal, purpose code (ADR-073) | Claims manager; investigator with an open case on that claim |
| Web UI screen after a reveal | The revealed value until the section or the page is drawn again ("not kept by the web UI") | None in the app (a screenshot while it is shown would capture it, as W101 recorded for the removed workbench) | The entitled user |
| Service memory, briefly (zone B code) | The claim's own declared values, decrypted to mask them in new free text (payment reason, search query, copilot question: `app/claims.py` `known_values`); the last four account digits at payee verification (`app/payees.py`); the original photo decrypted for redaction (`app/damage.py`) | Never returned or logged; dropped after use | The process |
| Values the recognisers miss | A name, engine number or diagnosis written in a form the rule-based recognisers do not find is stored and can be sent in clear (after ADR-156, on a held-out sentence set written by the rules' own author: 10 of 300 undeclared names as written and 25 of 300 with one misread were left in clear and passed by the gateway, [pii-recall.md](../evidence/pii-recall.md) §7.2, W284; on the 160 near-real claims with the stand-in model, 4 prompts are held only by the measuring tripwire after ADR-156 (10 before ADR-138), none with a person's name, [pii-recall.md](../evidence/pii-recall.md) §7.4; the one real-model run on them, before those fixes, let close copies of one synthetic name and one plate reach the model and was not repeated, [near-real-data.md](../evidence/near-real-data.md), W196; on plan B's synthetic medical documents, since ADR-181 and ADR-183 (2026-12-20) hospital identifiers are tokenised, but 3 IP numbers one edit away, 2 of 30 diagnoses and 1 of 15 FIR injury texts still reach the injury summary prompt in clear, [near-real-data.md](../evidence/near-real-data.md) §6.5.1, §6.5.2, W317, W390, W393; spoken numbers in generated call transcripts: 0 of 380 in clear since ADR-182, while 1 written name and 1 injury text stay in clear and 12 of 320 calls are withheld for a person, §7.2, W322, W395) | Gateway name word list as a second check (ADR-040) | Anyone who can read the text (W21, W24, W27, W98, W196, W317, W390, W393, W395) |
| Demo identity and keys (prototype only) | Bearer tokens, pepper, vault key, document key | Files with mode 0600, git-ignored (`data/demo/`) | Whoever has the presenter's machine (W100) |

Apart from these, the design keeps tokens only in claims, facts, coverage results, chunks
and vectors, logs, traces, audit details, error messages and LLM prompts and replies.
Policy wordings are the insurer's standard text and are stored as written. The leak tests
seed the canaries of `eval/canaries.json` and assert none appears at any of those sinks
(see [evidence/README.md](../evidence/README.md)). Health data: a medical report is declared
at upload and its text is readable only by the injury handler; it is never indexed, and
investigation notes never reach a model at all (ADR-072, ADR-076, ADR-078). On synthetic
medical documents (plan B, ADR-164), since ADR-181 and ADR-183 (2026-12-20) UHID, IP, MLC and
registration numbers are tokenised as `medical.*` classes, and an undeclared scan that reads
as hospital paperwork is stored as a medical report (109 of 120 detected, 0 false positives on
880 non-medical documents). What remains: 3 IP numbers one edit away, 2 of 30 diagnoses and
1 of 15 FIR injury texts in clear in the injury summary prompt, and 1 IP number one edit away
in prompts, chunks and the embedder from one of the 11 undeclared documents the detector
missed ([near-real-data.md](../evidence/near-real-data.md) §6.5.1, §6.5.2; W317, W318, W390,
W391, W393). Any attached medical report, declared or detected, keeps a claim off fast_track
(ADR-183, `recommendation-v6`).

## 4. Target production architecture (designed only)

```mermaid
flowchart LR
  subgraph CH[Channels]
    WEB[Web claim form]
    MAIL[Email and call transcripts]
    GP[Garage portal]
    WB[Adjuster workbench, React with SSO]
  end
  subgraph AZ[Azure India region]
    APIM[API gateway and WAF]
    subgraph ZA[Zone A: clear data]
      INT[Intake service]
      ORIG[(Encrypted originals, object storage)]
      OCR[OCR workers]
      RED[Image redaction workers]
      TOK[Tokenisation service]
      VAULT[(Token vault)]
      REV[Unmask and unblur service]
    end
    subgraph ZB[Zone B: tokens only]
      DB[(PostgreSQL with pgvector: claims, facts, chunks)]
      Q[(Job queue: lease, retry, dead letter)]
      WK[Stage workers: extraction, coverage, damage, fraud, recommendation]
      GW[LLM gateway: check, hold, circuit breaker]
      EMB[Local embedding model]
      PAY[Payment workflow]
      AUD[(Audit log, hash chain)]
      OBS[OTLP traces, metrics, ops dashboard]
    end
    KV[Key Vault: pepper and keys]
    WORM[(WORM storage: audit checkpoints)]
  end
  OAI[OpenAI India inference residency, zero data retention]
  PAS[Policy administration system]
  BANK[Payment system]
  WEB --> APIM
  MAIL --> APIM
  GP --> APIM
  APIM -->|B1| INT
  INT --> ORIG
  INT --> OCR --> TOK
  INT -->|B3| RED --> DB
  INT -->|B2| TOK --> VAULT
  TOK --> DB
  INT --> Q
  Q --> WK
  WK --> GW -->|B4| OAI
  WK --> EMB
  WK --> DB
  PAS --> DB
  WB --> APIM
  APIM --> DB
  APIM --> PAY --> DB
  APIM -->|B5| REV --> VAULT
  REV --> ORIG
  PAY --> BANK
  WK -.-> OBS
  PAY -.-> OBS
  WK --> AUD
  PAY --> AUD
  AUD --> WORM
  KV -.-> TOK
  KV -.-> VAULT
  KV -.-> ORIG
```

| Component | Production design | Source |
|---|---|---|
| Hosting | Azure India regions (Central India, South India): compute, Azure Database for PostgreSQL with pgvector, object storage, Key Vault for the pepper and keys | ADR-019 |
| LLM | gpt-6-luna for every model stage, through OpenAI's India inference residency with zero data retention; the gateway is the only exit | ADR-010, ADR-003 |
| Embeddings | Local BAAI/bge-small-en-v1.5 (384 dimensions) on our own compute; vectors in pgvector next to the claim | ADR-004, ADR-039 |
| OCR | Self-hosted in zone A. Tesseract in the prototype; Azure Document Intelligence in India is a production candidate, availability and price to confirm | ADR-004, ADR-019 |
| Image redaction | OpenCV shape plate detector plus two trained plate models (LPD-YuNet through OpenCV, YOLOv9-t through ONNX Runtime; files committed with checksums); a photo is released only when a model vouches for a plate; small rows of text a text detector (PP-OCRv3) finds are blurred too; an unsure plate-model box larger than 0.059 of the photo does not count; Haar face cascades | ADR-055, ADR-056, ADR-137, ADR-157, ADR-160 |
| Images to the model | Only the redactor's output type, only for the damage stage. **Dependency, not confirmed:** under OpenAI's India data residency, image input needs extra approval from OpenAI ([business-case.md §2.5](business-case.md), S8). Image input was confirmed only on the standard API the prototype calls (ADR-010 Update of 2026-12-16); whether the residency project gets image input is not confirmed. Until it is, the in-India path for photos is a dependency of this design, not a fact (W155: the prototype does not use the residency path at all) | ADR-046; W155 |
| Identity | SSO (OIDC) with short-lived tokens; real sign-in and verified linking for garages and claimants. Claimant identity: the policyholder's registered contact read from the insurer's policy admin system, an OTP to it at first notice, and the out-of-band payee check to that contact (ADR-140, accepted, not built) | W5, W72, W100, W211 |
| Work queue | PostgreSQL job table (`SKIP LOCKED`) with a lease, retry count with backoff and a dead-letter list; the intake transaction enqueues the jobs, so nothing is lost between them; a worker that dies loses its lease and the job is taken again; external side effects (payout execution) stay idempotent | Project plan (not built); W33, W42, W113 |
| Audit | Append-only hash chain in the database plus periodic signed checkpoints of the chain head to WORM storage | ADR-015, W12 |
| Observability | OTLP exporter behind the same attribute allow-list; operations dashboard (pipeline health, queue depth, error rates, token use, cost) | ADR-079, W77, W91, W126 |
| Mocks replaced | Policy administration feed instead of `PUT /policy-schedules`; payment system instead of the settlement-service role writing a ledger row; notifications | [scope-matrix.md](scope-matrix.md) |

### 4.1 Scale: 4,000 claims a day, 40,000 after a catastrophe (designed only)

The load test ran once on 2026-12-15 against the real API
([evidence/load-test.md](../evidence/load-test.md); 1,000 claims in 10 minutes, one machine,
the synchronous design). Inputs it measured are marked [measured]; the rest of the figures
are arithmetic on stated assumptions.

- 40,000 claims a day is 0.46 claims a second on average; the PDF's load test (1,000
  claims in 10 minutes) is 1.67 a second, 3.6 times that average.
- **Bottleneck [measured in the load test]:** the first to fill was the 40 request threads
  (full from 14 s, 96% of the run, up to 98 requests waiting), then CPU (100%); OCR was
  last (6% of the run). The copilot's P95 was 17.43 s against 8 s although one model call
  took P95 4.04 s. Seen earlier, in the partial runs: OCR inside the upload
  request and model calls inside the stage request. In the 200-claim burst (partial, not
  the load test) a 2-page scan upload took p50 2.7 s / p95 3.3 s at 20 parallel clients
  (no single-upload baseline and no run at more clients was saved). JSON forms stayed at p50
  93 ms ([failure-sims.md](../evidence/failure-sims.md) section 3, W33). A hanging model
  provider held a worker thread for 181 s; 45 such requests at once stopped the whole API
  for about 3 minutes (section 1, W113). Since ADR-148 a hung call is held after 40.5 s, at
  most 32 calls hang at once and a breaker stops calls for 30 s after 3 failures; the re-run
  kept every probe under 0.08 s. The two were not compared under the same load.
- **Design response:** intake stores the encrypted original and returns; OCR, extraction,
  coverage and damage become jobs in the PostgreSQL job table above, each worker pool with
  its own concurrency limit, so a surge becomes a queue whose depth and drain time can be
  watched instead of slow requests. The gateway's per-call limit and circuit breaker are
  already built (ADR-148: 20 s an attempt and one retry, so a hung call is held after
  40.5 s as measured; 32 calls in flight). Several API processes behind a load balancer; PostgreSQL, not
  SQLite.
- **Concurrent OCR slots needed** = peak claims per second × OCR pages per claim × seconds
  per page ÷ target utilisation (the formula of BC §5.1). Two cases, on different inputs:
  - **Design figure (taken): 5 OCR workers** at the load-test level of 1.67 claims a second
    (2 at the 40,000-a-day average of 0.463), on the load test's **measured** inputs: 2.00
    pages a claim and 1.00 s a page (P50 under load on a saturated machine; 0.29 s alone),
    70% utilisation assumed → 1.67 × 2.00 × 1.00 ÷ 0.7 ≈ 4.8, so 5 [measured inputs,
    calculated; BC §5.1]. An upper estimate for dedicated workers, and only for 2-page claims.
  - **What-if, every input but one assumed: 7 OCR slots** if claims averaged 10 pages: 40,000
    claims a day with a peak factor of 3 (assumed) is 1.39 claims/s; 10 OCR pages per claim
    (assumed); 0.35 s per page (the 0.7 s 2-page synthetic scan above, an elapsed upload time
    on one laptop, not CPU time); 70% utilisation (assumed) → 1.39 × 10 × 0.35 ÷ 0.7 ≈ 7.
    Not the design figure; it shows how the count moves with pages per claim.
  Real scans and phone photos of documents will be slower than the synthetic page
  (untested), so either count is re-measured on real documents before sizing.
- **Documents of up to 100 pages:** the prototype refuses a PDF over 50 pages
  (`too_many_pages`, `app/intake/readers.py`) and an upload over 20 MB, and gives OCR 180 s
  per document, so a single 100-page PDF is not accepted today. Production: raise the page
  limit together with per-page OCR jobs; at the assumed 0.35 s a page, 100 pages are about
  35 s of OCR, spread over the slots above.
- **LLM capacity and cost (ADR-010's inputs were assumed; the load test measured them later):** ADR-010 assumed
  40,500 input and 5,100 output tokens per claim, which at its listed prices is about
  USD 0.0066 per claim, or USD 0.0073 if a 10% India-residency uplift applies: USD 264 to
  290 a day at 40,000 claims. The same assumption gives about 1.3 million tokens a minute
  on average at 40,000 a day, about 3.8 million at a peak factor of 3, and about 4.6
  million during the PDF's load test (100 claims a minute). ADR-010 cites the Launch
  tier's 10 million tokens a minute for Luna-class models; whether residency projects
  share these limits is open in ADR-010. ADR-010 also quotes the research's surge estimate
  of about 2.5 million tokens a minute. **Which figure is current:** the load test's
  measured 1.35 million tokens a minute at 100 claims a minute (below); ADR-010's 2.5 million
  and the 1.3 to 4.6 million above come from token use per claim assumed before anything
  was measured, so they are kept as the decision's inputs, not as the current estimate
  (ADR-010 is a record and is not edited). gpt-6-luna accepted the blurred photos in the real
  load test (1,003 damage calls). Token
  use is logged per call (ADR-108); cost is not computed by the prototype (W88). From the
  load test's measured tokens per stage, a claim is estimated at 13,491 tokens and 9.49 calls,
  assuming 2 copilot questions and 5% of a summary a claim (₹0.1846, on the fixture photos; with the
  damage tokens measured on public photos with prompt damage-v3 the cost is ₹0.2130 a claim,
  [evidence/damage-public.md](../evidence/damage-public.md)), under a third of ADR-010's
  assumed 45,600 tokens, and 949 requests and about 1.35 million tokens a minute at 100
  claims a minute [per-stage tokens measured; per-claim figures calculated on that assumption]. The account's limits, read on 2026-12-15, are
  30,000 requests and 180 million tokens a minute (shared with other users of the key,
  W141); the test's busiest minute used under 3% of either
  ([evidence/load-test-provider.md](../evidence/load-test-provider.md)). Cost, capacity and ROI are in
  [business-case.md](business-case.md); measured metrics in
  [evidence/metrics.md](../evidence/metrics.md).
- **Rule-based work does not need the model:** fraud rules, the recommendation and the
  reserve import nothing that reaches a model (RECOMMEND-DETERMINISTIC-NO-LLM). In the LLM
  outage simulation the recommendation answered `standard_review` with `stage_not_checked`
  while every model stage was held; the fraud check there had run before the outage was
  injected ([failure-sims.md](../evidence/failure-sims.md) section 1).

### 4.2 How the design meets each NFR (designed only)

| NFR | Design | Proof today |
|---|---|---|
| Latency: intake and extraction 3 min, coverage 5 min, copilot P95 8 s | Intake answers after storing the original; OCR and extraction jobs start at once; budget per claim: OCR under 1 min for a typical claim, extraction 1 min, coverage 2 min, each with its own deadline and the claim shown as waiting until done. The copilot answers from stored facts and tools, with a run deadline and at most five model calls | Measured in the load test ([evidence/load-test.md](../evidence/load-test.md), one machine, synchronous design): intake and extraction P95 114.86 s and coverage P95 121.34 s, **met**; copilot P95 17.43 s, **not met** (W139). Measured at 14357e9, before ADR-148's 20 s copilot budget; not re-measured |
| Scale: 6 million policies, 1,500 concurrent users | Policies are reference rows keyed by token, indexed; search is per claim (pgvector, an HNSW index when cross-claim search is added, W41); stateless API instances scaled out behind a load balancer; connection pooling | None |
| Scale: 100+ alert and rule types | Each rule is a function with a code, a version and its own tests, run by the fraud-check job; rule results stored per run with the rule version (as `fraud_checks` already does for the four rules) | Four rules built (photo reuse with same-garage links, inflated estimate, payee change before settlement, an account or phone shared with other people's claims); an investigator dismisses a signal with a reason code, and an open signal holds a payout at execution (ADR-155) |
| Availability 99.9% | Several API instances and workers; managed PostgreSQL with a standby; the queue keeps intake independent of OCR and the model | None (W128) |
| Recoverability: rollback in 15 min, affected claims reprocessed | Every release is a versioned artefact (code, prompts, wording index, recogniser rules); rollback is redeploying the previous one. Coverage runs store the wording version and the prompt version, and recommendation runs the rule version, so affected claims can be found by query, but only if the prompt version was changed by hand: in the drill it was not, and affected claims were found by the stored condition statement and the deploy window instead (W133; production stamps a computed hash); extraction replaces its facts on a re-run and damage results are not stored (W57), so those stages need run history added before every affected claim can be identified | [evidence/drill.md](../evidence/drill.md): one coverage catalogue release rolled back in 10 s, 7 affected claims reprocessed and verified, on a local database with a stand-in model |
| Observability | OTLP traces with a claim id on every span so one claim's intake, OCR, stages, approval and payment join into one view; metrics from the audit and run tables; dashboard | Traces in the database, joined by claim id, with a log view; an AI monitoring view computed from the spans and audit rows (model calls, tokens, cost, latency, holds, abstentions, denials, PSI drift; ADR-127, docs/ai-monitoring-alerts.md); a claims operations view from the claim, run, payment, payee, investigation and audit tables (queues, holds by code, cycle times, recommendation mix, approvals by level; ADR-180, E39); no export or alert delivery (W91, W126, W169, W170, W384) |

**Copilot latency budget (designed, not measured).** The load test of 2026-12-15 (before
ADR-148) missed the copilot P95 target: 17.43 s against 8 s, 1,256 of 1,260 answered,
while a single copilot model call took P50 1.67 s and P95 4.04 s
([load-test.md](../evidence/load-test.md)). The time went to waiting for request threads
held by OCR and other model calls (W113), and to several calls in a row. The budget the
design sets for one question, none of it measured yet:

| Part | Design | Bound |
|---|---|---|
| Context | The claim's facts, coverage, reserve and signals precomputed by the stage jobs and read from stored rows, not fetched by the model turn by turn | no model call to gather context |
| Sequential model calls | A cap on calls in a row per question (today ADR-148 caps the whole run at 20 s, each turn at min(15 s, budget left)) | a fixed number, to be set from the measured per-call P95 (4.04 s); not set yet |
| Streaming | The first tokens shown as they arrive, so the adjuster sees the answer start before it ends | time to first token, not to the last |
| Worker pool | Copilot calls in their own pool and gateway slots, apart from OCR, extraction and damage jobs, so a surge of stage jobs cannot take the copilot's threads | copilot waits only for copilot calls |

Whether this meets P95 8 s is unknown until the load test is re-run on the job queue.

### 4.3 Requirement 2 items (designed; mostly not built)

What is built of each is in [scope-matrix.md](scope-matrix.md) §5; the column on the right says it in short.

| Item | Design | Built today |
|---|---|---|
| Multi-agent orchestration | Keep one copilot agent; the stages stay deterministic services sharing the claim record. Separate agents would be added only for a stage where an agent measurably beats the service on the evaluation set | Not in the product; one agent (ADR-075). Measured as an experiment (ADR-001, accepted 2026-12-19): a supervisor with specialist agents matched the fixed stages on the 53 eval claims over 3 real-model runs each (coverage 46 to 48 of 53 against 46 to 47), at about 1.9 times the cost and twice the time, and skipped the fraud check on 5 of 38 runs ([multi-agent-comparison.md](../evidence/multi-agent-comparison.md), W277) |
| Catastrophe mode | A surge flag per event (peril, region, dates) raises worker limits, puts claims of the event in their own queue, applies the same fast-track rule (ADR-060) and assigns claims to adjusters by open workload | Not built |
| Letter drafting | Templates for acknowledgement, document request and settlement letters, filled from stored facts; the model only rephrases; every letter passes the no-rejection check (W75) and waits for an adjuster's sign-off | Not built (W75) |
| LLM-as-judge | A judge prompt scores summaries and letters for faithfulness to the cited pages; calibrated on a human-graded sample before its score is trusted | Partly: a judge for copilot answers (ADR-133), run once with the real model on 2026-12-17: faithfulness 0.904, relevancy 0.982, abstain correct 191/196; its agreement with the calibration labels is below 0.8 for faithful (κ 0.77) and citation support (κ 0.60), so those scores are estimates ([llm-judge.md](../evidence/llm-judge.md) §2.2, §3.4; ADR-168); summaries and letters not judged |
| Fairness monitoring | Fast-track, referral and reserve-to-estimate rates by region, vehicle type and claimant age band, computed weekly from recommendation runs, with an alert on a gap beyond a set limit; age band would need a declared field the prototype does not hold | Not built; the AI monitoring view watches input drift on six features, not outcome rates by segment (ADR-127) |
| Feedback loop | Store each adjuster override of a recommendation, fact or coverage result with a reason code; review overrides monthly before any rule or prompt change, which then goes through the ai gate | Not built |
| Operations dashboard | Claim volume, cycle time, fast-track rate, referrals, payouts above authority, queue depth, error rates, token use and cost, from the audit, run and payment tables (W126) | Partly: the AI side (model calls, tokens, cost, latency, holds, drift; ADR-127) and the claims side (status and stage state, held items by code with the oldest age, cycle time P50/P95, fast-track and referral rates, approvals waiting by level, payouts above the adjuster's authority, payee changes and investigations waiting; ADR-180, E39); error rates are on the AI side; no alert delivery (W169), claim status never reaches paid (W383) |

### 4.4 Health data hosting and long-term retention (designed only)

Nothing in this subsection is built (W127).

- **Hosting of health data:** medical reports stay in zone A storage in the India region,
  encrypted with their own key in Key Vault, readable only through the injury-handler
  route (ADR-072). Their text is tokenised like other documents and is never indexed or
  chunked (ADR-076); a summary goes through the same gateway to OpenAI's India residency
  with zero data retention (ADR-010, ADR-019). Whether health data may go to an external
  processor at all, even tokenised and with zero retention, needs the client's DPDP and
  IRDAI legal reading before production; the fallback is a model hosted in our own Azure
  tenancy for the summary stage only.
- **Retention:** the retention period per record type (claim file, originals, medical
  reports, audit log, vault entries) is set by the insurer's records policy under IRDAI
  rules and the DPDP Act. The periods were not researched for this prototype; they are an
  open item for the client's compliance team. Design: originals and medical reports move
  to a cool storage tier after closure; the audit chain and its WORM checkpoints outlive
  the claim; erasure at the end of the period deletes the originals and, once no other
  claim still in retention uses the same token (tokens are deterministic and shared across
  claims), the vault entry, so tokens left in zone B point to nothing. Backups need the
  same deletion or an expiry within the period.
- **Backups and disaster recovery:** managed PostgreSQL point-in-time restore and
  geo-redundant storage within India; restore not designed in detail or tested (W128).

## 5. Prototype architecture (built)

```mermaid
flowchart LR
  subgraph LOCAL[One laptop, 127.0.0.1]
    UI[Web UI in web/: FastAPI, Jinja and HTMX, demo identity picker]
    subgraph API[FastAPI, one uvicorn process]
      AUTHZ[Authorisation per request]
      subgraph ZA[Zone A in process]
        INT[Intake: JSON form, email and transcript, PDF and scan, JPG]
        OCR[Tesseract OCR, in the request]
        RED[OpenCV redaction, in the request]
        TOK[Recognisers and tokeniser]
      end
      subgraph ZB[Zone B]
        ST[Stages on request: extraction, coverage, damage, search, copilot, summary]
        FR[Fraud rules]
        REC[Recommendation and reserve, no model]
        PAY[Payments and payee change]
        GW[LLM gateway]
        EMB[fastembed bge-small, local]
        TR[In-house tracer, trace tables]
        LOG[Allow-listed logs]
      end
    end
    DB[(SQLite: demo and fast tests. PostgreSQL 16 with pgvector: CI and make check-pg)]
    ENV[data/demo: tokens and keys, mode 0600]
  end
  OAI["OpenAI API, standard, only with OPENAI_API_KEY"]
  UI --> AUTHZ
  AUTHZ -->|B1| INT
  AUTHZ --> ST
  AUTHZ --> FR
  AUTHZ --> REC
  AUTHZ --> PAY
  AUTHZ -->|B5 reveal| DB
  INT --> OCR --> TOK
  INT -->|B3| RED
  TOK -->|B2| DB
  RED --> DB
  ST --> GW -->|B4| OAI
  ST --> EMB
  ST --> DB
  ST -.-> TR
  ST -.-> LOG
  FR --> DB
  REC --> DB
  PAY --> DB
  ENV -.-> API
```

- **Runs as:** `make demo` (ADR-142): one command that re-seeds the demo data, starts the API
  and the web UI on 127.0.0.1 and prints the URL; underneath it runs `scripts.demo.seed`,
  `scripts.demo.serve` and the web UI (`web.serve`, port 8700, ADR-151), which can also be
  started by hand (README). The web UI is the only UI since ADR-169.
  Graders get the same demo as a Docker Compose stack (`docker-compose.demo.yml`, ADR-153). `make demo-check` walks the demo scenes over HTTP (E26). Stages run synchronously inside the HTTP request when a person presses the
  button (ADR-034); there is no queue and no worker.
- **Model:** the gateway calls the standard OpenAI API with synthetic, pseudonymised data
  when `OPENAI_API_KEY` is set; without it every model stage is held `llm_unavailable` and
  stores nothing (W102). Tests and CI replace only the transport behind the gateway's
  checks (ADR-003); the ai gate replays recorded real-model replies offline (ADR-090).
- **Identity:** hashed bearer tokens, no expiry (W5); the web UI's account menu picks a
  seeded demo user (ADR-097, W100, W265).

## 6. Differences between production and prototype

| Area | Target production | Prototype | Gap tracked in |
|---|---|---|---|
| Hosting | Azure India, managed PostgreSQL, Key Vault | One laptop; SQLite for the demo, PostgreSQL 16 + pgvector in CI | W128 |
| Processing | Job queue with lease, retry, dead letter; worker pools | Synchronous in the request; OCR in the upload request; stages on button press | W33, W42, W113 |
| LLM endpoint | OpenAI India residency, zero data retention, circuit breaker, per-call deadline | Standard OpenAI API; 20 s timeout, 1 retry, circuit breaker and 32 call slots in one process (ADR-148) | ADR-010, ADR-148, W113 |
| Identity | SSO (OIDC), short-lived tokens, verified party linking; claimant checked against the policy admin system's registered contact | Hashed bearer tokens, no expiry; demo picker; a claimant whose intake phone or account is not the policyholder's on the schedule is kept off fast track (ADR-154), but nothing holds a payout to them after a normal approval, and the out-of-band call goes to the phone given at intake | W5, W72, W100, W211 |
| Keys | Key Vault, rotation | Environment variables; demo keys in a 0600 file | W9, W100 |
| Audit integrity | Hash chain plus signed WORM checkpoints | Hash chain in the same database | W12 |
| Tracing and dashboards | OTLP export, ops dashboard, claims metrics | In-house tracer, spans in the database, trace log view, AI monitoring view (ADR-127), claims operations view (ADR-180); no alert delivery, no exporter | W77, W91, W126, W169, W170, W384 |
| Schema changes | Migrations | `create_all`, a schema change needs a fresh database | W19 |
| Concurrency proof | Tested with concurrent PostgreSQL connections | Claim lock; race tests in one connection; full suite on PostgreSQL in CI | W2, W71 |
| External systems | Policy admin feed, payment system, garage portal, notifications | `PUT /policy-schedules`, settlement-service role writing a ledger row, garage role on the API, no notifications | [scope-matrix.md](scope-matrix.md) |
| Committee approval | Two or more members above ₹25 lakh | One user with the `committee` role | W6 |
| Retention and erasure | Policy per record type, erasure | None | W127 |

## 7. Data flow from intake to payout

```mermaid
flowchart TD
  A[Claim arrives: JSON form, email or transcript, PDF or scan, photo] --> B{Same Idempotency-Key?}
  B -- yes --> B1[Replay the first answer: one claim]
  B -- no --> C[Store original encrypted, OCR scans, tokenise text, redact photos]
  C --> D{Linked to a claim?}
  D -- by claim id or content --> E[Attach to the claim, one claim per incident]
  D -- no --> E1[Wait for review: a document never opens a claim]
  E --> F[Fraud rules: photo reuse, inflated estimate, payee change, shared account or phone]
  E --> G[Extraction via gateway: facts with confidence, below 0.8 to a person]
  G --> H[Coverage via gateway: each condition met, not met or unclear, with clause and evidence]
  E --> I[Damage via gateway: redacted photos only]
  F --> J[Recommendation and reserve, deterministic]
  H --> J
  I --> J
  J --> K{Fast track, standard review or refer to investigation}
  K --> L[Adjuster or copilot proposes payout]
  L --> M{Approver: not the requester, authority limit covers the claim's committed total}
  M -- above limit --> M1[Routed to the next level]
  M1 --> M
  M -- approved --> N[Execute: re-read state, refuse on open investigation, open fraud signal, payee change or changed terms]
  N --> O[Paid once, ledger row, audit event]
```

Edges marked B1 to B5 cross the trust boundaries of section 2. Requests, approvals,
executions, reveals and refusals at the authorisation and payment checks write audit rows;
plain reads of claim lists and request-validation errors (422) do not (see
[exceptions-and-limitations.md](exceptions-and-limitations.md) §1, Compliance). The claim
status has no
rejection value (ADR-008); a recommendation that cannot see a stage's result is never
`fast_track` (ADR-060), nor is one with an attached document nobody read (ADR-154) or whose
text intake withheld (ADR-167), or with a claimant not shown to be the policyholder
(ADR-154). The authority limit, the approval route and the reserve apply to the claim's
committed total, not to one payment, so splitting a payout does not split the controls
(ADR-166).

A supplementary document added later (ADR-175) enters at intake like any other: the web UI's
`POST /claims/{claim_id}/supplement` posts the PDF to `POST /intake/documents` and then reruns
extraction, coverage, the fraud check and the recommendation through the API (edges E → G, H,
F → J); a held stage stops the chain and the recommendation is recomputed to show it (W376, W379).

### 7.1 First notice before the estimate and payee (designed only)

Not built; ADR-131 and ADR-132 are proposed and wait for the owner. The flow above is what
runs today, where the form carries the estimate and payee at intake.

```mermaid
flowchart TD
  A[First notice: dates, channel, incident, policy and registration as declared, reporter contact] --> B[Claim id at once; estimate and payee missing]
  B --> C[Itemised estimate arrives as a document with the claim id]
  B --> D[Payee requested, verified out of band by someone else, approved by a third person]
  C --> E[Reserve and recommendation as today]
  B -. no itemised estimate .-> E1[Reserve not computed: standard review, never fast track]
  E --> F[Payout proposed: refused while no estimate is declared]
  D --> G
  F --> G{Approver: refused while no payee is in force; authority, binding and holds as today}
  G -- approved --> H[Execute: re-read state as today]
```

No field is filled with zero or a placeholder account; a missing value stays missing and
each step that needs it refuses with a reason code, audited. Every red-line-3 control of the
flow above stays as it is (ADR-132 lists them).

## 8. Model and hosting choices, with trade-offs

| Decision | Chosen | Main alternative | Trade-off accepted |
|---|---|---|---|
| ADR-010 | gpt-6-luna for every stage, official OpenAI API | Stronger and smaller model per stage | In-country inference and low price over coverage-reasoning strength; a stage that misses its threshold stays `unclear` and goes to a person. Coverage agreement 0.887 (47/53) per claim on the 2026-12-15 recording, after the fix (W108; 0.774 before), and 0.736 (103/140) per condition, every miss `unclear` against `met` ([metrics.md](../evidence/metrics.md) §1.2, W387); 46 to 47 of 53 in three later real-model runs, one of which fast-tracked a claim labelled not met ([multi-agent-comparison.md](../evidence/multi-agent-comparison.md)); 0.556 on the 160 near-real claims (0.767 without holds), with 5 claims labelled not met answered met ([near-real-data.md](../evidence/near-real-data.md)). Errors are not all on the safe side; the payout still needs approval |
| ADR-019 | Azure India + OpenAI India residency | AWS Bedrock India profiles | Two vendors to contract with; residency terms "as announced" (secondary source) |
| ADR-003 | One gateway, fail closed, transport swapped in tests | Mock at HTTP level, settings flag | False-positive holds send work to people (W37, W87) |
| ADR-004 | Local Tesseract and local embeddings, pgvector | Cloud OCR and embedding APIs | Weaker OCR on noisy scans; one database to protect |
| ADR-039 | fastembed + bge-small-en-v1.5 (MIT, 384 dims) | sentence-transformers with torch | Lighter image. Retrieval measured offline with this embedder (E35, [retrieval-eval.md](../evidence/retrieval-eval.md)): per claim every ranker returns every chunk at Top-5, so the eval set cannot tell rankers apart (W350); pooled across claims vector Recall@5 89% on 20 agent-written queries (W351); no adjuster-labelled measure yet (W41) |
| ADR-046 | Images only as the redactor's type, damage stage only | Content parts in messages | One exit kept; vision only where needed |
| ADR-056 | Rule-based plate detector, Haar face cascades | Trained plate model, text detector | No model files; tuned on 12 synthetic photos (W55); face miss rate unmeasured (W48). Amended by ADR-137 |
| ADR-137 | Two trained plate models beside the shape detector; release only when a model vouches for a plate | Hold every stray box; a text reader; one model only | 2 of 902 test plates sent sharp at the time (W199); model provenance (W200); more blurred, slower (W201) |
| ADR-157, ADR-160 | Small text rows blurred too (PP-OCRv3); an unsure plate-model box above 0.059 of the photo does not count | A stronger plate model (surveyed, not adopted, ADR-159) | 0 of 902 test plates sent sharp, measured once on the split the decisions used; 5 on the valid split and 16 small plates on train still sharp (W288); 86 of 882 test photos held; labelled damage under the blur on 163 close-ups 68% → 20% ([plates-real.md](../evidence/plates-real.md), [blur-damage-tradeoff.md](../evidence/blur-damage-tradeoff.md)) |

Single agent, not multi-agent: the copilot is one agent with six tools run as the calling
user (ADR-075); the stages are logical roles in one service. Multi-agent orchestration is
Requirement 2; a supervisor with specialist agents was measured as an experiment and not
adopted (ADR-001, accepted 2026-12-19; [multi-agent-comparison.md](../evidence/multi-agent-comparison.md)), and the
rest is designed only ([scope-matrix.md](scope-matrix.md)).
