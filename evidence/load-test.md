# Load test: catastrophe surge

The PDF asks for at least 1,000 claims with documents in 10 minutes with at least 50
adjusters using the copilot, the latency and error figures, the first bottleneck, and a
strategy for 40,000 claims a day. `loadtest/` does the run and writes this file.

**Measured before ADR-148** (2026-12-16): the run below had no call slots, no circuit breaker
and no copilot time budget, and used the 60 s timeout with 2 retries. 40 model calls were in
flight at the peak, so the 32 slots would now hold some calls `llm_unavailable` instead of
letting them wait; how many is not measured (W243).

## Runbook (for the owner: the real run)

1. **Prerequisites**
   - `main` with the final prompts (after the eval PR), then `uv sync --frozen`.
   - Tesseract (`brew install tesseract`).
   - Docker Desktop running, `POSTGRES_PASSWORD` set in `.env`, then `make db-up`.
     The run creates and empties its own database `claims_loadtest`.
   - `OPENAI_API_KEY` exported in your shell. The first run downloads the embedding model.
   - Close other heavy programs: the API, OCR and the load generator share this machine.
2. **Run**

   ```bash
   uv run python -m loadtest.run --real
   ```

3. **How long:** the arrivals take 10 minutes; then it runs until the backlog is cleared,
   and stops at 45 minutes at the latest (`--max-minutes`).
4. **Estimated API cost:** see "Cost of one real run" below.
5. **Before you start, on the OpenAI dashboard** (Settings, then Limits): the usage tier and
   the requests-per-minute and tokens-per-minute limits of `gpt-6-luna`, and that the
   account has credit and no monthly budget below the estimate. After the run, note those
   limits next to the results: the report cannot read them.
6. **If it stops early** the report is still written from what was measured. A rate limit
   is a finding, not a failed run: the report says what was reached and why.

## Cost of one real run

**About US$2 (Rs 200); allow US$20.** An estimate, not a measurement: the call counts are
from the rehearsal with the stand-in model, the tokens are prompt characters / 4
plus assumed outputs, and the prices are business case 4.1 (gpt-6-luna, checked
2026-12-12).

| Part | Calls per run of the stage | Estimated Rs per run | In one real run |
|---|---|---|---|
| Extraction | 2 | 0.057 | 1,000 claims |
| Coverage | 1 | 0.043 | 1,000 claims |
| Damage (one photo) | 1 | 0.027 | 1,000 claims |
| Copilot question | 2 (up to 5) | 0.042 | about 1,800 in 10 minutes, more while the backlog clears |
| Injury summary | 1 | 0.057 | 3 (warm-up) |

The upper figure assumes three times the tokens and adjusters asking for the whole 45
minutes. At 100 claims a minute the same estimate gives about 700 requests and 1.1 million
tokens a minute, under the lowest published tier for gpt-6-luna (5,000 and 2,000,000).

## Results

Measured against the OpenAI API (gpt-6-luna).

Run started 2026-12-15T05:11:50 UTC at commit 14357e9. Darwin 25.5.0 arm64, 8 CPUs, 16 GB, Python 3.13.13, database postgresql, uvicorn with 1 process(es); the load generator ran on the same machine. Raw numbers: `evidence/load-test/real`.

Plan: 1,000 claims in 600 s, each with an email, a photo, a two-page scan and an estimate; 50 adjusters; 60 pipeline clients; damage on 100% of claims.

### Throughput and backlog

| Measure | Value |
|---|---|
| Claims planned / arrived | 1,000 / 1,000 |
| Accepted by intake (within the window) | 1,000 (891) |
| All stages handled, a held stage included (within the window) | 1,000 (801); 998 with every stage done, the extraction of 2 held by the gateway and sent to a person (W140) |
| Processed claims a minute | 83.4 |
| Requests a second | 16.6 |
| Backlog catch-up after the window, s | 119.8 |
| Error rate (4xx, 5xx, no answer) | 0.02% |
| Held rate (202, nothing stored) | 0.05% |

Open claims over time:

| Second | Arrived | Processed | Open |
|---|---|---|---|
| 30 | 51 | 12 | 39 |
| 60 | 101 | 56 | 45 |
| 90 | 151 | 105 | 46 |
| 120 | 201 | 157 | 44 |
| 150 | 251 | 205 | 46 |
| 180 | 301 | 252 | 49 |
| 210 | 351 | 302 | 49 |
| 240 | 401 | 340 | 61 |
| 270 | 451 | 376 | 75 |
| 300 | 501 | 419 | 82 |
| 330 | 551 | 454 | 97 |
| 360 | 601 | 493 | 108 |
| 390 | 651 | 536 | 115 |
| 420 | 701 | 580 | 121 |
| 450 | 751 | 625 | 126 |
| 480 | 801 | 663 | 138 |
| 510 | 851 | 696 | 155 |
| 540 | 901 | 728 | 173 |
| 570 | 951 | 764 | 187 |
| 600 | 1,000 | 801 | 199 |
| 630 | 1,000 | 841 | 159 |
| 660 | 1,000 | 882 | 118 |
| 690 | 1,000 | 926 | 74 |
| 720 | 1,000 | 1,000 | 0 |

### Latency per request, s

| Step | Requests | P50 | P95 | Max | Held | Errors |
|---|---|---|---|---|---|---|
| copilot | 1,260 | 10.86 | 17.43 | 30.40 | 4 | 0 |
| coverage | 1,000 | 6.48 | 9.17 | 10.86 | 0 | 0 |
| damage | 1,000 | 9.68 | 14.93 | 22.08 | 0 | 0 |
| estimate | 1,000 | 4.73 | 7.65 | 9.25 | 0 | 0 |
| extraction | 1,000 | 13.08 | 19.90 | 32.73 | 2 | 0 |
| intake | 1,000 | 4.67 | 7.69 | 9.57 | 0 | 0 |
| list_claims | 136 | 2.27 | 5.04 | 5.97 | 0 | 0 |
| open_claim | 1,270 | 2.29 | 5.28 | 6.91 | 0 | 2 |
| open_coverage | 1,270 | 2.31 | 5.31 | 7.03 | 0 | 0 |
| upload_email | 1,000 | 5.54 | 9.12 | 11.11 | 0 | 0 |
| upload_photo | 1,000 | 5.58 | 8.94 | 10.59 | 0 | 0 |
| upload_scan | 1,000 | 7.51 | 13.50 | 18.17 | 0 | 0 |

Held reasons: `{"copilot": {"llm_response_blocked": 4}, "extraction": {"llm_response_blocked": 2}}`.

`upload_scan` is OCR inside the upload request (W33).

### Time from claim arrival, s

| Stage | Claims | P50 | P95 | Max |
|---|---|---|---|---|
| Intake answered | 1,000 | 4.87 | 75.71 | 80.07 |
| Scan read (OCR done) | 1,000 | 25.52 | 96.94 | 99.89 |
| Wait for a pipeline client (the missing queue) | 1,000 | 4.77 | 7.69 | 9.38 |
| Extraction done | 998 | 46.47 | 114.86 | 119.06 |
| Coverage done | 1,000 | 53.20 | 121.34 | 126.17 |
| Damage done | 1,000 | 64.81 | 131.37 | 135.84 |
| First copilot answer | 964 | 86.39 | 152.26 | 164.24 |
| All stages done | 1,000 | 64.81 | 131.37 | 135.84 |

### Targets

| Target | Limit, s | P95, s | Completed | Within limit | Verdict |
|---|---|---|---|---|---|
| Intake and extraction done, from claim arrival | 180 | 114.86 | 998 of 1,000 | 99.8% | pass |
| Coverage check done, from claim arrival | 300 | 121.34 | 1,000 of 1,000 | 100.0% | pass |
| Copilot answer (P95 target) | 8 | 17.43 | 1,256 of 1,260 | - | fail |

Each time starts when the claim was due to arrive, so it includes any wait for a client. Fewer than 95% completed is `not reached`, whatever the P95 of the rest.

### First bottleneck

**request threads**, full from 14 s into the run. Every request but the upload's body read runs on Starlette's worker threads (40), and OCR (W33) and model calls (W42, W113) run inside the request. A thread waiting for Tesseract or the provider serves nobody else, so intake, reads and copilot questions queue behind it.

| Resource | First full at, s | Share of the run full | Calls refused |
|---|---|---|---|
| request threads | 14 | 96% | 0 |
| CPU | 268 | 62% | 0 |
| OCR (one Tesseract per core or more) | 479 | 6% | 0 |

Half of the time at least 40 request threads were busy and 29 model calls were in flight, each holding a thread.

Peaks: 40 busy request threads, 98 requests waiting for one, 13 of 15 database connections, 40 model calls and 12 OCR processes at once, CPU 100.0%, load 48.53.

### OCR

| Measure | Value |
|---|---|
| Pages read by OCR (failed) | 2,000 (0) |
| OCR pages per claim | 2.00 |
| Seconds a page, nothing else running | 0.29 |
| Seconds a page under load, P50 / P95 | 1.00 / 2.61 |

OCR workers = ceil(claims a second x pages a claim x seconds a page / 0.7), with the P50 under load and 0.7 utilisation [assumption]: **5** at this test's 1.67 claims/s, **1** at the normal average of 0.046 claims/s and **2** at the 40,000-a-day average of 0.463 claims/s. A worker here is one Tesseract process with the cores it used.

### Tokens, calls and cost

Per run of a stage (warm-up included):

| Stage | Runs | Calls | Input | Cached | Output | Rs per run |
|---|---|---|---|---|---|---|
| copilot | 1,259 | 2.72 | 3,526 | 1,028 | 348 | 0.0402 |
| coverage | 1,003 | 1.00 | 2,129 | 0 | 250 | 0.0313 |
| damage | 1,003 | 1.00 | 890 | 0 | 319 | 0.0231 |
| extraction | 1,001 | 2.00 | 1,212 | 0 | 781 | 0.0474 |
| summary | 3 | 1.00 | 2,757 | 0 | 476 | 0.0476 |

One claim = extraction + coverage + damage + 2 copilot questions + 5% of a summary [assumption].

| Measure | Value |
|---|---|
| Model calls a claim | 9.49 |
| Tokens a claim (input + output) | 13,491 |
| Share of calls retried | 0.00% |
| LLM cost a claim, Rs | 0.1846 |
| A year (1,460,000 claims), Rs | 269,578 |
| A disaster day (40,000 claims), Rs | 7,386 |
| This run, Rs | 152.81 |
| Rate needed at 100 claims a minute | 949 requests and 1,349,107 tokens a minute |

Prices: gpt-6-luna, Rs 9.27 input, 0.93 cached, 46.35 output per million tokens (business case 4.1, checked 2026-12-12). Add 10% if regional processing applies [unconfirmed]. Copilot turns are counted per question.

Model call time, s:

| Stage | Calls | P50 | P95 | Errors |
|---|---|---|---|---|
| copilot | 3,417 | 1.67 | 4.04 | 0 |
| coverage | 1,000 | 2.50 | 3.25 | 0 |
| damage | 1,000 | 3.43 | 4.97 | 0 |
| extraction | 1,998 | 3.52 | 7.89 | 0 |

### Strategy for 40,000 claims a day after a catastrophe (designed, not built)

40,000 a day is 0.463 claims a second on average; a catastrophe does not arrive evenly, and
this test's 1,000 in 10 minutes is 3.6 times that average. None of the following exists in
the prototype today. It is the design of PLAN.md 2.6, answering what was measured: OCR
inside the upload request (W33) and model calls inside the request thread (W113).

1. **Accept, then process.** Intake stores the claim and its documents and adds jobs in the
   same transaction (PostgreSQL job table, `SKIP LOCKED`), then answers. A burst lengthens
   the queue instead of slowing intake or losing claims.
2. **Separate worker pools** for OCR, model stages and redaction, each with its own
   concurrency limit and scaled on queue age. OCR workers by the formula above; model
   workers capped below the provider's rate limit (requests and tokens a minute), so the
   limit is met by waiting, not by refused calls.
3. **Leases, retries with backoff, dead-letter.** A worker that dies releases its job; a job
   that keeps failing goes to a person. Payments stay idempotent.
4. **Short deadlines and a circuit breaker** on the provider: stop calling during an outage,
   keep jobs queued, resume when it answers again. Nothing is decided meanwhile.
5. **Triage the queue.** Injury and large-reserve claims first; flood claims that need no
   model call do not wait behind ones that do.
6. **Keep people's requests apart.** The adjusters' copilot gets its own limit and its own
   share of the rate limit, so a backlog never makes a screen wait.
7. **Capacity beyond one machine:** more API and worker instances on PostgreSQL (with a
   larger pool or a pooler), and a higher usage tier agreed with the provider before the
   season, not during it.

### Leak scan

The server log and the recorded events were scanned for the canary values: 0 hits.
