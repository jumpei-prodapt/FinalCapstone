# AI-Powered Motor Insurance Claims Copilot (prototype)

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

In a folder unzipped from `git archive` on 2026-12-16 (main at 78c288a), `make check` passed
(1,703 tests, one expected Pillow warning) in about 7 minutes on an Apple silicon laptop that
was also running another test job. The PostgreSQL targets took 13 to 15 minutes each
([evidence/zip-dry-run.md](evidence/zip-dry-run.md)). On a later main (f9c6454, 2026-12-16)
`make check` passed 2,124 tests in a clone (2,126 on a841025, after #82), and CI run
[49771868337](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49771868337) passed
every job; the zip dry run has not been repeated on that main.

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

## Run the API and the workbench (demo)

From the repository root, after *Setup*. One command starts everything (ADR-142):

```bash
make demo
```

It re-seeds the demo data, starts the API and the workbench on 127.0.0.1 (ports 8000 and 8501,
or the next free ones), waits until both answer, opens the workbench in the browser and prints
the URLs, whether the model key is set ("set" or "not set", never the value), the token file
and a checklist of the scenes in [docs/demo-script.md](docs/demo-script.md). Ctrl-C stops both;
if one stops, the other is stopped too and the exit code is shown.

- `make demo KEEP=1` keeps the current data (no re-seed).
- `make demo ENV_FILE=.env` loads your key file into the API process only (`uv run --env-file`);
  the workbench never gets the key, and nothing reads or prints it. Without it the model stages
  answer "held: llm_unavailable" (fail closed).
- `make demo OPEN=0` does not open the browser.
- `make demo-check` walks the demo's scenes over HTTP on its own seed (`data/demo-check/`) and
  its own API, without the key, and prints ✓/✗ per step with the expected and the actual code
  (about 10 seconds; exit 1 if a step differs). It never touches a running `make demo`.
- `make demo-warm` downloads the local embedding model once (about 64 MB, needs the network)
  into `data/models/fastembed/`, which `make demo` uses and a re-seed keeps (W202).

The workbench adapts the English Copilot V3 mock to Streamlit, using Apple's
[Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines/)
as a reference. See [Workbench UI design and scope](docs/workbench-v3-ui.md).

The launcher is for a local demo on one machine and needs to bind local ports (W212). The
manual steps below do the same by hand, as a fallback.

### Manual start (fallback)

No model key is needed. Load the data:

```bash
uv run python -m scripts.demo.seed
```

Start the API and leave it running (it prints nothing until a request arrives):

```bash
uv run python -m scripts.demo.serve
```

In a second terminal, start the workbench:

```bash
uv run streamlit run ui/app.py --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false
```

Open the URL it prints (normally `http://127.0.0.1:8501`), pick `adjuster_a` under *Demo
identity* in the sidebar, and follow [docs/demo-script.md](docs/demo-script.md). Stop both
with Ctrl-C.

**If port 8000 is taken** (`address already in use`), do not just start the workbench: it
would talk to whatever is on 8000. Start the API with `--port 8010` and the workbench with
`WORKBENCH_API_URL` set:

```bash
WORKBENCH_API_URL=http://127.0.0.1:8010 uv run streamlit run ui/app.py --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false
```

- `scripts.demo.seed` makes a fresh SQLite database in `data/demo/` (git-ignored), with generated
  keys in `data/demo/demo.env` and twelve demo users, one per role, whose tokens go to
  `data/demo/tokens.json` (both mode 0600). It loads the policy wording, schedules, repair rates and
  the ten synthetic claims, and sets up the scenes of `docs/demo-script.md`. Re-run it to start
  over (under 20 seconds). It prints log lines, then one `filed CL-…` line per claim and the
  path of the token file; no personal values.
- `scripts.demo.serve` runs the API on `http://127.0.0.1:8000`. The demo user in the sidebar is
  demo-only identity: the API decides every request from the user's token (ADR-097, W100).
- Model: put `OPENAI_API_KEY` in the API's environment before `scripts.demo.serve` (for example
  `export OPENAI_API_KEY=...` in that terminal). Without it extraction, the coverage checklist,
  the photo damage run, chat and document summaries answer "held: llm_unavailable" and store
  nothing. Document search runs locally but shows "None." until an extraction (which needs the
  key) has indexed the documents; recommendation and reserve, fraud signals, approvals and payee changes work
  without it (W102).
- The first document search downloads the local embedding model (about 64 MB) and takes some
  tens of seconds. It is kept under the system temp folder, which the OS may clear. To have it
  ready offline, set `FASTEMBED_CACHE_PATH` to a lasting folder (in the API's terminal too) and
  run `uv run python -c "from app.llm.embeddings import LocalEmbedder; LocalEmbedder().embed(['warm-up'])"`.
- In the Claude Code sandbox, binding ports needs `sandbox.network.allowLocalBinding: true`.

The workbench is a thin client: every screen calls the HTTP API, so `WORKBENCH_API_URL` points it
at another API and `WORKBENCH_TOKENS_FILE` at another token file.
