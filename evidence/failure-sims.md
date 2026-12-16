# Failure simulations (M3): LLM outage, OCR outage, intake surge

Recorded 2026-12-14 (IST) against the system as built on main at 169435f, plus only the
simulation code and its tests from this branch (no app code changed). Every number below
was measured by the commands shown. The raw output of each run is kept next to this file
in `evidence/failure-sims/{llm,ocr,surge}.json`, with the start time (UTC) and the commit.

| Simulation | Command | Run started (UTC) | Commit |
|---|---|---|---|
| LLM outage | `uv run python -m scripts.sim llm --out evidence/failure-sims` | 2026-12-14T08:05:13 (before ADR-148); re-run 2026-12-16T14:31:17 (after) | 70c73a9; d7eefc8 |
| OCR outage | `uv run python -m scripts.sim ocr --out evidence/failure-sims` | 2026-12-14T08:18:04 | e343a3a (fixes the hang injection, see note) |
| Intake surge | `uv run python -m scripts.sim surge --out evidence/failure-sims` | 2026-12-14T08:17:32 | 70c73a9 |

All three: `make sim` (about 8 minutes; `make sim SIM_ARGS=--skip-hang` skips the hangs).
Machine: a MacBook with 8 CPUs, macOS 26.5.2, Python 3.13.13, Tesseract 5.5.5, SQLite.
The simulations bind 127.0.0.1 only and never call OpenAI: the model is either the tests'
stand-in transport (`tests/support/llm.FakeLLM`) told to fail, or the gateway's own
`OpenAITransport` (the real OpenAI client with the gateway's timeout and retries)
pointed by `OPENAI_BASE_URL` at a stub server on 127.0.0.1. The 2026-12-14 runs changed no
app code. Section 1 was run again on 2026-12-16 after ADR-148 changed the gateway (20 s an
attempt, 1 retry, a circuit breaker, 32 call slots); `llm.json` is that re-run, and the
first run's numbers are kept in the text as "before".

Safety properties are asserted by tests that run in `make check` (no socket needed):
`tests/integration/test_llm_outage_sim.py`, `test_ocr_outage_sim.py`, `test_surge_sim.py`.
They use the canaries of `eval/canaries.json` as the sensitive data and scan every log
record, every API response and every audit row of the run for them.

Note on the OCR run: the first full run (at 70c73a9) had a broken "hang" injection (the
fake Tesseract called `sleep` with a PATH that held only the fake, so it exited at once
and the scan failed in 0.18 s instead of hanging). Fixed in e343a3a and the OCR simulation
re-run; `ocr.json` is that re-run.

## 1. LLM outage

**Injected.** Part A: the model transport raises `TimeoutError` on every call, for every
stage. Part B: the real OpenAI client, built by the gateway, against a stub that (a)
answers 503, (b) refuses the connection, (c) accepts and never answers.

**Part A: what the system does** (claim CL-30418 with an email, a photo, the garage
estimate, wording, policy schedule and fraud check, then every model stage run once):

| Call | Answer | Stored |
|---|---|---|
| `POST /claims/{id}/extraction` | 202 `held`, `llm_unavailable` | no facts (0) |
| `POST /claims/{id}/coverage` | 202 `held`, `llm_unavailable` | no result (`GET .../coverage` → 404) |
| `POST /claims/{id}/damage` | 202 `held`, `llm_unavailable` | nothing |
| `POST /claims/{id}/copilot` | 202 `held`, `llm_unavailable`, answer null, 0 tool calls, 0 proposals | nothing |
| `POST /claims/{id}/search` | 200 `completed` | (search uses the local embedder, not the model, so it still works) |
| `POST /claims/{id}/recommendation` | 200 `standard_review`; stages extraction, coverage, damage `held`, fraud `completed`; reason `stage_not_checked` | one recommendation run |

- Audit: one `*.held` row each for extraction, coverage, damage and copilot, reason
  `llm_unavailable`. Logs: `llm.held` and the four `*.held` events, codes only.
- No payment request, no `payment.*` audit row; claim status stays `received`.
  Nothing is rejected (no rejection value exists, red line 2).
- Before ADR-148, 4 model calls were attempted. After it, 3: the third failure opened the
  circuit breaker, so the copilot was held without calling the model. Each held in under
  30 ms in process (the fake fails at once).
- **Recovery:** nothing re-runs on its own (the held rows are unchanged until someone acts).
  The breaker stays open for 30 s, then lets one call through; the simulation moves its
  clock past the 30 s. When the model is back and the adjuster presses the buttons again,
  the first call closes the breaker, and extraction and
  coverage complete (200); the recommendation then shows those stages `completed` and
  damage still `held` (it was not re-run), so it stays `standard_review`. Still no payment.
- **Leak scan:** 101 texts (log records, responses, audit rows): 0 canary hits (98 before).

**What a person sees:** in the workbench each model panel says the run was held with
`llm_unavailable` and shows nothing from it (W102 checked this in the browser); the
recommendation is `standard_review` with "stage not checked", i.e. the claim waits for a
person. The copilot answers nothing and proposes nothing.

**Part B: how long a failure takes.** Before: timeout 60 s, 2 retries. After ADR-148:
20 s, 1 retry, breaker after 3 failures in a row.

| Outage | Before: time to the hold (attempts) | After (attempts) |
|---|---|---|
| 503 from the provider | 1.80 s (3) | 1.02 s (2) |
| Connection refused | 1.43 s | 0.49 s |
| Provider hangs, one gateway call | 181.42 s (3) | 40.51 s (2) |
| Provider hangs, `POST /claims/{id}/extraction` (one email on the claim) | 181.36 s → 202 `held` (3) | 40.54 s → 202 `held` (2) |

**Part B: the breaker** (new, after ADR-148): three hung calls at once failed after
40.47 s and opened it. The next call was held in 0.9 ms with `CircuitOpen` and the stub saw
no attempt. Once the stub answered again, the first completed call came 30.1 s later (the
open time); 30 calls in between were held at once. The probe closed the breaker.

**Part B: what a hang does to the rest of the API** (uvicorn, one process, as the demo
runs it): 45 extraction requests at once on one claim, while a probe lists claims and
submits a new claim every 5 s (30 s client timeout).

*Before ADR-148 (2026-12-14):*

- All 45 extraction requests ended 202 `held`; the first 40 after 181.4 s, the last 5
  after 362.8 s (they waited for a worker thread, then hung for their own 180 s). The stub
  saw 135 attempts (45 × 3).
- **For the first three minutes the whole API stopped answering:** the probes at 2 s, 32 s,
  67 s, 97 s and 132 s all timed out after 30 s (listing claims and submitting a claim
  alike); the probe at 162 s was answered after 19.4 s (201), when the first 40 threads
  were freed at about 181 s. From 186 s on every probe answered in 10–20 ms, also while
  the last 5 extraction requests were still hanging. 6 of 78 probes were blocked or slower
  than 5 s.
- Why: sync routes run on Starlette's worker threads (40 by default). A hung model call
  held its thread for the full 181 s, so 40 hung calls took every thread and intake,
  reads and approvals waited behind them. The submit probe that waited (162 s) was stored
  (201). The two submit probes that timed out at the client (32 s and 97 s) were not
  checked against the database: they may have been stored once a thread was free, or never
  reached the route. A client that retries with the same Idempotency-Key gets one claim
  either way (ADR-016); the probe did not retry, so whether they were stored is unknown.

*After ADR-148 (2026-12-16, at d7eefc8):*

| Run | Extraction requests | Ended | Hung for | Stub attempts | Probes slower than 5 s | Slowest probe |
|---|---|---|---|---|---|---|
| 45 at once (as before) | 45 | 202 `held`, all | 32 for 40.5–40.8 s; 13 held in 0.8 s or less (no slot) | 64 (32 × 2) | 0 of 16 | 0.04 s |
| 45 at once, then 2 clicks a second for 90 s; slot wait 0.25 s | 225 | 202 `held`, all | at most 40.8 s | 68 | 0 of 44 | 0.08 s |
| the same, slot wait 0.5 s (the chosen value) | 225 | 202 `held`, all | at most 40.8 s | 68 | 0 of 44 | 0.05 s |
| the same, slot wait 2 s | 225 | 202 `held`, all | at most 42.2 s | 74 | 0 of 44 | 2.27 s |

- **The API kept answering.** At most 32 model calls hang at once, so at least 8 of the 40
  worker threads stay free for intake, reads and approvals. Calls past the 32nd wait
  0.5 s for a slot and are held `llm_unavailable` (`Saturated` in the log); after the
  breaker opens, calls are held at once (`CircuitOpen`). With a 2 s wait the waiting
  requests themselves hold threads long enough to slow a probe to 2.27 s; 0.25 s and 0.5 s
  did not differ.
- The provider saw 64 attempts instead of 135.

**What it proves.** A model outage never turns into a decision: every model stage is held
and stores nothing, the recommendation sends the claim to a person, no payment moves,
nothing is rejected, the copilot says nothing, and no canary reaches logs, responses or
audit rows. A fast-failing provider (503, refused) costs 0.5–1.0 s per call. After ADR-148
a hanging provider no longer stops the API: each hung call ends after about 40 s, at most
32 hang at once, and three failures in a row stop calls for 30 s.

**What it does not prove.** Not run against OpenAI itself (the stub imitates the failure
shapes; the real provider may fail differently, e.g. a slow stream: the 20 s limit is per
read, so a reply that drips a byte every few seconds is not bounded, W242). The click stream
is one claim and one stage on SQLite; how often the 32 slots turn away calls under the
real 1,000-claim surge was not measured (W243). Part A uses an
in-process fake, so its timings are not provider timings. The thread-pool result is for
one uvicorn process with default settings on SQLite; more workers raise the number of
hung calls needed, they do not remove the effect. The workbench screens were not driven
during the outage here (W102 covers that). Summaries were not run (they need the injury
handler and a medical report).

**Production fix.** Built (ADR-148): the per-call deadline (20 s, 1 retry), the circuit
breaker (3 failures, 30 s, one probe) and the 32-slot limit. Still designed only (PLAN.md
2.6): model calls leave the request, the click enqueues a run in the job table (lease,
retry with backoff, dead-letter) and returns at once, and when the breaker closes held runs
are retried from the queue instead of waiting for a person to click again. W113.

## 2. OCR outage

**Injected** (PATH of the process changed; the app finds Tesseract with `shutil.which`):
`missing` (no Tesseract), `crash` (a Tesseract that exits 1), `hang` (a Tesseract that
never answers). Each on a fresh app: a claim (JSON form), then an image-only scanned
estimate uploaded to it.

| | missing | crash | hang |
|---|---|---|---|
| Upload answer | 201, `pending`, attached | 201, `failed`, attached | 201, `failed`, attached |
| Upload took | 0.02 s | 3.21 s | 60.05 s (the per-image timeout) |
| Adjuster sees (list and document view) | `ocr_status: pending`, text null, no warning | `failed`, text null, no warning | `failed`, text null, no warning |
| Extraction afterwards | 200 `completed`, 0 model calls carried scan text | same | same |
| Recommendation | `standard_review` (`stage_not_checked`, `reserve_not_computed`) | same | same |
| Tesseract back, nobody acts | still `pending` | still `failed` | still `failed` |
| Same upload replayed (same Idempotency-Key) | 200, still `pending` | 200, still `failed` | 200, still `failed` |
| Same file sent again (new key) | 200, same document, now `done`, text available (0.19 s) | 200, same document, `done` | 200, same document, `done` (0.17 s) |
| Documents on the claim after resend | 1 | 1 | 1 |
| `document.reread` audit rows | 1 | 1 | 1 |
| Canary hits (logs, responses, audit) | 0 of 54 texts | 0 of 54 | 0 of 54 |

- Nothing is lost: the encrypted original is stored and the document is attached; the
  scan's text is never made up. A resend with a new key fills in the stored document
  (no duplicate). This holds for `failed` pages too, not only `pending` (W33 said pending).
- A replay with the same key returns the first answer and does not re-read: the client
  must send the file as a new upload.
- A hanging Tesseract holds the upload request for 60 s per image (up to 180 s per
  document).

**An unread scan does not stop a fast track** (measured, `unread_scan_on_a_clear_claim`):
a claim whose checks are all clear is `fast_track` (`all_checks_clear`). A scan uploaded
while Tesseract is missing makes extraction, coverage and fraud `stale`
(`standard_review`). After the adjuster re-runs the three (200 each), the claim is
`fast_track` / `all_checks_clear` again **while the scan is still unread** (text null,
`pending`). Extraction and coverage run over the pages that have text and say nothing of
the pages that do not. No payment is made by this (payouts still need approval, red line
3), but the recommendation that a person relies on ignores a document nobody has read.
Recorded as W112.

**Re-run after ADR-154 (2026-12-16, same scenario, `unread_scan_on_a_clear_claim`).** Before
the scan: `fast_track` / `all_checks_clear`. After the upload: `standard_review`
(`document_unread`, `stage_not_checked`; extraction, coverage and fraud `stale`). After the
three re-runs (200 each): `standard_review` with `document_unread` alone, citing the scan
with `ocr_status: pending`, while every stage is `completed` and the scan is still unread.
So the claim no longer fast-tracks on a document nobody has read (W112 fixed in the
recommendation). Sending the same file again with Tesseract back reads it (`done`), and
after the re-runs the claim can fast-track again
(`tests/acceptance/test_fast_track_guards.py`). Still true: extraction and coverage do not
name the pages they skipped.

**What it proves.** An OCR outage loses nothing, invents no text, leaks nothing, and is
recovered by resending the file; the adjuster can see `pending` or `failed` per document.

**What it does not prove.** The scan is synthetic (one typed page); real phone photos of
documents were not tried. Whether the workbench makes `pending`/`failed` prominent was
not checked in the browser. Only the "missing" and "crash" cases run in `make check`
(the hang takes 60 s).

**Production fix.** An OCR job per stored scan in the PLAN.md 2.6 queue: `pending` and
`failed` pages are re-tried by a worker with backoff and go to a dead-letter list for
staff after N tries, so nobody has to resend (designed, not built; W33). Until then, and
also with a queue: the recommendation treats a document with unread pages as an input not
yet checked (`standard_review`, reason naming the document), never as "no problem" (W112;
built, ADR-154).

## 3. Intake surge (burst on the synchronous design)

**Injected.** 200 claims by 20 parallel clients as fast as they go, over HTTP to uvicorn
(one process, 127.0.0.1, SQLite): each claim a JSON form (`POST /claims`); every second
claim then the generator's scanned claim pack for CL-30418 (image-only PDF, 2 pages, 363
KB, read by the real Tesseract inside the upload request; about 0.7 s alone); every tenth
claim form sent twice at the same moment with the same Idempotency-Key. Client timeout
120 s, up to 2 retries with the same key on errors (none were needed).

| | Claim forms | Scans |
|---|---|---|
| Requests | 220 (200 + 20 racing duplicates) | 100 |
| Answers | 200 × 201, 20 × 200 (replays) | 100 × 201 |
| Client errors / retries | 0 / 0 | 0 / 0 |
| Latency p50 / p95 / max | 92.8 / 336.2 / 871.6 ms | 2,714.6 / 3,307.5 / 3,779.2 ms |

- Whole burst: 15.01 s, 21.3 requests/s.
- **Reconciliation:** claim ids sent 200, stored 200, missing 0, unexpected 0; scans
  stored 100, claims missing their scan 0, claims with more than one scan 0; OCR status
  100 × `done`; audit rows `claim.received` 200, `document.received` 100. Nothing lost,
  nothing duplicated: each racing duplicate was answered as a replay of the first.
- Leak scan over 622 log records: 0 canary hits.
- Draft runs (same code before the final commit, not kept as evidence) at 50 parallel
  clients: claims p50 547 ms, scans p50 5,652 ms, p95 8,358 ms, max 9,101 ms, still 200/200
  stored and no duplicates. One of three draft runs at 20 clients logged 101
  `document.received` events for 100 stored scans and 100 audit rows: reading
  `app/intake/documents.py`, the event is logged inside the write transaction, so a first
  attempt rolled back by a constraint race (then retried, F04) leaves a log line without a
  row. Logs therefore cannot be reconciled one to one with rows under concurrency; the
  audit rows can (W122).

**What it proves.** At this size the synchronous intake loses and duplicates nothing,
idempotency holds under racing duplicates, and a scan's OCR cost lands on the upload
request: OCR concurrency is limited only by the worker threads, so scan latency grows
with load (p50 2.7 s at 20 clients, 5.7 s at 50 in a draft run) while JSON forms stay
fast.

**What it does not prove.** This is **not the 1,000-claim load test** of the PDF (`make
load`, owned by another session): 200 claims, one laptop, one process, SQLite (PostgreSQL
was not run). No model stages ran in the burst (extraction and coverage on 200 claims
under an outage is section 1's thread-pool result). Uploads of 20 MB, multi-page scans
over the 180 s OCR budget, and a server restart in the middle of the burst were not tried:
with no queue, a request in flight when the process dies is lost to the server and only
the client's retry with the same key recovers it (by design of the idempotency keys, not
measured here).

**Production fix.** Intake stores the original and returns at once; OCR, extraction and
coverage are jobs in the PLAN.md 2.6 table, so a burst becomes a backlog with a depth
that can be watched, not slow requests. Several API processes behind a load balancer and
PostgreSQL instead of SQLite. Designed, not built (W33, W42).

## Gaps recorded

- **W112 (new):** an unread scan (OCR `pending`/`failed`) does not stop extraction,
  coverage or a `fast_track` recommendation.
- **W113 (new; fixed by ADR-148 on 2026-12-16):** a hanging model provider held each
  request thread for 181 s; 40 hung calls stopped the whole API for about 3 minutes. After
  ADR-148 no probe was slower than 0.08 s at the chosen slot wait.
- **W33, W42 (updated)** with the measurements above.
- **W122 (new):** `document.received` is logged before commit, so a rolled-back attempt
  leaves a log line with no row (section 3).
