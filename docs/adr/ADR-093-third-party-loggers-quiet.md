---
id: ADR-093
title: Third-party HTTP and model-SDK loggers are held at WARNING from app start, under both their old and renamed package names
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the impl-copilot-traces session on 2026-12-14, choosing "WARNING に固定 (推奨)" over disabling the loggers outright, and "書いたとおり承認 (推奨)"
date: 2026-12-14
sources:
  - docs/adr/ADR-017-untrusted-identifiers.md (the access log records route templates, never raw paths)
  - "command: uv run python -c \"import openai._base_client as b, starlette.testclient as t; print(b.httpx2.__name__, t.httpx.__name__)\" (openai 3.68 and Starlette 1.10 import httpx2, checked 2026-12-14)"
  - "command: grep -rn 'logger.info' .venv/lib/python3.13/site-packages/httpx2/_client.py (logs 'HTTP Request: <method> <url>' at INFO)"
  - "command: uv run pytest tests/unit/test_third_party_loggers.py tests/unit/test_llm_gateway.py -q"
revisit_when: openai or Starlette moves to another HTTP client (the module-name test fails), or the app adds an outbound HTTP integration of its own
---

## Context

The PM's review of PR #28, run with I8's PR #27 merged in, found a red-line-1 leak.
`tests/leakage/test_traces.py` requests `GET /claims/<account number>` as a raw path. The
in-process test client logged `HTTP Request: GET http://testserver/claims/<value> ...` at
INFO under the logger `httpx2`, and the leak scan found the clear value.

`app.llm.gateway.quiet_sdk_loggers()` already held `openai`, `httpx` and `httpcore` at
WARNING, for two reasons. First, it ran only when the gateway was installed or a real
transport was built. Second, openai 3.x and Starlette's test client now import the renamed
packages `httpx2` and `httpcore2`, which log under those names. So in production the model
SDK's request lines were not held either. They quote the provider's URL; today that URL
holds no claim data, but the same logger would quote any URL the SDK is given.
`uvicorn.access` was already disabled (ADR-017).

## Options

- **Hold the listed loggers at WARNING from app start (chosen).** One list in
  `app/observability.py` holds `openai`, `httpx`, `httpx2`, `httpcore` and `httpcore2`.
  `configure_logging()` applies it at every app start, and the gateway reuses the same
  list. The SDKs' warnings still reach the operator.
- **Disable those loggers outright, as with `uvicorn.access`.** Nothing would reach the
  logs at all, but retry and connection warnings would be lost. The gateway's own
  `llm.*` events and spans record the outcome either way.
- **A filter on the root handler that keeps only the app's records.** The root handler
  belongs to the deployment, not the app, so the app cannot rely on it.

## Decision

`app.observability.QUIET_LOGGERS = ("openai", "httpx", "httpx2", "httpcore", "httpcore2")`.
`quiet_third_party_loggers()` sets each of them to WARNING (child loggers inherit the
level) and keeps `uvicorn.access` disabled. `configure_logging()` calls it at app start,
whatever the transport. `app.llm.gateway.SDK_LOGGERS` is the same list, and
`quiet_sdk_loggers()` applies it again when a transport is built.

`tests/unit/test_third_party_loggers.py` checks three things:
- app start holds every listed logger at WARNING;
- the HTTP client modules that openai's base client and Starlette's test client import,
  and the connection pools those clients import, are all named in the list, so the next
  rename fails a test instead of leaking;
- a raw path holding an account number leaves no record from a listed logger, and no
  canary in any log record.

With the old three-name list, the third check fails with the hit `log:httpx2`.

## Consequences

A library that logs URLs under a name not on the list is not covered. The module-name test
catches only the clients of openai and Starlette. W91 records this gap. An operator who
needs the HTTP request lines while debugging must lower a level by hand, and must not do
that where real data flows.
