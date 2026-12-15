# Load test: catastrophe surge

The PDF asks for at least 1,000 claims with documents in 10 minutes with at least 50
adjusters using the copilot, the latency and error figures, the first bottleneck, and a
strategy for 40,000 claims a day. `loadtest/` does the run and writes this file.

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

## Results: REHEARSAL, NOT A MEASUREMENT

**The model was a stand-in that only waits.** Model latencies, token counts and costs below are assumptions (`loadtest/fake.py`); none of them is a performance or cost result, and the pass/fail column does not say how the system performs. The embedder was also a stand-in. What the rehearsal can show is that the harness works, what OCR and the database do under this load, and the way requests wait; how full the request threads are depends on the model's latency, which is assumed here. The owner's real run replaces this section.

Run started 2026-12-14T19:49:34 UTC at commit aa57833. Darwin 25.5.0 arm64, 8 CPUs, 16 GB, Python 3.13.13, database sqlite, uvicorn with 1 process(es); the load generator ran on the same machine. Raw numbers: `evidence/load-test/fake`.

Plan: 1,000 claims in 600 s, each with an email, a photo, a two-page scan and an estimate; 50 adjusters; 60 pipeline clients; damage on 100% of claims.

### Throughput and backlog

| Measure | Value |
|---|---|
| Claims planned / arrived | 1,000 / 1,000 |
| Accepted by intake (within the window) | 1,000 (1,000) |
| Fully processed (within the window) | 1,000 (976) |
| Processed claims a minute | 98.0 |
| Requests a second | 22.0 |
| Backlog catch-up after the window, s | 12.2 |
| Error rate (4xx, 5xx, no answer) | 0.00% |
| Held rate (202, nothing stored) | 0.00% |

Open claims over time:

| Second | Arrived | Processed | Open |
|---|---|---|---|
| 30 | 51 | 25 | 26 |
| 60 | 101 | 80 | 21 |
| 90 | 151 | 126 | 25 |
| 120 | 201 | 179 | 22 |
| 150 | 251 | 228 | 23 |
| 180 | 301 | 277 | 24 |
| 210 | 351 | 327 | 24 |
| 240 | 401 | 378 | 23 |
| 270 | 451 | 428 | 23 |
| 300 | 501 | 476 | 25 |
| 330 | 551 | 528 | 23 |
| 360 | 601 | 579 | 22 |
| 390 | 651 | 629 | 22 |
| 420 | 701 | 676 | 25 |
| 450 | 751 | 729 | 22 |
| 480 | 801 | 777 | 24 |
| 510 | 851 | 826 | 25 |
| 540 | 901 | 879 | 22 |
| 570 | 951 | 928 | 23 |
| 600 | 1,000 | 976 | 24 |
| 630 | 1,000 | 1,000 | 0 |

### Latency per request, s

| Step | Requests | P50 | P95 | Max | Held | Errors |
|---|---|---|---|---|---|---|
| copilot | 1,751 | 4.64 | 5.95 | 6.40 | 0 | 0 |
| coverage | 1,000 | 4.58 | 6.26 | 6.59 | 0 | 0 |
| damage | 1,000 | 3.66 | 4.86 | 5.24 | 0 | 0 |
| estimate | 1,000 | 0.01 | 0.04 | 0.48 | 0 | 0 |
| extraction | 1,000 | 4.58 | 5.84 | 6.39 | 0 | 0 |
| intake | 1,000 | 0.01 | 0.14 | 0.49 | 0 | 0 |
| list_claims | 184 | 0.01 | 0.10 | 0.24 | 0 | 0 |
| open_claim | 1,767 | 0.00 | 0.09 | 0.60 | 0 | 0 |
| open_coverage | 1,767 | 0.00 | 0.04 | 0.52 | 0 | 0 |
| upload_email | 1,000 | 0.01 | 0.08 | 0.56 | 0 | 0 |
| upload_photo | 1,000 | 0.01 | 0.10 | 0.68 | 0 | 0 |
| upload_scan | 1,000 | 0.68 | 0.81 | 1.45 | 0 | 0 |

`upload_scan` is OCR inside the upload request (W33).

### Time from claim arrival, s

| Stage | Claims | P50 | P95 | Max |
|---|---|---|---|---|
| Intake answered | 1,000 | 0.02 | 0.14 | 0.49 |
| Scan read (OCR done) | 1,000 | 0.74 | 1.09 | 2.03 |
| Wait for a pipeline client (the missing queue) | 1,000 | 0.05 | 0.15 | 0.56 |
| Extraction done | 1,000 | 5.42 | 6.78 | 7.91 |
| Coverage done | 1,000 | 10.04 | 12.14 | 13.33 |
| Damage done | 1,000 | 13.69 | 16.15 | 18.25 |
| First copilot answer | 990 | 18.96 | 21.97 | 25.15 |
| All stages done | 1,000 | 13.69 | 16.15 | 18.25 |

### Targets (rehearsal: not a verdict)

| Target | Limit, s | P95, s | Completed | Within limit | Verdict |
|---|---|---|---|---|---|
| Intake and extraction done, from claim arrival | 180 | 6.78 | 1,000 of 1,000 | 100.0% | (pass) |
| Coverage check done, from claim arrival | 300 | 12.14 | 1,000 of 1,000 | 100.0% | (pass) |
| Copilot answer (P95 target) | 8 | 5.95 | 1,751 of 1,751 | - | (pass) |

Each time starts when the claim was due to arrive, so it includes any wait for a client. Fewer than 95% completed is `not reached`, whatever the P95 of the rest.

### First bottleneck (rehearsal)

**request threads**, full from 164 s into the run. Every request but the upload's body read runs on Starlette's worker threads (40), and OCR (W33) and model calls (W42, W113) run inside the request. A thread waiting for Tesseract or the provider serves nobody else, so intake, reads and copilot questions queue behind it.

| Resource | First full at, s | Share of the run full | Calls refused |
|---|---|---|---|
| request threads | 164 | 15% | 0 |

Half of the time at least 36 request threads were busy and 35 model calls were in flight, each holding a thread.

Peaks: 40 busy request threads, 8 requests waiting for one, 2 of 15 database connections, 40 model calls and 3 OCR processes at once, CPU 71.3%, load 4.51.

### OCR

| Measure | Value |
|---|---|
| Pages read by OCR (failed) | 2,000 (0) |
| OCR pages per claim | 2.00 |
| Seconds a page, nothing else running | 0.30 |
| Seconds a page under load, P50 / P95 | 0.33 / 0.40 |

OCR workers = ceil(claims a second x pages a claim x seconds a page / 0.7), with the P50 under load and 0.7 utilisation [assumption]: **2** at this test's 1.67 claims/s and **1** at the 40,000-a-day average of 0.463 claims/s. A worker here is one Tesseract process with the cores it used.

### Tokens, calls and cost

Per run of a stage (warm-up included) (ESTIMATED, not measured):

| Stage | Runs | Calls | Input | Cached | Output | Rs per run |
|---|---|---|---|---|---|---|
| copilot | 1,754 | 2.02 | 1,479 | 0 | 605 | 0.0418 |
| coverage | 1,003 | 1.00 | 1,494 | 0 | 700 | 0.0463 |
| damage | 1,003 | 1.00 | 1,918 | 0 | 200 | 0.0270 |
| extraction | 1,003 | 2.00 | 1,130 | 0 | 1,000 | 0.0568 |
| summary | 3 | 1.00 | 2,096 | 0 | 800 | 0.0565 |

One claim = extraction + coverage + damage + 2 copilot questions + 5% of a summary [assumption].

| Measure | Value |
|---|---|
| Model calls a claim | 8.09 |
| Tokens a claim (input + output) | 10,755 |
| Share of calls retried | 0.00% |
| LLM cost a claim, Rs | 0.2165 |
| A year (1,460,000 claims), Rs | 316,148 |
| A disaster day (40,000 claims), Rs | 8,662 |
| This run, Rs | 204.00 |
| Rate needed at 100 claims a minute | 809 requests and 1,075,537 tokens a minute |

Prices: gpt-6-luna, Rs 9.27 input, 0.93 cached, 46.35 output per million tokens (business case 4.1, checked 2026-12-12). Add 10% if regional processing applies [unconfirmed]. Copilot turns are counted per question.

Model call time, s (ESTIMATED, not measured):

| Stage | Calls | P50 | P95 | Errors |
|---|---|---|---|---|
| copilot | 3,534 | 2.30 | 3.12 | 0 |
| coverage | 1,000 | 4.55 | 6.23 | 0 |
| damage | 1,000 | 3.45 | 4.66 | 0 |
| extraction | 2,000 | 2.26 | 3.11 | 0 |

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
