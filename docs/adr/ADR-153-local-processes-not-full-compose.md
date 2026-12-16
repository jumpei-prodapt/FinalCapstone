---
id: ADR-153
title: The prototype runs the app as local processes from the uv environment with only PostgreSQL in Docker Compose; a full Compose stack is designed for the pilot
importance: high
criteria: [presented_claim]
decided_by: ai
status: proposed
date: 2026-12-16
sources:
  - "command: grep -n 'image:' docker-compose.yml (one service, pgvector/pgvector:pg16; run 2026-12-16)"
  - PLAN.md section 4 table, row DB ("PostgreSQL 16 + pgvector (Docker)"); no row compares running the app in containers
  - README.md section Setup (uv, Tesseract, `uv sync --frozen`, `make setup`, optional `make db-up`) and section Run the API and the workbench (`make demo`)
  - evidence/zip-dry-run.md (run 2026-12-16, steps that failed on a fresh unzip and what was fixed in the README)
  - docs/weaknesses.md W202, W203, W281
revisit_when: The pilot starts, a panel member or reviewer cannot start the system from the README, or the production deployment design (docs/architecture.md) is built
reviewed: false
---

## Context

Only PostgreSQL runs in Docker Compose. The API, the Streamlit workbench, the HTMX web UI
and OCR run as local processes from the locked `uv` environment, started by `make demo`.
This was never compared with running the whole system in Compose: the choice was made by
building, and the owner asked on 2026-12-16 for the comparison to be recorded. The panel
may ask why the system is not containerised, and the zip dry run showed that a fresh
machine needs several tools installed by hand.

## Options

1. **Local processes from the uv environment, only PostgreSQL in Compose (what is built).**
   Buys: a change is tried in seconds without rebuilding an image; tests run on SQLite with
   no Docker at all (`make check`); it already works and the demo and its evidence depend on
   it. Costs: a reviewer installs uv and Tesseract by hand (gitleaks for the security gate);
   macOS and Linux steps differ and Windows was not tried; the setup was walked on one
   machine only; it is further from a container-based production.
2. **The whole system in Docker Compose (API, workbench, web UI, OCR, PostgreSQL).**
   Buys: one command (`docker compose up`) gives everyone the same environment, close to
   production. Costs: images to build and keep (Tesseract, OpenCV and the embedding model
   make them large); slower edit-and-try; secrets must reach containers at run time and
   never be baked into an image; the launcher, the README, the demo script and the zip dry
   run would all change, and `Makefile` is a protected path.
3. **Both: keep option 1 for development and add a Compose file for reviewers.** Buys:
   reviewers get one command, developers keep speed. Costs: two ways to run to keep in step,
   and the second one is untested until someone walks it.

## Decision

Option 1 for the prototype, decided by time: with the feature freeze on 2026-12-17 20:00
IST, changing how the system starts risks the demo more than it helps. Option 2 (or 3) is
the target for the pilot, put on the roadmap (section 3.1, "Containerised stack"). This is
an agent's proposal; whether to accept it is the owner's decision.

## Consequences

- The README stays the way to set up the prototype; its known gaps are W202, W203 and W281.
- In Q&A: "For production and reproducibility, Compose is better, so the pilot
  containerises the app; this week we kept development speed and ran only the database in
  a container."
- Not measured: image sizes, build time, or start-up time under Compose.
