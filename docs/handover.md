# Handover: how a team takes this over

**As of 2026-12-19, main at `cd73983`.** This page mostly links to what already exists. Where
a link and this page differ, the linked document is right.

## 1. Who this is for

An engineering team at the insurer, or the next delivery team, that takes the prototype
toward a pilot: a tech lead, two or three engineers, an ML engineer and a security reviewer.
It assumes Python and Git, not knowledge of this repository. The prototype runs on one
machine with synthetic data only and must not process real claims
([release-notes.md](release-notes.md)).

## 2. Day one

1. **Set up:** [README.md](../README.md) "Setup": `make setup` (uv, Python 3.13, the git
   hooks that keep work off main). Tesseract must be installed for the OCR tests.
   Versions and licences: [dependencies.md](dependencies.md).
2. **Run the dev loop:** `make check` (lint, types, harness self-test, ADR check, every test on
   SQLite). A task is done only when it is green ([AGENTS.md](../AGENTS.md)). On 2026-12-19
   it took 6 min 51 s on the zip dry run ([evidence/zip-dry-run.md](../evidence/zip-dry-run.md)).
3. **Run the demo:** `make demo` (API on 8000, web UI on 8700, or the next free ports) and
   `make demo-check` (the scenes over HTTP, ✓/✗ per step). The click path is
   [demo-script.md](demo-script.md); the Japanese presenter guide is
   [demo-guide.ja.html](demo-guide.ja.html). Docker instead: README "Run with Docker".
4. **Two demo patterns:**
   - **Pattern A, with a model key:** `make demo ENV_FILE=.env`. The model stages run live,
     and CL-60104's supplementary licence is reassessed live (ADR-175).
   - **Pattern B, without a key:** `make demo`. Model stages answer
     `held: llm_unavailable` (fail closed). The seeded claims show recorded replies
     (ADR-172), so the main flow still runs.

## 3. How to run it

| Topic | Where |
|---|---|
| Keys and where they go | `.env.example` lists them: `TOKEN_PEPPER`, `VAULT_KEY`, `DOCUMENT_KEY`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `TEST_DATABASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`. Copy it to `.env`, which git ignores. Only the API process gets the model key: `make demo ENV_FILE=.env`, or Compose's API container. The demo seed writes its own keys and user tokens to `data/demo/` (mode 0600, git-ignored; the demo pepper is a published test value, W370). In production: Key Vault, never files ([architecture.md](architecture.md) §4) |
| Re-seeding | `make demo` re-seeds every time (`KEEP=1` keeps the data); by hand, `uv run python -m scripts.demo.seed` (README "Manual start"). Regenerating the synthetic dataset: README "Regenerating the dataset" |
| AI monitoring alerts | [ai-monitoring-alerts.md](ai-monitoring-alerts.md): what each check means, who is told at amber or red, and what they do. The view is built; nobody is alerted automatically (W169) |
| Drill and rollback | [evidence/drill.md](../evidence/drill.md): the bad-release drill, how affected claims were found from stored rows, then rollback and reprocessing. Re-run with `uv run python -m scripts.drill seed` and the steps there |
| Failure simulations | `make sim` ([evidence/failure-sims.md](../evidence/failure-sims.md)) |
| CI gates | Five jobs (protected paths, check, functional on PostgreSQL, security, ai-quality); `promote-staging` needs all five. Locally: `make gate-functional`, `make gate-security`, `make gate-ai`. Blocked runs and their fixes: [evidence/ci-failures.md](../evidence/ci-failures.md) |
| PostgreSQL | `make db-up`, then `TEST_DATABASE_URL=... make check-pg` |

## 4. How to change it safely

- **Workflow:** [AGENTS.md](../AGENTS.md). Start each task with `make task-start NAME=<slug>`.
  Commit spec and tests first, then code, then docs. Open a pull request with the
  `make review-summary` body. Only the owner merges, with a merge commit. Never skip a test,
  never use `--no-verify`, never edit a threshold to get green.
- **Red lines** (tests enforce them): no clear sensitive data reaches the model, logs or
  traces; the system never rejects a claim; no payout without the right approval
  ([threat-model.md](threat-model.md) §5).
- **Protected paths:** `AGENTS.md`, `Makefile`, `.github/workflows/`, `.githooks/`,
  `harness/`, `eval/`, `tests/acceptance/`, `tests/architecture/`, `tests/leakage/`,
  `tests/access_negative/`, `tests/harness/`, `tests/conftest.py` and `tests/support/`.
  A commit that changes one needs a `Spec-Change:` line, and CI checks it.
- **Decisions:** one ADR per decision in [adr/](adr/README.md), started from
  `docs/adr/TEMPLATE.md`. `harness/adr.py` applies the importance criteria:
  - a high-importance or red-line decision needs a human's approval
    (`Decision-Approved: ADR-NNN` in the commit);
  - an agent may decide a low one, then a human skims it with `make adr-review` and sets
    `reviewed: true`;
  - after changing a header, run `make adr-index`.
- **Weaknesses:** every known gap is a W row in [weaknesses.md](weaknesses.md). Add one
  rather than hide a gap.

## 5. Open items

- **Top weaknesses:** [weaknesses.md](weaknesses.md) "Top weaknesses for Q&A":
  - W211 (claimant identity, a gate before the pilot, ADR-140);
  - W195, W196, W206 (names and misreads);
  - W199, W288 (plates);
  - W113, W139 (model calls inside the request);
  - W164, W165, W379 (checks that rest on the model);
  - W94 (agent-written labels).
- **Pilot blockers:** [risk-register.md](risk-register.md): R1, R12, R18, R22 and R26.
- **Pending decisions** (status `proposed`):
  - ADR-001 (fixed pipeline and one copilot agent);
  - ADR-006 (fraud rules rather than a trained model);
  - ADR-131 (first notice before the estimate and payee);
  - ADR-132 (payment progress without an estimate or payee).
- **Agent decisions not yet skimmed by a human:** 25 on 2026-12-19. `make adr-review` lists
  them.
- **Seeded vulnerability (E10):** as recorded in [evidence/README.md](../evidence/README.md):
  "Ready (runbook and scanner); pack not received". Runbook:
  [seeded-vulnerability-runbook.md](seeded-vulnerability-runbook.md).
- **Dependencies to watch:** [dependencies.md](dependencies.md) §4. OpenCV 4.x no longer
  takes upstream patches; PostgreSQL 16 ends on 2028-11-09; uv is not pinned in CI.
- **Path to a pilot:** [roadmap.md](roadmap.md) (phases, entry and exit criteria);
  [business-case.md](business-case.md) (cost and capacity).

## 6. Where the evidence is

[evidence/README.md](../evidence/README.md) is the index: every item E1 to E38 with its date,
commit and status, mapped to the assignment and the rubric. Most often needed:

| Item | What it covers |
|---|---|
| E1 | CI runs |
| E3 | AI evaluation ([evidence/metrics.md](../evidence/metrics.md)) |
| E8 | Load test |
| E9 | Recovery drill |
| E21 | Live red team, including RT-10 to RT-12 |
| E32 | Zip dry run |
| E38 | Test coverage |

What the prototype does not meet: [exceptions-and-limitations.md](exceptions-and-limitations.md).
What is built and what is not: [scope-matrix.md](scope-matrix.md).
