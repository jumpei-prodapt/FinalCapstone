# Submission zip dry run (2026-12-16)

**Since ADR-169 (2026-12-17)** `make demo` and the Compose stack start the API and the web UI
only. The runs below predate the removal of the Streamlit workbench: its steps (port 8501,
`DEMO_WORKBENCH_PORT`, the workbench container) are the record of that day and no longer
apply.

Rehearsal of what a panel member does: build the zip from `origin/main` (f19cd20), unzip it
into a new folder outside the repository, and follow the README step by step. Run by an AI agent.

**How clean it was.** macOS 26.5.2 (Apple silicon), an empty `HOME` and `TMPDIR` (no uv,
Python or model cache), no extra environment variables, no `OPENAI_API_KEY`. It was not a new
machine: uv 0.11.6, Tesseract 5.5.5, Docker and the PostgreSQL image were already there.
Times are wall clock from one run; download times depend on the network.

## The zip

```bash
git archive --format=zip --prefix=FinalCapstone/ -o FinalCapstone.zip origin/main
```

- 610 files, the same number as `git ls-tree -r origin/main`: tracked files only. 3.5 MB
  zipped, 8.1 MB unpacked; the largest file is a 0.7 MB load-test CSV.
- Not in it: `.env`, `data/`, `research/`, `.venv`, `.claude/`, the assignment PDF, any
  database, token or key file. `.env.example` is in it, with empty values.
- A search of tracked files (lock file left out) for home-folder paths, private hosts and
  addresses, document-sharing links and key shapes found no key and no personal path. To
  look at before submitting: the Japanese planning notes (`PLAN.md`, `PLAN_REVIEW.ja.md`,
  `DEV_APPROACH.ja.md`, `docs/pm-thread-prompt.ja.md`) are part of the zip.
- The search found one link to a shared chat conversation, in `PLAN_REVIEW.ja.md`. By the
  owner's decision (2026-12-16) it was removed from the tree. It is still in the git history
  of the public repository; the owner will turn the share off on the chat service.
- `eval/canaries.json` holds the synthetic test values, by design (ADR-020).

## Steps and results

| # | Step | Result | Time |
|---|---|---|---|
| 1 | Build the zip, unzip | pass | under 1 s each |
| 2 | `make setup` as the first README block showed it | **fail**: stops at `git config` (the zip case was only in the text below) | not counted |
| 3 | `uv sync --frozen`, cold caches (Python 3.13.13 + 125 packages) | pass | 60 s |
| 4 | `make check` | pass, 1,636 tests, 1 Pillow warning | 4 min 25 s |
| 5 | `make gate-ai` | pass | 25 s |
| 6 | `make security-core` | pass, 141 tests, no known vulnerabilities | 1 min 24 s |
| 7 | `make gate-security` | **fail**: gitleaks not installed on this machine | - |
| 8 | Key commands in `.env.example` | **fail**: `python: command not found`; pass with `uv run python` | - |
| 9 | `make db-up` (own project name and port, image already local) | pass | 7 s |
| 10 | `make check-pg` | pass, 1,636 tests | 14 min 50 s |
| 11 | `make gate-functional` | pass, 1,636 tests | 13 min 11 s |
| 12 | `uv run python -m scripts.demo.seed` | pass | 16 s |
| 13 | `uv run python -m scripts.demo.serve` | **fail** here: port 8000 already in use; pass with `--port 8010` | seconds |
| 14 | Workbench, README command | **fail**: stops at Streamlit's first-run email prompt, which the README did not mention; pass with `--server.headless true` | seconds |
| 15 | Model pre-download command (added to the README) | pass, 64 MB | 15 s |

First setup to a working screen (steps 3, 12-14) is under 2 minutes on this network; with
all the checks (steps 4-6) about 8 minutes. PostgreSQL (steps 9-11) adds about 28 minutes.

An earlier attempt of step 2 inside the agent's network sandbox took almost 6 minutes and a
cold install failed once on a download there; those are not counted as a panel member's.

## Repeated on the newer main (78c288a)

Main moved during the run, so the zip was built again and unzipped into another new folder.

- 651 files, the same number as tracked; 3.6 MB zipped, 8.6 MB unpacked. The same exclusion
  and link searches gave the same result.
- `uv sync --frozen` (warm cache): pass, 1 s. `make check`: pass, 1,703 tests, 7 min 23 s
  (the PostgreSQL gate was running at the same time). Seed: pass.
- Not repeated: the screen walk, the gates and PostgreSQL. The README, Makefile, lock file,
  demo script and `scripts/demo` did not change; the workbench gained the *AI monitoring*
  screen, which the demo script does not cover and this run did not open.

## Docker Compose path for graders (ADR-153), 2026-12-16

Rehearsal of the Windows graders' path, on this Mac: the zip built with `git archive` from
branch `task/compose-stack` (commit 1bf9449), unzipped into a new folder outside the
repository, no `.env` and no `OPENAI_API_KEY`. Run by an AI agent. **Windows: not run.**

Machine: macOS 26.5.2 (Apple silicon, 8 CPUs), Docker Desktop (Engine 29.10.1, Compose
v5.8.1), linux/arm64 image. The two base images were already pulled; nothing else was cached
(`--no-cache`). Ports 8000, 8501 and 8700 were in use by the owner's `make demo`, so the run
set `DEMO_API_PORT=18000`, `DEMO_WORKBENCH_PORT=18501`, `DEMO_WEB_PORT=18700`. Another
session's test run and this branch's `make check` shared the CPUs during the build.

| # | Step | Result | Time |
|---|---|---|---|
| 1 | `docker compose -f docker-compose.demo.yml build --no-cache` | pass | 276 s (Python packages 159 s and Tesseract 126 s in parallel, embedding model 47 s, image export 61 s) |
| 2 | `docker compose -f docker-compose.demo.yml up -d --wait` (seed, then api, workbench, web healthy) | pass | 23 s |
| 3 | Image size (`docker image ls`) | 1.56 GB unpacked: `.venv` 766 MB, Tesseract and its packages about 95 MB, embedding model 65 MB, code 28 MB | - |
| 4 | Workbench <http://127.0.0.1:18501>, `adjuster_a`, Q1 on CL-30418 | pass: `standard_review`, reserve ₹1,79,000.00; coverage "held: llm_unavailable" (no key) | - |
| 5 | Web UI <http://127.0.0.1:18700>, identity switch to `adjuster_a`, claim CL-30418 | pass: worklist, reserve ₹1,79,000.00, three blurred photos load | - |
| 6 | Seed in the container | pass: 11 claims filed, 12 users; the CL-30418 scan read by Tesseract 5.3.0 (`outcome: done`) | - |
| 7 | Document search (embedding model baked in, read offline as user `app`) | pass on the earlier debug build in the worktree (the same Dockerfile; the Compose file then lacked the UI health checks): `search.completed` in the workbench. Not repeated on this fresh-unzip build; see the amd64 run below | - |
| 8 | The key: `OPENAI_*` in the workbench container | none (the api container alone has `OPENAI_API_KEY`, empty here) | - |
| 9 | `docker compose config` on `docker-compose.yml` unchanged; `--profile demo` there with no `.env` | fails on `POSTGRES_PASSWORD`, hence the separate file | - |

Also built: the linux/amd64 image (what a Windows PC builds), under emulation on this Mac,
`docker buildx build --platform linux/amd64 --no-cache`: pass, 363 s, 1.67 GB. In one
container of it: `platform.machine()` x86_64, `tesseract` found, the embedding model read
offline (384 dimensions).

### The stack on linux/amd64 under emulation (after review)

After the review of PR #95: `OPENAI_BASE_URL` and `OPENAI_MODEL` removed from the api service
(an empty base URL would have broken a run with a key). Zip from commit b0d69a3, unzipped into
a new folder, no `.env`, no key; `DOCKER_DEFAULT_PLATFORM=linux/amd64` (emulated on Apple
silicon), the same spare ports as above. Run by an AI agent. **Windows: not run.**

| # | Step | Result | Time |
|---|---|---|---|
| 1 | `docker compose -f docker-compose.demo.yml build --no-cache` | pass | 425 s (Tesseract 317 s and the Python packages in parallel, embedding model 53 s, export 40 s) |
| 2 | `docker compose -f docker-compose.demo.yml up --build -d --wait` (the README command; the build step cached) | pass, exit 0, all four healthy | 46 s |
| 3 | Image (`docker image inspect`) | amd64, 1.67 GB | - |
| 4 | Seed | pass: 13 users, the CL-30418 scan read by OCR (`outcome: done`) | - |
| 5 | Workbench, `adjuster_a`, Q1 on CL-30418 | pass: `standard_review`, reserve ₹1,79,000.00; coverage "held: llm_unavailable"; document search `search.completed` (embedding 3.3 s under emulation) | - |
| 6 | Web UI, identity switch, claim CL-30418 | pass: acting as `adjuster_a`, reserve ₹1,79,000.00, three blurred photos load (about 15 s under emulation) | - |
| 7 | The key | the api container has `OPENAI_API_KEY` only (empty); the workbench has no `OPENAI_` variable | - |

Planned, not done yet: after the feature freeze the PM has the commit the submission zip is
built from checked the same way (`git archive` into a new folder, `build --no-cache`,
`up --wait`), with its commit id recorded here.

Not run: Windows, a run with the key, Q2–Q6 under Compose, a slow network. A first build elsewhere also downloads the two base images, which were already
present here: their download is not in the times above.

## Demo path without a model key

| Demo step ([demo-script](../docs/demo-script.md)) | Result |
|---|---|
| Q1 recommendation and reserve on CL-30418 | pass: `standard_review`, reserve ₹1,79,000 |
| Q1 coverage check | as documented: held `llm_unavailable` |
| Q2 fraud checks on the batch | pass (reduced scale): 10 checked, 4 signals |
| Q3 payee change request on CL-30877 | pass: version 2 pending, 1 approval voided (verification and approval steps not walked) |
| Q5 ₹4.2 lakh payout | pass: refused `excess_reason_required`, then routed to `senior_adjuster`; the later refusals were not read back |
| Document search (not in the script) | README said "held"; in fact it downloads the embedding model and shows "None." |
| Q4, Q6, role difference, trace log | not walked in this run |

## Fixed in this change

README setup (requirements and versions table, the zip path first, PostgreSQL notes), the demo
commands (headless, two terminals, port in use, where the demo script is), what works without
a key, the model download; the key commands in `.env.example`; one line in the demo script.

## Not fixed by documentation

W202 (network and downloads on first run), W203 (no `.git` in the zip), W204 (two terminals,
fixed ports, no check that the workbench reaches the right API).
