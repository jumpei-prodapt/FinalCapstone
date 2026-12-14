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
from a dry run of the harness with the stand-in model, the tokens are prompt characters / 4
plus assumed outputs, and the prices are business case 4.1 (gpt-6-luna, checked
2026-12-12).

| Part | Calls per run of the stage | Estimated Rs per run | In one real run |
|---|---|---|---|
| Extraction | 2 | 0.057 | 1,000 claims |
| Coverage | 1 | 0.043 | 1,000 claims |
| Damage (one photo) | 1 | 0.027 | 1,000 claims |
| Copilot question | 2 (up to 5) | 0.041 | about 1,600 in 10 minutes, more while the backlog clears |
| Injury summary | 1 | 0.057 | 3 (warm-up) |

The upper figure assumes three times the tokens and adjusters asking for the whole 45
minutes. At 100 claims a minute the same estimate gives about 700 requests and 1.1 million
tokens a minute, under the lowest published tier for gpt-6-luna (5,000 and 2,000,000).

## Results

**No run yet.** Neither the Locust rehearsal nor the real run has been made; no figure in
this file is a measurement.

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
