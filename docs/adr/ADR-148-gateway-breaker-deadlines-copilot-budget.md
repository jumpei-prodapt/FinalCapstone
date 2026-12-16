---
id: ADR-148
title: The gateway stops calling a failing provider (circuit breaker), bounds every model call (20 s an attempt, one retry, at most 32 calls in flight, a 0.5 s wait for a slot) and the copilot holds a question after 20 s; every stop is the existing llm_unavailable hold
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the llm-design session on 2026-12-16, after the decision advisor''s review relayed by the PM: "呼び出し条件は3回で良い。あとは全て承認" (the breaker opens after 3 failures in a row instead of 5; everything else approved)'
date: 2026-12-16
sources:
  - "evidence/failure-sims.md section 1, Part B (a hanging provider: 181.42 s to the hold, 3 attempts; 45 hung extraction requests stopped the whole API for about 3 minutes, 6 of 78 probes blocked or slower than 5 s), W113"
  - "evidence/load-test.md (copilot question P95 17.43 s against 8 s, W139; model call P95 by stage) and W88 (the copilot has no time budget)"
  - "command: python3 -c \"import csv,collections; r=list(csv.DictReader(open('evidence/load-test/real/model_calls.csv'))); d=collections.defaultdict(list); [d[x['stage']].append(float(x['seconds'])) for x in r]; print({k:(len(v),max(v)) for k,v in d.items()})\" (7,436 calls of the real run of 2026-12-15: slowest extraction 18.98 s, damage 10.28 s, copilot 13.52 s, coverage 5.87 s; 0 errors)"
  - "command: the same file, calls in flight at once (start = at - seconds): peak 40, the size of Starlette's worker-thread pool; more than 32 in flight for 248 s of the 821 s run (30.3%)"
  - "Fable decision advisor's review of this draft (as ADR-152, commit 0a2bad7), relayed by the PM on 2026-12-16: advice, not approval"
  - "app/llm/gateway.py (OPENAI_TIMEOUT_SECONDS 60, OPENAI_MAX_RETRIES 2, LLMHeld, _unavailable), app/copilot/agent.py (MAX_TURNS 5, MAX_TOOL_CALLS 20, ADR-085)"
  - "ADR-003 (the gateway fails closed), ADR-100 (the 120 s per-test limit, which every new limit stays well below), PLAN.md Day 1 (circuit breaker not built)"
  - "https://github.com/openai/openai-python#timeouts and #retries (per-client and per-request timeout and max_retries via with_options; the timeout is per attempt, httpx semantics; checked 2026-12-16)"
revisit_when: Model calls leave the request for a job queue (PLAN.md 2.6, W113), a second provider or model is added, the API runs with more than one process per host, or a re-measured load shows calls slower than 20 s
---

## Context

A hanging provider holds each request thread for 181 s (60 s timeout, 2 retries), and 40
hung calls take every worker thread: the whole API, intake and approvals included, stopped
for about 3 minutes in the simulation (W113). The copilot has no time budget (W88). The
gateway already fails closed: any provider error is `LLMHeld("llm_unavailable")` and the
stage stores nothing (ADR-003). What is missing is how fast it fails and that it keeps
calling a provider that is down.

## Options

1. **Shorter SDK timeout only** (20 s an attempt, 1 retry). Three lines. A hang holds after
   about 41 s instead of 181 s, but 40 hung calls still stop the API for those 41 s, and
   every new click waits 41 s again for as long as the outage lasts.
2. **Option 1 plus a circuit breaker.** After the first wave, every call is held at once
   until the provider answers again. The first wave still stops the API for about 41 s.
3. **Option 2 plus a bulkhead (at most 32 model calls in flight) and a copilot budget.**
   The bulkhead caps calls in flight, not threads: a request beyond the 32nd still holds
   its thread while it waits for a slot, so if clicks keep coming during a hang the free
   threads shrink until the breaker opens (about 41 s). A short slot wait (0.5 s) keeps
   that drain small. Costs: under the measured load more than 32 calls were in flight for
   30.3% of the run, so the bulkhead would have acted in normal load too; how many calls it
   would have held then is not measured (needs the key).
4. **A hard wall-clock deadline** (each call in a worker pool, the caller waits
   `future.result(timeout)`). Also bounds a provider that drips a slow stream, which the
   SDK's per-attempt timeout does not. More moving parts (abandoned threads) for a failure
   shape not observed; left out.

## Decision

Option 3. The one reason: the simulation's harm was the whole API stopping; the bulkhead
limits how many threads the first wave of hung calls can hold, and the breaker then stops
new calls for the rest of the outage. Neither reserves threads: the simulation measures
what is left.

**Numbers and why**

| Setting | Value | Why |
|---|---|---|
| SDK timeout per attempt | 20 s (was 60 s) | Above the slowest of 7,436 real calls (extraction 18.98 s); none of them would have timed out |
| SDK retries | 1 (was 2) | A transient 5xx still gets a second try; the load test retried 0 of 7,436 calls |
| Worst time to a hold, hung provider | about 41 s (2 × 20 s plus the SDK's backoff), was 181 s | follows from the two rows above |
| Breaker opens after | 3 provider failures in a row (any stage) | the owner's choice (5 proposed). 0 errors in 7,436 calls, so 3 in a row is an outage, not noise; one or two transient 5xx do not open it |
| Breaker stays open | 30 s, then one probe (half-open) | the next real call is the probe; others are held at once until it ends; success closes, failure opens for 30 s again; adjusters see holds at most about 30 s after the provider is back |
| Bulkhead | at most 32 model calls in flight per gateway; a call waits at most 0.5 s for a slot, then is held | Starlette gives sync routes 40 threads; at most 32 can be inside the provider. The wait is short because a waiting request holds its thread too: 0.5 s is about 6 completions at the load test's 12 a second. The simulation compares 0.25 s, 0.5 s and 2 s |
| Copilot question budget | 20 s from the start of the run, across all turns and tool calls | live run: longest question 14.9 s (8 tool calls); a turn is never started with less than 2 s left |
| Copilot turn timeout | min(15 s, budget left), no retry | slowest real copilot call 13.52 s |

**What counts toward the breaker, by exception class** (a success resets the count):

| Counts | Does not count |
|---|---|
| `openai.APITimeoutError`, `APIConnectionError`, `InternalServerError` (5xx), `RateLimitError` (429); built-in `TimeoutError`, `ConnectionError`; any other exception the transport raises (unknown means unhealthy: fail closed; the tests' fakes raising `RuntimeError` or `ConnectionError` count) | `TransportUnavailable` (no key), `InvalidReply` and the content holds (`llm_prompt_blocked`, `llm_response_blocked`, `llm_output_invalid`, `image_not_redacted`: the provider answered or was never asked), other 4xx (`BadRequestError`, `AuthenticationError`: our request, not the provider's health), a slot wait that ran out, a copilot call whose timeout the budget shortened |

**Order and threads.** One call: prompt checks → breaker → slot → send → reply checks. The
breaker's state lives on the gateway instance (one per app), not in the module, and every
change of state happens under one lock. While half-open, only a call with the stage's full
timeout may take the probe; a call with a shortened timeout is held at once. The probe
right and the slot are released in `finally`; a probe that ends before reaching the
provider (slot wait ran out) gives the right back without a verdict and the breaker stays
half-open.

**Fail-closed is unchanged.** Every new stop is the existing hold: breaker open, no slot,
deadline passed all raise `LLMHeld("llm_unavailable")` (the log's `error_type` says
`CircuitOpen`, `Saturated` or the timeout class; codes only). The stage stores nothing; the
recommendation reads the stage as held and sends the claim to a person; no payment moves.
The copilot's budget gives `status: held`, reason `copilot_time_budget` (new code, like
`copilot_step_limit`): no answer, the tool calls and any proposal the run really made are
still listed. Nothing here can produce a decision. The breaker never makes a call succeed;
it only refuses calls.

**Where:** `app/llm/gateway.py` (breaker, bulkhead, constants, a per-call timeout read by
`OpenAITransport` from a context variable, so the transport protocol and the tests' fakes in
`tests/support/llm.py` keep their signature), `app/copilot/agent.py` (budget and turn
timeout, the hold code), `app/observability.py` only if a new log field (`state`,
`failures`) needs allow-listing, the workbench's hold label for `copilot_time_budget` if it
lists codes. No protected path changes; no `Spec-Change`.

## Decision at Thursday 12:00 IST

The owner chose (relayed by the PM, 2026-12-16) to build the full scope of ADR-148 to
ADR-150 and to decide at Thursday 12:00 IST which parts go in. Each part below is its own
commit or pull request, so any green part can go in alone. At 12:00 the PM and the owner
get one table per ADR and part: green or not, false positives counted, `make gate-ai`
before and after, and how the demo's numbers would move if it went in.

## Test plan (tests first)

`tests/unit/test_gateway_breaker.py` with an injected clock and a counting fake transport
written there (no sleep, no socket):
- 3 failures open it; the 4th call is held `llm_unavailable` and the transport is not
  called; after 30 s exactly one call reaches the transport; success closes, failure
  re-opens; concurrent calls during the probe are held at once.
- Content holds, a missing key and a bulkhead wait do not count; a success resets the count.
- The 33rd concurrent call is held after the slot wait and is not counted. Concurrency
  tests use events and barriers, never `sleep`; waits are set through the constructor.
- Each exception class of the table lands on its side; an unknown exception counts.
- Half-open: two callers race for the probe and exactly one gets it; a shortened-timeout
  call never does; a probe whose slot wait runs out leaves the breaker half-open; the probe
  right and the slot are returned when the transport raises.
- `OpenAITransport` builds its client with timeout 20 and max_retries 1, and a call inside
  the copilot budget passes the shortened timeout and 0 retries (client options inspected,
  no network).
- The log records of every new path hold codes and numbers only: the canaries of
  `eval/canaries.json` never appear (scanned, never printed).

`tests/unit/test_copilot_budget.py`: the budget runs out before turn 3 → held
`copilot_time_budget`, answer null, the two turns' tool calls and a proposal still listed,
audit `copilot.held` with that reason; a turn's timeout never exceeds the budget left.
`tests/integration/test_llm_outage_sim.py` and the rest of `make check` stay green.

## Evidence to re-record

Re-run the provider-hang simulation, stand-in stub only, no key:
`uv run python -m scripts.sim llm --out evidence/failure-sims` (binds 127.0.0.1; the
gateway's real `OpenAITransport` against the stub server that accepts and never answers).
Compare before and after in `evidence/failure-sims.md` section 1, same table:

| Measure | Before (2026-12-14) | Expected after |
|---|---|---|
| One hung call, time to the hold | 181.42 s, 3 attempts | about 41 s, 2 attempts |
| 45 hung extraction requests: probes blocked or slower than 5 s | 6 of 78; API stopped about 3 min | 0 |
| Attempts the stub saw | 135 | at most 64 (32 × 2) plus one probe per 30 s |
| Calls after the breaker opened | (no breaker) | held in under 50 ms, stub not called |
| 503 from the provider | 1.80 s, 3 attempts | under 1.8 s, 2 attempts; held at once once open |

The simulation adds two scenarios: clicks that keep coming during the hang (a new
extraction request every 0.5 s for 90 s, probes as before), run with slot waits of 0.25 s,
0.5 s and 2 s side by side; and a breaker phase (recover after N seconds: the breaker closes
within 30 s of the stub answering again). `evidence/README.md` E7a, W113, W88 and
`docs/exceptions-and-limitations.md` rows are updated with what was measured, not with this
table's expectations.

## Consequences and out of scope

- The API keeps answering during a provider hang; recovery is automatic within about 30 s
  for new clicks, but held stages are still re-run by a person (no queue; W113 stays open
  for that part).
- Not fixed: copilot P95 under load (W139) is mostly waiting for a request thread before
  the run starts; the budget starts with the run, so it caps the worst question, not P95.
- A provider that drips a slow stream is not bounded by the per-attempt timeout (option 4,
  recorded as a weakness).
- Out of scope: job queue and worker pools (PLAN.md 2.6), per-user rate limits (W154), a
  second provider, breaker state on the AI monitoring screen (the hold counts by code
  already show it).
- `evidence/load-test.md` is marked as measured before the bulkhead. The share of calls the
  bulkhead would hold under that load is not measured until the owner re-runs `make load`
  with the key; recorded as a weakness.
- Weaknesses to record: the 20 s limit is 1.05 times the slowest call of one run (18.98 s);
  a slow drip of a stream is not stopped by a per-attempt timeout.
- Delivery: the first pull request, on its own. Parts as separate commits: (1) timeout,
  retry and breaker; (2) bulkhead; (3) copilot budget. If the whole is not green at
  Thursday 12:00 IST, part (1) can go in alone.
