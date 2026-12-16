---
id: ADR-142
title: The demo starts with one command (make demo) that runs the API and the workbench as child processes of a stdlib launcher, and make demo-check walks the demo scenes on its own seed
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-16
sources:
  - "evidence/zip-dry-run.md (steps 13 and 14 failed: port 8000 in use, Streamlit's first-run email prompt)"
  - docs/weaknesses.md W204 (two terminals, fixed ports, no check that the workbench reaches its API)
  - https://docs.python.org/3/library/subprocess.html#subprocess.Popen (start_new_session; checked 2026-12-16)
  - https://docs.python.org/3/library/os.html#os.killpg (checked 2026-12-16)
  - "command: uv run --help | grep env-file   (uv run --env-file loads a dotenv file into the child only)"
  - "command: grep -n 'streamlit\\|httpx\\|honcho\\|supervisor' pyproject.toml   (no process manager is a dependency)"
revisit_when: The demo needs more than two processes, a Windows presenter, or a deployment beyond one local machine
reviewed: false
---

## Context

The owner wants to check the demo contents with one command before the presentation. Today it
takes three commands in two terminals, and the zip dry run failed on a busy port 8000 and on
Streamlit's first-run prompt. The model key must reach the API only, and never be printed.

## Options

1. **A stdlib launcher (`scripts/demo/launch.py`) behind `make demo`.** Picks free ports, starts
   both processes with `subprocess.Popen(start_new_session=True)`, waits on the API's
   `/openapi.json` title and Streamlit's `/_stcore/health`, stops each process group with
   SIGTERM then SIGKILL. The key file is loaded by `uv run --env-file` into the API process; a
   short probe loaded the same way answers "set" or "not set" by exit code. No new dependency.
   Costs: about 450 lines of our own code and tests; POSIX only (process groups).
2. **A process manager (honcho/foreman Procfile, supervisord).** Less code for start and stop.
   Costs: a new dependency (the task forbids it), no free-port choice or wiring of the API port
   into the workbench without a wrapper anyway, and less control over which process sees the key.
3. **A shell script in the Makefile.** No Python. Costs: port choice, readiness checks, the
   exit-code report and cleanup on Ctrl-C are fragile in shell and hard to test in `make check`.

For the check: the walk runs the demo scenes as HTTP calls (the same routes the workbench
calls), on its own seed in `data/demo-check/` and its own API on a free port; the same walk
runs in process with FastAPI's TestClient in `tests/integration/test_demo_walk.py`.
Clicking through Streamlit (AppTest) was not chosen: the UI tests already do that per screen,
and an HTTP walk is faster and states the expected codes plainly.

## Decision

Option 1: it needs no new dependency and keeps the key's path explicit and testable (API
process only, never echoed). The browser opens by default (`OPEN=0` turns it off), since the
owner checks the demo by eye on the demo machine. `seed()` takes a directory, so the walk never
writes into a running demo's database. The embedding model is kept in `data/models/fastembed/`
(git-ignored, outside `data/demo/`), filled once by `make demo-warm`.

## Consequences

- One command, free ports, a clear message when a child fails; W204's plan is done.
- Local only, POSIX only, and it binds ports (W212). "set" means present, not valid (W213).
- `make demo-check` proves the API answers of the scenes, not the screens, and walks no model
  stage with a key (W214).
