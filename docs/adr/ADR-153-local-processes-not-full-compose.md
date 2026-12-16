---
id: ADR-153
title: Development and the demo stay local processes on the Mac; graders get a Docker Compose demo (docker-compose.demo.yml)
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-16
approved_in: Owner in chat in the compose-stack session on 2026-12-17 (option 3, with the Fable review conditions 1 to 5 applied in PR #95)
sources:
  - "command: grep -n 'image:' docker-compose.yml (one service, pgvector/pgvector:pg16, used by make db-up and make check-pg; run 2026-12-16)"
  - "command: grep -n -A3 'services:' .github/workflows/ci.yml (CI's PostgreSQL is a GitHub Actions service container, not Compose; run 2026-12-16)"
  - "command: grep -n 'killpg' scripts/demo/launch.py (make demo stops its children by process group, a POSIX call; run 2026-12-16)"
  - "command: docker compose --profile demo config --quiet with the demo services added to docker-compose.yml and no .env (fails: required variable POSTGRES_PASSWORD; run 2026-12-16, Docker Compose v5.8.1)"
  - "command: docker run --rm --entrypoint sh claims-copilot-demo:local -c 'du -sh /app/.venv /opt/fastembed' (766 MB and 65 MB; run 2026-12-16)"
  - "command: docker buildx imagetools inspect python:3.13.18-slim-bookworm (index digest sha256:f0fa218d…; run 2026-12-16)"
  - "docs/architecture.md section 4, Hosting row (Azure India, managed PostgreSQL, Key Vault), and section 6 (production versus prototype)"
  - evidence/zip-dry-run.md (the README walk and the Compose run on a fresh unzip, 2026-12-16)
  - docs/weaknesses.md W202, W203, W281
revisit_when: A grader cannot start the Compose demo, the Compose demo is first run on Windows, or the pilot designs its deployment (docs/architecture.md)
---

## Context

The demo runs as local processes from the locked `uv` environment: `make demo`
(`scripts/demo/launch.py`) seeds a SQLite database and starts the API, the Streamlit
workbench and the HTMX web UI. It needs no Docker; only the PostgreSQL that the tests use
(`make db-up`, `make check-pg`) runs in Docker Compose, and CI gets its PostgreSQL from a
GitHub Actions service container, not from Compose. Tesseract is optional for start-up:
without it, scans wait for OCR (`pending`).

The graders very likely use Windows (the owner, 2026-12-16). Bare Windows probably cannot
run `make demo`: it needs `make`, and the launcher stops its children with `os.killpg`,
which Windows does not have. The zip dry run also showed that a fresh machine needs uv and
Tesseract installed by hand. Graders need a way to start the demo that does not depend on
their operating system.

## Options

1. **Local processes only (what was built).** Buys: a change is tried in seconds; tests run
   on SQLite with no Docker (`make check`); the demo and its evidence depend on it. Costs: a
   grader installs uv and Tesseract by hand; Windows probably cannot run `make demo`.
2. **Everything in Compose, for development too.** Buys: one way to run for everyone.
   Costs: slower edit-and-try (an image rebuild per change), and the launcher, the demo
   script and their evidence would all change two days before the presentation.
3. **Both: development and the demo stay local processes on the Mac; graders get a Compose
   demo.** Buys: one command for graders on any OS with Docker; no change to how we build or
   present. Costs: two ways to run to keep in step; the Compose path is walked on this Mac
   only, not on Windows. Graders run it without a model key, so they see the rules,
   approvals, fraud signals, payee change, masking and audit, but every model step
   (extraction, coverage with citations, photo damage, the injury summary, the copilot) shows
   "held: llm_unavailable"; for those they rely on the recorded evidence (`make gate-ai`
   replay, `evidence/metrics.md`, `evidence/redteam-live.md`, `evidence/damage-public.md`),
   as a grader without Docker does too.

## Decision

Option 3. The one reason: graders on Windows need a path that does not depend on `make`
or POSIX process groups, and adding one must not touch the path the presentation uses.

What is built (2026-12-16):

- `Dockerfile`: one image for every service, built from `uv.lock` (`uv sync --frozen
  --no-dev`) on `python:3.13.18-slim-bookworm`, with uv 0.11.6; both pinned by tag and
  digest. Tesseract 5.3.0 (Debian bookworm) and the local embedding model (bge-small-en-v1.5,
  65 MB) are baked in, and the model is then read offline (`HF_HUB_OFFLINE=1`). It runs as
  user `app` (uid 10001). Every command is a Python module, so CRLF line endings from a
  Windows checkout cannot break a start-up.
- `docker-compose.demo.yml`, its own Compose project (`claims-copilot-demo`): a one-shot
  `seed` (`scripts.demo.seed`, writing the SQLite database and the tokens to a named volume
  through `DEMO_DIR`, as `make demo` does), then `api`, `workbench` and `web` with health
  checks. The same modules as `make demo`; no demo logic is copied. Ports are published on
  `127.0.0.1` only (8000, 8501, 8700; each can be moved with `DEMO_*_PORT`). The API URL
  (`http://api:8000`) and the token file are set by environment variables the UIs already
  read; no code in `web/`, `ui/`, `app/` or `scripts/demo/` changed.
- The model key: only `api` gets `OPENAI_API_KEY`, and nothing else named `OPENAI_`, read
  by Compose at run time from the shell or from `.env`. (A first version also passed
  `${OPENAI_BASE_URL:-}`: an empty value, which the OpenAI SDK takes as its base URL, so a
  run with a key would have failed; removed, and the test pins the key alone.) No service
  has an `env_file`:
  the whole `.env` would also carry `DATABASE_URL` and the keys, which the demo state must
  own. The key is never in the image (`.dockerignore` excludes `.env*`, `data/`,
  `research/`, `.git`, `.venv` and caches). Without a key the demo runs and model steps
  show "held: llm_unavailable".
- A separate file, not a profile in `docker-compose.yml`: Compose interpolates every
  service before it filters profiles, so the PostgreSQL service's required
  `POSTGRES_PASSWORD` stops a `demo` profile on a fresh unzip with no `.env` (checked, see
  sources). `docker-compose.yml`, `make db-up` and the tests are unchanged.
- The protected `Makefile` is no obstacle: graders run `docker compose` directly, so no
  target is needed.

This is an agent's proposal; whether to accept it is the owner's decision.

## Consequences

- Graders run `docker compose -f docker-compose.demo.yml up --build -d --wait` and
  `... down -v` (README, "Run with Docker (graders, Windows)"); no key is needed. Measured
  on this Mac (Apple silicon, from a fresh unzip, cold
  build, base images already pulled, CPUs shared with test runs): build 276 s, start-up to
  all services healthy 23 s, Q1 walked on the workbench and the web UI
  (`evidence/zip-dry-run.md`). **Windows: not run.**
- The image is large (1.67 GB on linux/amd64, which a Windows PC builds; 1.56 GB on arm64)
  mainly because of `.venv` (766 MB: pyarrow and pandas
  for Streamlit, onnxruntime, OpenCV), not the embedding model (65 MB) or Tesseract (about
  95 MB with its packages). The first build downloads all of it.
- The image is a demo image, not a production one: `docs/architecture.md` designs Azure India
  managed services (managed PostgreSQL, Key Vault), and this image runs SQLite with demo keys
  generated on the volume. Do not present it as close to production.
- Two ways to run the demo must stay in step: a change to how `make demo` starts a service
  needs the same change in `docker-compose.demo.yml`. `tests/unit/test_demo_compose.py`
  checks the key, the ports and `.dockerignore`, not that the stack starts.
- linux/amd64, which a Windows PC builds, was run here only under emulation, from a fresh
  unzip of b0d69a3: build 425 s, `up --build -d --wait` 46 s, Q1 walked on both UIs, document
  search and OCR working on x86_64 (`evidence/zip-dry-run.md`). That is not a Windows run:
  Docker Desktop on Windows (WSL 2, file sharing, its own network) was not tried (W281).
- The Compose demo with a key is not verified: neither the PM nor an agent session handles
  the key. It stays "not verified; graders need no key" until the owner runs it once.
- Not pinned: the Debian packages (Tesseract) and the embedding model files from Hugging Face
  are fetched at build time at their current versions; the image also carries the whole
  public repository tree (`docs/`, `tests/`, `evidence/`), which is already public and holds
  only synthetic values.
- Planned (the PM arranges it after the feature freeze): on the commit the submission zip is
  built from, `git archive` into a new folder, then `build --no-cache` and `up --wait` once,
  with that commit id recorded in `evidence/zip-dry-run.md`.
