# Submission zip dry run (2026-12-16)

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
  look at before submitting: `PLAN_REVIEW.ja.md` links to a shared chat conversation, and
  the Japanese planning notes (`PLAN.md`, `PLAN_REVIEW.ja.md`, `DEV_APPROACH.ja.md`,
  `docs/pm-thread-prompt.ja.md`) are part of the zip.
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
| 10 | `make check-pg` | PGRESULT | PGTIME |
| 11 | `make gate-functional` | FNRESULT | FNTIME |
| 12 | `uv run python -m scripts.demo.seed` | pass | 16 s |
| 13 | `uv run python -m scripts.demo.serve` | **fail** here: port 8000 already in use; pass with `--port 8010` | seconds |
| 14 | Workbench, README command | **fail**: stops at Streamlit's first-run email prompt, which the README did not mention; pass with `--server.headless true` | seconds |
| 15 | Model pre-download command (added to the README) | pass, 64 MB | 15 s |

First setup to a working screen (steps 3, 12-14) is under 2 minutes on this network; with
all the checks (steps 4-6) about 8 minutes, without PostgreSQL.

An earlier attempt of step 2 inside the agent's network sandbox took almost 6 minutes and a
cold install failed once on a download there; those are not counted as a panel member's.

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
