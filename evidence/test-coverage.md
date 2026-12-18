# E38 — Test coverage (line and branch) and requirement coverage

Measured once, 2026-12-19, on main at `782feb6` (the commit of green CI run
[50287670569](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50287670569)).
No dependency changed: pytest-cov was added only for this run with `uv run --with`.
coverage.py 7.18.0, pytest-cov 7.1.0, Python 3.13, SQLite.

## Command

Same test selection as `make check`'s test step (`pytest -m "not postgres"`):

```bash
UV_CACHE_DIR=$TMPDIR/uvc uv run --with pytest-cov pytest -m "not postgres" -q -p no:cacheprovider \
  --cov=app --cov=web --cov=scripts --cov-branch --cov-report=term --cov-report=json:$TMPDIR/cov.json
```

Result: 2,915 passed, 0 failed, 0 skipped. Raw data (`.coverage`, JSON) not committed; the
per-package summary is in [test-coverage/summary.json](test-coverage/summary.json).

## Code coverage

| Package | Statements | Line % | Branches | Branch % |
|---|---:|---:|---:|---:|
| `app/` | 8,775 | 97.2 | 1,992 | 90.9 |
| `web/` | 1,656 | 68.1 | 426 | 77.5 |
| `scripts/` | 12,303 | 67.1 | 2,714 | 58.4 |
| **Total** | 22,734 | 78.8 | 5,132 | 72.6 |

(coverage.py's own combined figure for the total is 78 %.)

Product code, from the same run's JSON with `web/browser_tests/*` (Playwright test code, not run here) left out:

| Scope | Statements | Line % | Branches | Branch % |
|---|---:|---:|---:|---:|
| `web/` without `web/browser_tests` | 1,227 | 91.9 | 396 | 83.3 |
| `app/` + `web/` without `web/browser_tests` | 10,002 | 96.5 | 2,388 | 89.7 |

Least-covered modules of `app/` and `web/` (modules with ≥ 10 statements; % is coverage.py's combined line+branch):

| Module | % | Why low |
|---|---:|---|
| `web/browser_tests/test_claim_desk.py` | 0 | Playwright browser tests; not part of `make check` (run separately), so counted as source that never ran |
| `web/browser_tests/test_evidence_ops.py` | 0 | same |
| `web/browser_tests/test_flow.py` | 0 | same |
| `web/browser_tests/test_q1_walk.py` | 0 | same |
| `web/serve.py` | 0 | the uvicorn launcher; tests use the ASGI app directly |
| `app/llm/embeddings.py` | 58.1 | the real fastembed model loader; tests replace it with a fake by design |
| `app/config.py` | 74.5 | environment branches (real key, Postgres URL) not taken on the SQLite run |
| `app/reference_data.py` | 83.7 | loading/fallback branches for data files the tests do not vary |
| `app/wordings.py` | 87.0 | error branches for malformed policy wording files |
| `web/claim_screens.py` | 88.3 | rarer screen states of the UI |

The browser tests make up most of `web/`'s gap: they are test code, not product code.
`scripts/` is low because many scripts are one-off experiment, dataset and evaluation tools
run by hand or with a real model key.

## Requirement coverage

- `harness/required.yaml`: functional 32, security 16, ai 4 (52 ids). Each id has a test
  marked `req(...)`: `pytest -m "not postgres" --require-gate=<gate> --co` exits 0 for all
  three gates, and the three CI gates are green in run 50287670569.
- Red-line tests (test functions): `tests/leakage/` 54 in 8 files, `tests/access_negative/`
  54 in 12 files, `tests/acceptance/` 151 in 19 files (counted with
  `grep -rhoE "^\s*(async )?def test_"`; parametrised cases count once).

## What this measure cannot see

- The browser tests (`web/browser_tests`) and the PostgreSQL-only run were not run here.
- Code run in subprocesses (scripts launched as processes, the demo launcher) is not traced.
- A coverage % says which lines ran, not whether a test checks the right thing. The weight
  is in the red-line tests above (leakage, access-negative, acceptance) and the eval gate.
- No threshold and no CI change: this is a one-time measurement.
