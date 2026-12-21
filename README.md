# AI-Powered Motor Insurance Claims Copilot (prototype)

## In one minute

**What it does.** A prototype AI copilot for motor insurance claims in India (INR, IRDAI
rules, DPDP Act 2023). It reads a claim's form, emails, call transcripts, PDFs, scans and
photos, extracts the facts, checks coverage against the policy wording with page and clause
citations, compares the photographed damage with the repair estimate, raises fraud signals
and recommends a route and a reserve. An adjuster works the claim in a web UI with a
copilot that can read and propose but never decide, and money moves only through approvals
by role; everything runs on synthetic data, with one real model (gpt-6-luna) behind one
gateway.

**The pipeline.** intake (JSON, email or transcript, PDF or scan, photo) → tokenise →
extract → coverage with citations → blur photos → damage → fraud signals →
recommendation and reserve → propose → approve → execute, every step audited.

**The three red lines** (tests enforce them; [AGENTS.md](AGENTS.md)):

1. No clear sensitive data (personal, financial, health, plates, VIN) in prompts or replies,
   embeddings, logs, traces, audit details or error messages: text is tokenised at intake
   and reaches a model only through one gateway; photos only blurred and without Exif.
2. The system never rejects a claim: the recommendation is `fast_track`, `standard_review`
   or `refer_to_investigation`, and a claim has no rejection status.
3. No payout without the right approval: authority limit by role, no self-approval, held
   while an investigation is open, state re-read before execution, approval bound to the
   amount and the payee version, executed once, every step audited.

**Where to go.**

| To | Go to |
|---|---|
| See it run on Windows or any machine with Docker (graders) | `docker compose -f docker-compose.demo.yml up --build -d --wait` ([Run with Docker](#run-with-docker-graders-windows)), no key needed |
| See it run | `make demo` ([Run the API and the web UI](#run-the-api-and-the-web-ui-demo)); the click path is [docs/demo-script.md](docs/demo-script.md) |
| Check each claim we make against its evidence | [evidence/README.md](evidence/README.md) |
| See what is built and what is designed only | [docs/scope-matrix.md](docs/scope-matrix.md) |
| Read the main decisions | [docs/adr/README.md](docs/adr/README.md), section "Start here" |
| Know the weak spots first | [docs/weaknesses.md](docs/weaknesses.md), section "Top weaknesses for Q&A" |

## Reading order

For a first read of about an hour:

1. This section, then [docs/architecture.md](docs/architecture.md) §1 (the design in one
   paragraph) and §7 (data flow from intake to payout).
2. [docs/scope-matrix.md](docs/scope-matrix.md): what is built, designed or not done.
3. [evidence/README.md](evidence/README.md): each evidence item with its date and commit.
4. [docs/adr/README.md](docs/adr/README.md) "Start here": ten decisions.
5. [docs/threat-model.md](docs/threat-model.md) "Top 5 residual risks" and
   [docs/weaknesses.md](docs/weaknesses.md) "Top weaknesses for Q&A".
6. [docs/business-case.md](docs/business-case.md) and [docs/roadmap.md](docs/roadmap.md):
   cost, capacity and the path to a pilot.

## Document map

| Document | What it is |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Trust boundaries, where clear data exists, the production design (designed only) and the prototype as built |
| [docs/scope-matrix.md](docs/scope-matrix.md) | Every requirement: built, designed only or not done, with its tests |
| [docs/adr/](docs/adr/README.md) | One file per decision: options, choice, trade-offs, who decided |
| [evidence/README.md](evidence/README.md) | The evidence pack: test runs, CI runs, measurements, drills, with dates and commits |
| [docs/threat-model.md](docs/threat-model.md) | Threats per component, the control and test for each, residual risk |
| [docs/weaknesses.md](docs/weaknesses.md) | Every known weakness (W ids), with an index and status |
| [docs/risk-register.md](docs/risk-register.md), [docs/exceptions-and-limitations.md](docs/exceptions-and-limitations.md), [docs/release-notes.md](docs/release-notes.md) | Residual risks, what the prototype does not do, what this release holds |
| [docs/business-case.md](docs/business-case.md), [docs/roadmap.md](docs/roadmap.md) | Cost, capacity and benefit arithmetic; the path to a pilot with exit criteria |
| [docs/business-rules.md](docs/business-rules.md) | The payout and payee rules, each with its source, code and tests |
| [docs/demo-script.md](docs/demo-script.md), [docs/demo-guide.ja.html](docs/demo-guide.ja.html), [docs/presentation/](docs/presentation/) | The demo click path, the presenter guide (in Japanese), the talk outline |
| [docs/dependencies.md](docs/dependencies.md) | Libraries with locked versions and licences, the vulnerability audit, support periods of the main stack |
| [docs/handover.md](docs/handover.md) | How a team takes this over: day one, running it, changing it safely, open items |
| [evidence/test-coverage.md](evidence/test-coverage.md) | Test coverage, line and branch, and requirement coverage (E38) |
| [docs/ai-monitoring-alerts.md](docs/ai-monitoring-alerts.md), [docs/seeded-vulnerability-runbook.md](docs/seeded-vulnerability-runbook.md), [docs/seeded-vulnerability-record.md](docs/seeded-vulnerability-record.md), [docs/ci-self-hosted-runner.md](docs/ci-self-hosted-runner.md) (retired) | Runbooks |
| [AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md) | Rules for the coding agents that built this |
| [PLAN.md](PLAN.md), [PLAN_REVIEW.ja.md](PLAN_REVIEW.ja.md), [DEV_APPROACH.ja.md](DEV_APPROACH.ja.md), [docs/pm-thread-prompt.ja.md](docs/pm-thread-prompt.ja.md), [docs/presentation/qa-prep.ja.md](docs/presentation/qa-prep.ja.md) | **The author's working notes, in Japanese**: the plan, its review, how we built, the project-management prompt, Q&A preparation. They are not the record: where they differ from the English documents and the ADRs, those win |

## Glossary

| Term | Meaning |
|---|---|
| W, E, R | A weakness in [docs/weaknesses.md](docs/weaknesses.md), an evidence item in [evidence/README.md](evidence/README.md), a risk in [docs/risk-register.md](docs/risk-register.md) |
| ADR | An architecture decision record in [docs/adr/](docs/adr/README.md) |
| Q1–Q6 | The assignment's six sample queries, walked in the demo |
| T01–T06 | The six payout workflow tests: above the limit escalates, no self-approval, hold on an open investigation, an approved payout executes, a resend pays once, a payee change voids the approval |
| M0–M4 | The build milestones of `PLAN.md`, one a day from 12/12 to 12/16 |
| Gate | One of the three CI gates (functional, security, ai); each runs its tests and fails while a required id has no test |
| Required id | A requirement id from the assignment (for example `APPROVAL-T02-NO-SELF-APPROVAL`) listed in `harness/required.yaml`; tests carry it as `@pytest.mark.req` |
| Canary | A fake sensitive value from `eval/canaries.json` used as test data; a leak test fails if one appears in any sink |
| Stand-in model | A scripted or deterministic fake behind the gateway, used by the tests and offline runs instead of the real model |
| Held | A stage or a model call that stopped on doubt and stored nothing (for example `llm_unavailable`, `llm_prompt_blocked`); a person takes it from there |
| Fail closed | On any doubt, hold or refuse rather than continue |
| Zone A / zone B | Zone A is the only place clear data exists (intake, the encrypted vault and originals); zone B (database, model, embeddings, logs, traces, web UI) sees tokens only ([architecture](docs/architecture.md) §1) |

## Submission documents

Submission documents: [architecture](docs/architecture.md), [scope matrix](docs/scope-matrix.md),
[release notes](docs/release-notes.md), [risk register](docs/risk-register.md),
[exceptions and limitations](docs/exceptions-and-limitations.md),
[evidence pack](evidence/README.md), [decisions (ADRs)](docs/adr/README.md),
[known weaknesses](docs/weaknesses.md).
Roadmap from this prototype to a pilot and production, with numeric exit criteria: [docs/roadmap.md](docs/roadmap.md).

## Setup

| Needed | Notes |
|---|---|
| [uv](https://docs.astral.sh/uv/) | tried with 0.11.6 (`brew install uv`). It downloads Python 3.13 itself; no system Python is needed |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) | `brew install tesseract`, or `apt-get install tesseract-ocr` (tried with 5.5.5). Without it the OCR tests fail |
| `make` | macOS: `xcode-select --install` |
| git | only for a clone, not for the submission zip |
| Docker, [gitleaks](https://github.com/gitleaks/gitleaks) | only for PostgreSQL and `make gate-security` |

Run by hand on macOS (Apple silicon); CI runs on Ubuntu; Windows is not tried. The first
install needs the internet and about 1 GB of free disk (`.venv` is about 760 MB).

**From the submission zip** (no `.git`), in the unzipped folder (the one with `Makefile`):

```bash
uv sync --frozen
```

**From a clone:**

```bash
make setup
```

`make setup` also installs the git hooks, so without a repository it installs the
dependencies and then stops at `git config` (`fatal: not in a git directory`).

**PostgreSQL (optional):** copy `.env.example` to `.env` and fill in the keys as its comments
say, then `make db-up` (Docker Compose reads `.env`; port 5432 must be free). The Makefile
does not read `.env`: export `TEST_DATABASE_URL` in the shell (the local URL is in
`.env.example`). Compose names the database volume after the folder, so two copies in folders
of the same name share it; set `COMPOSE_PROJECT_NAME` to keep them apart.

**Caution:** when `TEST_DATABASE_URL` is set, every test run (`make check` included) drops
and recreates the tables in that database: point it only at a throwaway test database.
Re-running `scripts.demo.seed` deletes the demo database in `data/demo/`.

## Tests

| Command | What it runs |
|---|---|
| `make check` | lint, types, harness self-test, ADR check and every test on SQLite (the dev loop) |
| `make check-pg` | the same tests on PostgreSQL (`make db-up` and `TEST_DATABASE_URL` first) |
| `make gate-functional` | the functional CI gate on PostgreSQL |
| `make gate-security` | gitleaks, bandit, pip-audit, leakage and access-control negative tests (needs gitleaks and a clone) |
| `make security-core` | the same without gitleaks; use this from the zip |
| `make gate-ai` | the no-rejection tests, then the eval gate replaying the recorded model replies (no key needed) |
| `make sim` | the three failure simulations (about 8 minutes, `evidence/failure-sims.md`) |

In a folder unzipped from `git archive` on 2026-12-19 (main at 70f1dda), `make check` passed
(3,007 tests, one expected Pillow warning) in about 7 minutes on an Apple silicon laptop shared
with other jobs, and `make demo-check` passed 103/103 steps without a model key
([evidence/zip-dry-run.md](evidence/zip-dry-run.md)). The latest CI run recorded in
[evidence/ci-runs/](evidence/ci-runs/README.md), run [50687754102](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50687754102) on main at 094f0bb (2026-12-20 UTC, after PRs #158 to #162), passed every job:
3,304 tests on SQLite and on PostgreSQL, security job 156, eval gate PASS. Earlier runs: [50426444036](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50426444036)
on ea35826 (2026-12-19) passed every job with 2,960 tests on SQLite and on PostgreSQL, and
[50525223177](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50525223177) on b8b71b4 (2026-12-19) with 3,007. The PostgreSQL
targets took 13 to 15 minutes each in the 2026-12-16 dry run; they were not repeated locally.

`make help` lists the rest. Results of each are summarised in
[docs/release-notes.md](docs/release-notes.md).

## Data

The datasets are not in git (`/data/` is ignored) and must not go into the submission zip (the few
modified, attributed photos in `tests/fixtures/synthetic/` are the exception, ADR-030).
Download them as below. Licences were checked on the source pages on 2026-12-12.

| Dataset | Source and attribution | Licence | Put it at |
|---|---|---|---|
| Vehicle Insurance Claim Fraud Detection (15,420 rows, 33 columns) | Shivam Bansal, [Kaggle](https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection) | CC0: Public Domain | `data/fraud_oracle.csv` |
| insurance_claims (1,000 rows, 40 columns) | AQQAD, Abdelrahim (2023), [Mendeley Data, V2](https://data.mendeley.com/datasets/992mh7dk9y/2), doi:10.17632/992mh7dk9y.2 | CC BY 4.0 | `data/insurance_claims/insurance_claims.csv` |
| Car Damages Kaggle, v1 (2,116 images, 8 damage classes) | AI Proyect, [Roboflow Universe](https://universe.roboflow.com/ai-proyect/car-damages-kaggle) | CC BY 4.0 | `data/Car Damages Kaggle.v1i.coco-segmentation/` |

### How to download

1. Kaggle (sign-in required): download the dataset zip and extract `fraud_oracle.csv` into `data/`.
2. Mendeley: download `insurance_claims.csv` into `data/insurance_claims/`.
3. Roboflow (sign-in required): open [version 1](https://universe.roboflow.com/ai-proyect/car-damages-kaggle/dataset/1),
   choose *Download Dataset*, format **COCO Segmentation**, *Download zip to computer*, and
   extract the zip into the folder in the table.

SHA-256 of the files used here:

```text
8b6aa59764ef4f8b058598d3e8f325ef3623f52f4b1cd4ef946baebb5ccfa9a6  data/fraud_oracle.csv
be11b9370c0cda353a4519832803d07bb90a494e91dfd9d56a85aa4093ba5378  data/insurance_claims/insurance_claims.csv
0a96504d1fcaac43a7ab6d8e9c05a98f89603e7a7b396c347daf5bf74d1b3dc7  data/Car Damages Kaggle.v1i.coco-segmentation/train/_annotations.coco.json
ea0befc1359c4a471a4628e3c528ed8346ee08ade6a9e3ae720901cae9b3fb0d  data/Car Damages Kaggle.v1i.coco-segmentation/valid/_annotations.coco.json
1b5dcc8c96dd6e9bc40634342c9dd03de008db20129044c3f0537c8e020b2c06  data/Car Damages Kaggle.v1i.coco-segmentation/test/_annotations.coco.json
```

### Things to know before using the data

- Missing values: Kaggle has `Age = 0` in 320 rows; Mendeley marks missing values with `?` and
  has an empty column `_c39`.
- Roboflow has 814 source images. Train holds three augmented copies of each; valid and test
  hold one. Group by the file name before `.rf.` and use one copy per source image, or photo
  reuse checks will fire on the augmented copies.
- Category id 0 (`car-damages`) in the COCO files has no annotations; skip it.
- The photos have no Exif data. They have not been reviewed for number plates or faces:
  blur them before any model sees them.

Synthetic data (policy wording, claims, documents, photos with plates, fraud cases and labels) comes
from `uv run python -m scripts.datagen` ([scripts/datagen](scripts/datagen/README.md)). The committed
copy in `tests/fixtures/synthetic/` includes photos derived from the Roboflow dataset (CC BY 4.0, see
its `ATTRIBUTION.md`).

### Regenerating the dataset

1. Download the three datasets as above (the generator needs the Roboflow photos).
2. `uv run python -m scripts.datagen` writes the synthetic set into `data/synthetic/`
   (git-ignored); `--out tests/fixtures/synthetic` refreshes the committed fixtures, and
   `--photos-source DIR` points at the Roboflow folder when it is not under `data/`. Every
   file's SHA-256 is in the output's `manifest.json`.
3. Re-seed the demo from the committed fixtures with `uv run python -m scripts.demo.seed`.
4. The volume set (generator v2, [scripts/datagen/v2](scripts/datagen/v2/README.md)) needs all
   three datasets: `uv run python -m scripts.datagen.v2` writes `data/synthetic_v2/` (about
   35 s, 200 MB, seed 20261215), `uv run python -m scripts.datagen.v2.load` runs it through the
   API offline into `data/volume_v2/` (fake model, about 17 minutes) and
   `uv run python -m scripts.datagen.v2.measure` writes the fraud and fairness numbers to
   `evidence/datagen-v2/`.

The committed set is small (ten claims from generator v1 plus 18 claims on the new wordings,
W103): it is the set the tests, the eval gate and the demo use. The volume set of generator v2
maps the 15,420 Kaggle claims and the 1,000 Mendeley policies to Indian claims with synthetic
identities and adds the 2,600-claim Chennai flood, 1,500 photos, 1,000 documents, 2,000 emails
and five labelled scenarios (W142, W159-W162); only its manifest, metrics and a 12-claim
canary sample are committed ([evidence/datagen-v2/](evidence/datagen-v2/README.md)). The
comparison row by row is in [docs/exceptions-and-limitations.md](docs/exceptions-and-limitations.md) §4.

### Schema extensions

The PDF's minimum schemas (Claims, Coverage Results, Payments) are extended in
[app/models.py](app/models.py), [app/fraud/models.py](app/fraud/models.py),
[app/copilot/models.py](app/copilot/models.py) and [app/domain.py](app/domain.py), the
single source of truth. Money is integer paise exposed as Decimal rupees (ADR-013); the claim
status has no rejection value (ADR-008).

| PDF table | Where it lives and what was added |
|---|---|
| Claims | `claims` (sensitive fields hold tokens; clear values in `vault_entries`, ADR-002), one claim per incident (unique policy token, plate token and incident date); `claim_parties` links garages and claimants (ADR-071) |
| Coverage Results | `coverage_assessments` (one run, with wording and prompt versions), `coverage_results` (per condition, clause and evidence page as composite foreign keys, ADR-023), `coverage_missing_documents` |
| Payments | `payment_requests` (amount, reason, clause, excess reason code, required approver role, reserve at proposal, hold reason), `approvals` (bound by a keyed MAC to the terms and the payee version, ADR-009), `payment_ledger` (one row per executed payment); payee versions in `payees` (ADR-070) |
| Added | documents and pages (`documents`, `document_originals` encrypted, `document_pages`, `document_warnings`, ADR-026), `extracted_facts`, `document_chunks` (vectors), `policy_wordings`, `policy_clauses`, `policy_schedules`, `part_material_sets`, `part_materials`, `recommendations` (ADR-060), repair estimates and rates, `fraud_checks`, `fraud_signals`, `fraud_signal_links`, `investigation_cases`, `investigation_signal_citations`, `investigation_notes` (ADR-078), `audit_events` and `audit_head` (hash chain, ADR-015), `idempotency_records` (ADR-016), `trace_spans` and `trace_claims` (ADR-115), `users` |

The PDF's ground-truth columns `gt_fraud` and `gt_coverage` are not on the claims table: they
live in the evaluation-only table `eval_claim_labels` (ADR-024), which the application never reads.

Scans without a text layer are read by a local [Tesseract](https://github.com/tesseract-ocr/tesseract)
(`brew install tesseract`, or `apt-get install tesseract-ocr`); without it, scans are stored and
wait for OCR (`pending`), and `tests/integration/test_intake_ocr.py` fails with that message.

## Run with Docker (graders, Windows)

For a machine without uv, Tesseract or `make` (Windows included), with
[Docker Desktop](https://docs.docker.com/desktop/) running (Compose 2.24 or later). From the
unzipped folder (the one with `docker-compose.demo.yml`), start it:

```bash
docker compose -f docker-compose.demo.yml up --build -d --wait
```

The command returns when every service answers its health check (exit code 0). Then open
the web UI at <http://127.0.0.1:8700> (the API is at <http://127.0.0.1:8000>) and follow
[docs/demo-script.md](docs/demo-script.md), picking the user in the account menu at the top
right. Stop it and remove the demo data:

```bash
docker compose -f docker-compose.demo.yml down -v
```

- **First run.** It needs the internet: it downloads the base image, the Python packages,
  Tesseract and the embedding model. Measured on one Mac with the base images already
  pulled: build 276 s and start-up 23 s (linux/arm64); a linux/amd64 build, as a Windows PC
  makes, under emulation: build 425 s and start-up 46 s. The image is 1.67 GB on linux/amd64 (1.56 GB on
  arm64); the build keeps its intermediate layers on top of that (not measured). Every `up`
  re-seeds the demo data, as `make demo` does.
- **Without a model key** (the graders' case: no key is needed). You see the recommendation
  and the reserve, the fraud signals, payout approval by role and its refusals, the payee
  change that voids an approval, masking and audited reveal, the trace and the audit trail.
  Extraction, the coverage check with citations, the photo damage run and the injury
  summary of the demo's claims answer with the **real model's recorded replies** (recorded
  once in a sandbox, replayed through the same gateway checks, ADR-172, ADR-179): each is
  marked "Recorded model reply / 録音した応答" on screen and in the API (`recorded_stages`,
  `recorded_reply`) and audited (`demo.recorded_reply`). Anything the recording does not
  hold (copilot answers, a document or photo you upload) shows "held: llm_unavailable".
  More evidence is in the repository, for graders with or without Docker: `make gate-ai` replays
  the recorded model replies with no key ([evidence/metrics.md](evidence/metrics.md), also
  printed by the ai-quality job of CI), the live red-team run
  ([evidence/redteam-live.md](evidence/redteam-live.md)), the damage stage on labelled photos
  ([evidence/damage-public.md](evidence/damage-public.md)) and the index
  [evidence/README.md](evidence/README.md).
- **With a key** (the owner): put `OPENAI_API_KEY=...` in `.env` in this folder, or set it in
  the shell, before `up`. Only the API container gets it, and it is never written into the
  image. The Compose demo with a key has not been run yet (W281).
- **A port in use:** set `DEMO_API_PORT` or `DEMO_WEB_PORT`
  (`DEMO_WEB_PORT=8710` in `.env`, or `$env:DEMO_WEB_PORT="8710"` in PowerShell). Ports are
  published on 127.0.0.1 only.
- Tried on macOS (Apple silicon) only; **Windows: not run** (W281, ADR-153). Development and
  `make demo` below stay as they are.

## Run the API and the web UI (demo)

From the repository root, after *Setup*. One command starts everything (ADR-142):

```bash
make demo
```

It re-seeds the demo data, starts the API and the web UI on 127.0.0.1 (ports 8000 and 8700,
or the next free ones), waits until both answer, opens the web UI in the browser and prints
the URLs, whether the model key is set ("set" or "not set", never the value), the token file
and a checklist of the scenes in [docs/demo-script.md](docs/demo-script.md). Ctrl-C stops both;
if one stops, the other is stopped too and the exit code is shown.

- `make demo KEEP=1` keeps the current data (no re-seed).
- `make demo ENV_FILE=.env` loads your key file into the API process only (`uv run --env-file`);
  the web UI never gets the key, and nothing reads or prints it. Without it a model stage is
  answered from the real model's recorded reply where the recording holds that prompt,
  marked as recorded, and is otherwise "held: llm_unavailable" (fail closed, ADR-179).
- `make demo OPEN=0` does not open the browser.
- `make demo-check` walks the demo's scenes over HTTP on its own seed (`data/demo-check/`) and
  its own API, without the key, and prints ✓/✗ per step with the expected and the actual code
  (about 10 seconds; exit 1 if a step differs). It never touches a running `make demo`.
- `make demo-warm` downloads the local embedding model once (about 64 MB, needs the network)
  into `data/models/fastembed/`, which `make demo` uses and a re-seed keeps (W202).

The launcher is for a local demo on one machine and needs to bind local ports (W212). The
manual steps below do the same by hand, as a fallback.

### The web UI (ADR-151, ADR-169)

The web UI in `web/` is a FastAPI + Jinja + [htmx](https://htmx.org/) app and the only UI
(ADR-169, 2026-12-17: the Streamlit workbench was removed; its screens are kept as
screenshots in [evidence/streamlit-ui/](evidence/streamlit-ui/README.md)). It is a thin
client of the API: every decision and every refusal comes from the API. It was redesigned
from the business flow following Material Design 3 (ADR-151 third revision;
[docs/ux/web-redesign.ja.md](docs/ux/web-redesign.ja.md),
[docs/ux/wireframes.html](docs/ux/wireframes.html)): a navigation rail (My work, Claims,
Approvals, Investigations, Oversight, and New claim), My work with the claims waiting on you
first and the selected claim's next step beside the list, the claim with its stepper, a
next-step card and tabs that follow the work (Assessment, Evidence, Payout, Investigation,
History) beside the Copilot pane, approvals as list and detail with the payout's basis and
the checks before you approve, and an English/日本語 switch in the top bar. Pick the user in
the account menu at the top right. The [claim checklist](docs/adr/ADR-173-claim-work-guidance.md)
links to four checks. Recalculate after running them to refresh the saved results. A
payout proposal starts blank and shows the estimate and reserve for comparison.

- The browser walk of Q1 (outside `make check`; needs Google Chrome; installs Playwright into
  the `browser` dependency group; no browser download):
  `uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests`
  (`WEB_EVIDENCE=1` also saves the screenshots in `evidence/web-ui/`). See
  [evidence/web-ui.md](evidence/web-ui.md).

### Manual start (fallback)

No model key is needed. Load the data:

```bash
uv run python -m scripts.demo.seed
```

Start the API and leave it running (it prints nothing until a request arrives):

```bash
uv run python -m scripts.demo.serve
```

In a second terminal, start the web UI:

```bash
uv run python -m web.serve --host 127.0.0.1 --port 8700
```

It talks to the API at `WEB_API_URL` (default `http://127.0.0.1:8000`) with the demo users in
`WEB_TOKENS_FILE` (default `data/demo/tokens.json`, written by the seed).

Open <http://127.0.0.1:8700>, pick `adjuster_a` in the account menu at the top right, and
follow [docs/demo-script.md](docs/demo-script.md). Stop both with Ctrl-C.

**If port 8000 is taken** (`address already in use`), do not just start the web UI: it
would talk to whatever is on 8000. Start the API with `--port 8010` and the web UI with
`WEB_API_URL=http://127.0.0.1:8010` (or `--api-url`); `--port` changes the web UI's own port.

- `scripts.demo.seed` makes a fresh SQLite database in `data/demo/` (git-ignored), with generated
  keys in `data/demo/demo.env` and twelve demo users, one per role, whose tokens go to
  `data/demo/tokens.json` (both mode 0600). It loads the policy wording, schedules, repair rates and
  the ten synthetic claims, and sets up the scenes of `docs/demo-script.md`. It also files the
  four business-flow claims CL-60101 to CL-60104 (ADR-172, ADR-175) and runs the model stages of all
  four (CL-60104 only its checks before the licence upload) and of the batch with the real model's
  recorded replies (ADR-179), so the main flow and Q1, Q2 and Q4 run with no key;
  the TOKEN_PEPPER in `demo.env` is a fixed, published test value for that (W370). Re-run it to
  start over (under 30 seconds). It prints log lines, then one `filed CL-…` line per claim, the
  stages completed from recorded replies and the path of the token file; no personal values.
- `scripts.demo.serve` runs the API on `http://127.0.0.1:8000`. The demo user in the account
  menu is demo-only identity: the API decides every request from the user's token (ADR-097, W100).
- Model: put `OPENAI_API_KEY` in the API's environment before `scripts.demo.serve` (for example
  `export OPENAI_API_KEY=...` in that terminal). Without it the API answers a model stage or a
  document summary from the recorded replies where the recording holds that prompt (marked and
  audited, ADR-179) and holds everything else, copilot answers included, as "held:
  llm_unavailable", storing nothing. Document search runs locally but shows "None." until an extraction (which needs the
  key) has indexed the documents; recommendation and reserve, fraud signals, approvals and payee changes work
  without it (W102).
- The first document search downloads the local embedding model (about 64 MB) and takes some
  tens of seconds. It is kept under the system temp folder, which the OS may clear. To have it
  ready offline, set `FASTEMBED_CACHE_PATH` to a lasting folder (in the API's terminal too) and
  run `uv run python -c "from app.llm.embeddings import LocalEmbedder; LocalEmbedder().embed(['warm-up'])"`.
- In the Claude Code sandbox, binding ports needs `sandbox.network.allowLocalBinding: true`.

The web UI is a thin client: every screen calls the HTTP API, so `WEB_API_URL` (or `--api-url`)
points it at another API and `WEB_TOKENS_FILE` (or `--tokens-file`) at another token file.
