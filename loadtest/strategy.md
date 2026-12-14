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
