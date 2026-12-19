# Submission zip dry run

What a panel member does with the zip, rehearsed by an AI agent: build it with `git archive`,
unzip it into a new folder outside the repository and follow the README from scratch, without
a model key (pattern B). The latest run is first; the earlier runs follow.

## 2026-12-19 final zip run, main at 70f1dda (after #154)

The zip run repeated on the final code: main 70f1dda, after #154 (ADR-100 revised: the CI
`check` job's limit raised from 15 to 50 minutes and `functional` from 20 to 55 in
`.github/workflows/ci.yml`, W385; one demo-outcome test changed). The app itself is unchanged
since 5406b9c, so the phase-1 walk below still describes it. Same set-up: empty `HOME` and
`TMPDIR`, no `OPENAI_API_KEY`, no `.env`, the unzipped folder's own `data/`; 12 GB free at the start.

| # | Step | Result | Time |
|---|---|---|---|
| 1 | `git archive` from 70f1dda, unzip into a new empty folder | **1,118 files**, the same as `git ls-tree -r`; **23.4 MB zipped (23,436,746 bytes)**, 36 MB unpacked. No `.env`, `data/`, `research/`, `.venv` or `.claude/`; no image or PDF added or changed since 4a5167e | about 1 s |
| 2 | Canary scan (harness LeakScanner, 691 text files outside `tests/` and `eval/`, 56 binary skipped) | the **same 10 files** as 4a5167e and 5406b9c, no new one | - |
| 3 | `uv sync --frozen`, empty cache | pass | 176 s (72 s at 5406b9c; the downloads were slower this time) |
| 4 | `make check` | pass: harness self-test 226 passed, then **3,007 passed**, 1 warning (the same Pillow warning) | 6 min 57 s |
| 5 | `make demo-check` | pass: **103/103 steps as expected**, exit 0 | 12 s |
| 6 | `make demo OPEN=0` | pass: API on 8000, web UI on 8700, "Model key: not set" | 57 s to both answering, including the first download of the embedding model |
| 7 | CL-60104 by `curl` (fraud check and recalculation through the web UI's routes, then the upload as in phase 1 below) | before: 4/4, `standard_review`, ₹14,000.00. Upload: HTTP 200, held `llm_unavailable` (HTTP 202), `standard_review`; after: 1/4 (extraction on hold, coverage and fraud "Check again"), the same reasons and audit rows (`document.received`, `extraction.held`, `recommendation.completed`, `reserve.set`) | 0.06 s |
| 8 | Stop with one SIGINT to the launcher | pass: "stopped", both ports free, no process left | - |
| 9 | **Docker demo** from the unzipped folder (README "Run with Docker"): `docker compose -f docker-compose.demo.yml up --build -d --wait`, no key in the shell, no `.env` | pass, exit 0: image `claims-copilot-demo:local` 1.1 GB, built with no earlier image of the demo (4 build steps from Docker's cache); the seed exited 0, API and web UI healthy. `/healthz` 200; as `adjuster_a` CL-30418 opens at 3/4 with three "Recorded model reply" badges, and *Run coverage check* is answered from the recording (badge; OD-2.1 met, DF-2 and EX-3 unclear), HTTP 200 | 121 s in all: about 102 s build, about 19 s from the seed's start to both healthy |
| 10 | `docker compose -f docker-compose.demo.yml down -v` | pass: containers, network and the `demo-state` volume removed; ports 8000 and 8700 free. The image is left in Docker (1.1 GB) | 1 s |
| 11 | LeakScanner over the outputs of steps 3–10 (19 files) | 0 canary hits | - |

The temporary folders were deleted afterwards. Not run: `make gate-ai`, `make security-core`,
PostgreSQL and Windows.

## 2026-12-19 final verification, main at 5406b9c (after #153 and #152)

The re-run on the code after #148–#151 (docs and CI records), #153 (claims operations view,
ADR-180) and #152 (the keyless demo answers Q1, Q2 and Q4 from recorded replies, ADR-179;
`make demo-check` grew to 103 steps). Same machine and set-up as the 4a5167e run: macOS (Apple
silicon), no `OPENAI_API_KEY`, no `.env`, nothing read from the owner's demo on port 8001. Run in
two phases by an AI agent: the app's behaviour in a worktree with its own `data/`, then the zip.

### Phase 1: the app on main 5406b9c (worktree, own `data/`)

| # | Step | Result | Time |
|---|---|---|---|
| 1 | `make demo-check` | pass: **103/103 steps as expected**, exit 0 | 17.6 s |
| 2 | `make demo OPEN=0` | pass: API on 8002, web UI on 8702 (8000 and 8700 were taken by another session's old demo), "Model key: not set" | both answered between 36 s and 64 s after the start (not timed closer), including the first download of the embedding model (31 s) |
| 3 | Walk in the agent's browser pane, following [demo-script.md](../docs/demo-script.md) | **Q1** CL-30418: checklist 3/4, extraction, coverage and damage each badged "Recorded model reply"; `standard_review`, reserve ₹1,79,000.00 (OD-1, ZD-1, DF-1, OD-4); *Run coverage check* answered from the recording with the badge: `accidental_external_damage` met (OD-2.1 p.2), `within_policy_period` unclear (DF-2), `valid_driving_licence` unclear (EX-3). **Q2**: 14 claims, 5 signals on 5 claims, 5 investigation candidates, CL-60101 the fast-track candidate (₹26,750.00); the batch screen itself shows no badge, the claims' checklists do. **Q4** `injury_handler`: the summary badged, pages 7, 8 and 19 not read. **Q5**: ₹4,20,000 on CL-30418 refused `excess_reason_required`. **Q6** `garage_partner`: the Copilot refused `role`. **Q3** not walked in the pane (`make demo-check` covers it over HTTP). Q3, Q5 and Q6 call no model, so they carry no badge | - |
| 4 | Claims operations (`/monitoring/claims`, E39) | as `claims_manager`: 14 open claims, recommendations fast_track 1, standard_review 8, refer_to_investigation 5 (fast-track rate 7.1 %). As `adjuster_a`: refused `role` (HTTP 403) | - |
| 5 | Payout approval on CL-60101 | `adjuster_a` proposes ₹26,750 (OD-2.1): routed to `adjuster`. On its card (`/approvals?p=<id>`) the requester sees *Approve* with the warning "You requested this payout…"; pressing it is refused **`self_approval`**, audit row `payment.approve` denied, reason `self_approval`. `adjuster_b` approves; `settlement_service` executes: `paid`; a second execute answers `paid` again; one `payment.executed` row | - |
| 6 | CL-60104 before the upload (`adjuster_a`: *Check this claim*, *Recalculate and view assessment*) | 4/4 checks completed, `standard_review`, reason `coverage_unclear`, reserve ₹14,000.00 | - |
| 7 | **CL-60104 upload** by the same `curl` path as the 4a5167e run (`POST /claims/CL-60104/supplement` as `adjuster_a`, the page's CSRF token, the form's key, `data/demo/CL-60104-licence.pdf`, 862 bytes) | **the same as at 4a5167e**, recorded replies or not: HTTP 200, "Document received"; reassessment held **`llm_unavailable` (HTTP 202)**; recommendation **`standard_review`**. A document added on stage is never answered from the recording | under 1 s |
| 8 | Read back | checklist 1/4: extraction "On hold", coverage "Check again" (still badged, W386), damage completed (badged), fraud "Check again"; reasons `stage_not_checked` (coverage, extraction, fraud) and `coverage_unclear`; reserve ₹14,000.00; the claim's `recorded_stages` now coverage and damage; audit rows `document.received`, `extraction.held`, `recommendation.completed`, `reserve.set` by `adjuster_a`. The Evidence tab lists 2 documents before and 3 after (the 4a5167e record's "4 documents" was read another way; not compared) | - |
| 9 | Stop with one SIGINT to the launcher started here | pass: "stopping the API and the web UI", "stopped", exit 0; both ports free, no process of the run left | - |
| 10 | Docker demo (README "Run with Docker") | not run at this point: Docker Desktop was not running (no socket). Run later on 70f1dda, above | - |
| 11 | Browser tests (E33): `WEB_EVIDENCE=1 uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests`, browser already in the local cache | first **4 passed, 1 failed**: `test_claim_desk` still expected CL-30418 to open at 0/4; since ADR-179 it opens at 3/4. The test was updated in this change (3/4 with the badge on the three recorded stages, 4/4 after the fraud check), then **5 passed** (73 s) ([web-ui.md](web-ui.md)) | 73 s |
| 12 | LeakScanner (harness) over the demo and demo-check output, their app logs, the browser-test output, the captured pages and API replies | 0 canary hits (14 files) | - |

### Phase 2: the zip of main 5406b9c

`origin/main` was still 5406b9c when phase 2 started (the test-speed change of another session
had not merged; the owner said to go on). `HOME` and `TMPDIR` pointed at new empty folders, so uv
downloaded Python and every package into an empty cache. 12 GB of disk free at the start.

| # | Step | Result | Time |
|---|---|---|---|
| 1 | `git archive` from origin/main 5406b9c, unzip into a new empty folder | **1,118 files**, the same as `git ls-tree -r`; **23.4 MB zipped (23,433,941 bytes)**, 36 MB unpacked. No `.env`, `data/`, `research/`, `.venv` or `.claude/`; no image or PDF added or changed since 4a5167e | about 1 s |
| 2 | Canary scan (harness LeakScanner, 691 text files outside `tests/` and `eval/`, 56 binary skipped) | the **same 10 files** as 4a5167e (the same scan of 4a5167e: 665 text files, those 10), no new one | - |
| 3 | `uv sync --frozen`, empty cache | pass | 72 s |
| 4 | `make check` | pass: harness self-test 226 passed, then **3,007 passed**, 1 warning (the same Pillow decompression-bomb warning) | 7 min 4 s |
| 5 | `make demo-check` | pass: **103/103 steps as expected**, exit 0 | 12 s |
| 6 | `make demo OPEN=0` | pass: API on 8000, web UI on 8700 (free by then), "Model key: not set" | 45 s to both answering, including the first download of the embedding model |
| 7 | CL-60104 by `curl` as in phase 1 (the fraud check and recalculation through the web UI's routes first) | before: 4/4, `standard_review`, ₹14,000.00. Upload: HTTP 200, held `llm_unavailable` (HTTP 202), `standard_review`; after: 1/4, the same reasons and audit rows as phase 1 | 0.06 s |
| 8 | Stop with one SIGINT to the launcher | pass: "stopped", both ports free, no process left | - |
| 9 | LeakScanner over the outputs of steps 3–8 (15 files) | 0 canary hits | - |

The temporary folders were deleted afterwards. Not run here: Docker Compose (Docker Desktop not
running then; run on 70f1dda, above), `make gate-ai`, `make security-core`, PostgreSQL and Windows.

## 2026-12-19 final re-run, main at 4a5167e (after #147)

The short re-run on the final code, after #145 (ADR-178, the licence-page check in
`app/coverage.py`), #146 (the morning repeat record) and #147 (ADR headers): 20 files changed
since 19c1a48. Same machine and set-up as the morning repeat (empty `HOME` and `TMPDIR`, no
`OPENAI_API_KEY`, no `.env`, the unzipped folder's own `data/`, port 8001 and the owner's demo
left alone).

| # | Step | Result | Time |
|---|---|---|---|
| 1 | `git archive` from origin/main 4a5167e, unzip into a new empty folder | 1,087 files, the same as `git ls-tree -r`; 23.4 MB zipped (23,355,632 bytes). No `.env`, `data/`, `research/`, `.venv` or `.claude/`; no image or PDF added or changed since 19c1a48 | about 1 s |
| 2 | Canary scan (harness LeakScanner, 680 text files outside `tests/` and `eval/`) | the same 10 files as at 782feb6, no new one | - |
| 3 | `uv sync --frozen`, empty cache | pass | 70 s |
| 4 | `make check` | pass: harness self-test 226 passed, then **2,960 passed**, 1 warning (the same Pillow warning) | 7 min 25 s |
| 5 | `make demo-check` | pass: **97/97 steps as expected**, exit 0 | 12 s |
| 6 | `make demo OPEN=0` | pass: API on 8002, web UI on 8702, "Model key: not set" | 49 s to both answering |
| 7 | CL-60104 before the upload (web UI, `adjuster_a`: *Check this claim*, *Recalculate and view assessment*) | 4/4 checks completed, `standard_review`, reason `coverage_unclear` | - |
| 8 | **CL-60104 upload** by the same `curl` path as the morning repeat (`POST /claims/CL-60104/supplement` as `adjuster_a`, the page's CSRF token and form key, `data/demo/CL-60104-licence.pdf`, 862 bytes) | **accepted**: HTTP 200, "Document received"; reassessment held **`llm_unavailable` (HTTP 202)**; recommendation recomputed: **`standard_review`** | under 1 s |
| 9 | Read back from the API | 4 documents, the new one `attached`, OCR `done`; stages extraction `held`, coverage and fraud `stale`, damage `completed`; reasons `stage_not_checked` (coverage, extraction, fraud) and `coverage_unclear`; reserve ₹14,000.00; audit rows `document.received`, `extraction.held`, `recommendation.completed`, `reserve.set` by `adjuster_a` | - |
| 10 | Stop the demo with one SIGINT to the launcher started here (as one Ctrl-C) | pass: "stopping the API and the web UI", "stopped", no traceback; both ports free, no process of the run left | - |
| 11 | LeakScanner over the demo output, the demo-check output and its app log, the `make check` output and the upload's reply page | 0 canary hits | - |

The traceback seen in the morning repeat came from two stop signals in a row; one signal
stops the launcher cleanly here. Not run: the other scenes' screens (covered by `make demo-check`
over HTTP), `make gate-ai`, `make security-core`, PostgreSQL, Compose and Windows.

## 2026-12-19 morning repeat, main at 19c1a48 (after #144)

The short repeat on the commit planned for submission, following "Morning repeat on the final
commit" below. Since 782feb6, #140 (test coverage), #141 (demo script order), #142 (this record), #143 (red-team
scripts and tests) and #144 (submission docs) were merged: 28 files changed. Same machine and
the same set-up as the 782feb6 run: macOS (Apple silicon), `HOME` and `TMPDIR` pointed at new
empty folders, no `OPENAI_API_KEY`, no `.env`, the unzipped folder's own `data/`. Other
sessions' jobs and another demo server (port 8001, left alone) were running on the same laptop.

| # | Step | Result | Time |
|---|---|---|---|
| 1 | `git archive` from origin/main 19c1a48, unzip into a new empty folder | 1,082 files, the same as `git ls-tree -r`; 23.3 MB zipped (23,339,899 bytes), 35 MB unpacked. No `.env`, `data/`, `research/`, `.venv` or `.claude/` | about 1 s |
| 2 | Canary scan (harness LeakScanner, 676 text files outside `tests/` and `eval/`) | the same 10 files as at 782feb6, no new one | - |
| 3 | Images and PDFs added or changed since 782feb6 | none | - |
| 4 | `uv sync --frozen`, empty cache | pass | 68 s |
| 5 | `make check` | pass: harness self-test 226 passed, then **2,946 passed**, 1 warning (the same Pillow warning) | 7 min 14 s |
| 6 | `make demo-check` | pass: **97/97 steps as expected**, exit 0 | 11 s |
| 7 | `make demo OPEN=0` | pass: re-seeded, API on 8002 and web UI on 8702 (the first free ports), "Model key: not set" | 44 s to both answering, including the first download of the embedding model |
| 8 | CL-60104 before the upload (web UI as `adjuster_a`: *Investigation* → *Check this claim* → *Recalculate and view assessment*) | 4/4 checks completed, `standard_review`, reason `coverage_unclear` | - |
| 9 | **CL-60104 upload**: `data/demo/CL-60104-licence.pdf` (862 bytes, written by the seed) sent to the web UI's `POST /claims/CL-60104/supplement` as `adjuster_a`, the way the *Upload and reassess* button sends it (the page's CSRF token in `X-CSRF-Token`, the form's `idempotency_key`, multipart); over HTTP with `curl`, because the agent's browser cannot pick a file without a prompt | **accepted**: HTTP 200, "Document received"; the reassessment answered "Held: the model is not available …" **`llm_unavailable` (HTTP 202)**; the recommendation was recomputed: **`standard_review`** | under 1 s |
| 10 | The same read back from the API and the screen | the claim has 4 documents (the new one `attached`, OCR `done`); stages: extraction `held`, coverage and fraud `stale` (the new document makes them out of date), damage `completed`; reasons `stage_not_checked` (coverage, extraction, fraud) and `coverage_unclear`; reserve ₹14,000.00 (OD-1, OD-3, DF-1, OD-4); audit rows `document.received`, `extraction.held`, `recommendation.completed`, `reserve.set` by `adjuster_a`. The *Assessment* tab shows 1/4 completed, extraction "On hold", coverage and fraud "Check again", `standard_review` | - |
| 11 | Stop the demo (the agent's stop signal in place of Ctrl-C) | both servers stopped and no process of the run was left, but the launcher printed a `KeyboardInterrupt` traceback and `make` exit 130 instead of "stopped": a second signal arrived while it was stopping. In the 782feb6 run one signal gave a clean "stopped". See below | - |
| 12 | LeakScanner over the demo output, the demo-check output and its app log, the `make check` output and the upload's reply page | 0 canary hits | - |

Not run this time: the screen walk of the other scenes (`make demo-check` covered them over HTTP),
`make gate-ai`, `make security-core`, PostgreSQL, Compose and Windows.

**Found.** The launcher's stop is not protected against a second signal that arrives during the
stop (`scripts/demo/launch.py`: the `finally` block ignores further signals only after the
message is printed, so a second Ctrl-C or SIGTERM at that moment raises inside the handler and
skips `stop(children)`). Here the children had received the signal too and exited, so nothing
was left running. Not fixed in this docs-only change; reported to the PM.

## 2026-12-19, main at 782feb6 (after #139)

**What changed since the last run (78c288a, 2026-12-16):** the HTMX web UI is the only UI
(ADR-169), the one-command demo launcher (`make demo`, `make demo-check`), the business-flow
claims CL-60101 to CL-60104 with recorded model replies (ADR-172), the document upload with
live reassessment (ADR-175), CL-60103 completed with its evidence (ADR-176) and the fraud
warning on the claim (ADR-177).

**How clean it was.** macOS (Apple silicon). `HOME` and `TMPDIR` pointed at new empty folders,
so uv downloaded Python and every package into an empty cache; no `OPENAI_API_KEY` in the
environment and no `.env`. Not a new machine: uv, Tesseract and Docker were already installed.
Other sessions were running jobs on the same laptop, so the times are one run's wall clock on
a shared machine. The run used the unzipped folder's own `data/`; the main checkout's
`data/demo` was not touched.

### The zip

```bash
git archive --format=zip --prefix=FinalCapstone/ -o FinalCapstone.zip origin/main
```

- Commit 782feb6. 1,070 files, the same number as `git ls-tree -r origin/main`: tracked files
  only. **23.3 MB zipped** (23,290,921 bytes), 35 MB unpacked; at 78c288a it was 3.6 MB.
  Most of the growth is the three ONNX detectors in `app/imaging/models/` (7.8, 4.1 and 2.4 MB,
  each with its licence file), then the screenshots in `evidence/` and the load-test CSVs.
- Not in it: `.env`, `data/`, `research/`, `.venv`, `.claude/`, the assignment PDF, a database,
  a key or token file. `.env.example` is in it with empty values. The only `sk-` string is the
  fake value in `tests/unit/test_demo_launch.py`. No home-folder path and no chat or
  document-sharing link in any tracked file (lock file left out).
- **Canary values outside `tests/` and `eval/`.** The harness scanner (`harness.leak_scan.LeakScanner`
  over every text file, 665 scanned, 61 binary files skipped) finds canary values in 10 files.
  All of them are there by design: the committed samples that use the repository's canary identity
  so that nothing realistic is published (`evidence/datagen-v2/sample/` 4 files,
  `evidence/near-real-data/sample/` 3 e-mails, [near-real-data.md](near-real-data.md), W148),
  ADR-020 (it names the synthetic PAN and the UIDAI test Aadhaar), `docs/weaknesses.md` (one
  IFSC and one plate, both canaries) and the scanner's own docstring example. Compared with the
  same scan of 78c288a, the only new files are the three near-real sample e-mails. No file
  outside these holds a canary. The values are synthetic; none is a real person's.
- **Images added since 78c288a: 35, each looked at.** 15 Streamlit screenshots kept as the record
  of the removed workbench (`evidence/streamlit-ui/`), 2 Copilot-panel screenshots
  (`evidence/ui/`), 13 web-UI screenshots (`evidence/web-ui/`), the 4 business-flow photos
  (`scripts/demo/flow/`) and the favicon (an SVG car outline). The only readable plates are the
  painted canary plate (3 flow photos) and the synthetic "DEMO 0000" (`rear_impact.jpg`); one
  flow photo has a lot-number sticker on the windscreen, which is not a plate. Car photos inside
  the screenshots are blurred; identifiers on screen are tokens. No face in any of them. The 8 PDFs
  added under `evidence/near-real-data/sample/` hold the canary identity; the licence card has no
  photo.

### Steps and results

| # | Step (README) | Result | Time |
|---|---|---|---|
| 1 | Build the zip, unzip into a new empty folder | pass | about 1 s |
| 2 | `uv sync --frozen`, empty cache (Python 3.13 and every package downloaded) | pass | 71 s |
| 3 | `make check` | pass: lint, types, harness self-test 226 passed, ADR check, then **2,915 passed**, 1 warning (Pillow's decompression-bomb warning on the large-image test, as before) | 6 min 51 s |
| 4 | `make demo OPEN=0` (re-seed, start API and web UI) | pass: ports 8000 and 8700 were taken on this laptop, so the launcher took 8002 and 8702 and printed them; "Model key: not set" | seed 44 s, of which 31 s the first download of the embedding model (W202; Hugging Face prints an "unauthenticated requests" warning) |
| 5 | Web UI, `adjuster_a`, Q1 on CL-30418 | pass: *Compute recommendation and reserve* → `standard_review`, reserve ₹1,79,000.00 from OD-1, ZD-1, DF-1, OD-4; *Run coverage check* → held `llm_unavailable` | - |
| 6 | Web UI, CL-60103: *Investigation* → *Check this claim* → *Recalculate and view assessment* | pass: 4/4 checks, `refer_to_investigation`, reserve ₹71,000.00; the fraud warning shows "Possible inflated repair estimate", ₹1,44,000 against ₹72,000 (+100 %), payout on hold until reviewed | - |
| 7 | Web UI, CL-60104: the same, then *Upload and reassess* with `data/demo/CL-60104-licence.pdf` | recalculation pass: `standard_review`; the seed wrote the PDF where the guide says. **Upload not walked:** the agent's browser needs the owner's approval to set a file, and no one was there to give it. The upload through the web UI and the API is tested in `make check` (`tests/integration/test_web_supplement.py`, `tests/integration/test_demo_licence.py`), not in `make demo-check` | - |
| 8 | Stop the demo (the agent stopped the launcher with a signal in place of Ctrl-C) | pass: it printed "stopping the API and the web UI", then "stopped"; neither port answered afterwards | - |
| 9 | `make demo-check` | pass: **97/97 steps as expected**, exit 0 ([demo-check.md](demo-check.md)) | 33 s (with `make check` running at the same time) |
| 10 | LeakScanner over the demo output, the demo-check output, its app log and the `make check` output | 0 canary hits | - |

Not run this time: `make gate-ai`, `make security-core`, PostgreSQL, the Docker Compose path and
Windows. CI run [50287670569](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50287670569)
on the same commit ran the gates (evidence/README.md E1).

### What failed and what was done

- Nothing in the README path failed.
- Stale: the README's test paragraph still quoted the 2026-12-16 run (1,703 tests at 78c288a)
  and said the dry run had not been repeated. Updated in the same change as this record.
- Left as is: the canary-identity samples (by design, see above); the zip's size (23 MB, still
  small for a submission); W202 (the first `make demo` downloads the embedding model unless
  `make demo-warm` ran); W203 (no `.git` in the zip, so `make setup` and `make gate-security`
  need a clone).
- Open for the owner: walk step 7's upload once by hand in the morning repeat.

### Morning repeat on the final commit (about 10 minutes)

Run from any folder outside the repository; `REPO` is the clone, `C` the commit to submit.

```bash
REPO=~/path/to/FinalCapstone; C=origin/main; D=$(mktemp -d); git -C "$REPO" fetch origin
git -C "$REPO" archive --format=zip --prefix=FinalCapstone/ -o "$D/FinalCapstone.zip" "$C"
git -C "$REPO" rev-parse "$C"; ls -l "$D/FinalCapstone.zip"; cd "$D" && unzip -q FinalCapstone.zip && cd FinalCapstone
unzip -l ../FinalCapstone.zip | awk '{print $4}' | grep -E '(^|/)\.env$|/data/|/research/|\.venv/|\.claude/' ; echo "exclusions checked"
env -u OPENAI_API_KEY uv sync --frozen && env -u OPENAI_API_KEY make check
env -u OPENAI_API_KEY make demo-check
env -u OPENAI_API_KEY make demo   # walk Q1, CL-60103 and the CL-60104 upload, then Ctrl-C
```

The CL-60104 upload without a browser, while `make demo` runs (web UI port as printed; run the
*Investigation* → *Check this claim* → *Recalculate* steps first, in the browser or by hand):

```bash
B=http://127.0.0.1:8700; J=$(mktemp); csrf() { grep -o 'X-CSRF-Token": "[^"]*' | head -1 | sed 's/.*"//'; }
T=$(curl -s -c $J -b $J $B/ | csrf); curl -s -o /dev/null -c $J -b $J -H "Origin: $B" --data-urlencode csrf_token=$T -d username=adjuster_a -d next=/ $B/identity
P=$(curl -s -c $J -b $J "$B/claims/CL-60104?tab=coverage"); T=$(echo "$P" | csrf)
K=$(echo "$P" | grep -A2 'data-testid="supplement"' | grep -o 'name="idempotency_key" value="[^"]*' | sed 's/.*"//')
curl -s -c $J -b $J -H "Origin: $B" -H 'HX-Request: true' -H "X-CSRF-Token: $T" -F idempotency_key=$K \
  -F 'file=@data/demo/CL-60104-licence.pdf;type=application/pdf' $B/claims/CL-60104/supplement | grep -o 'Document received\|llm_unavailable\|standard_review\|fast_track' | sort -u; rm -f $J
```

For the canary scan, run the harness scanner over the unzipped folder (`tests/` and `eval/`
left out) and compare the list of files with the one above. For images, list those added since
782feb6 with `git -C "$REPO" diff --name-only --diff-filter=A 782feb6 "$C"` and look at each one.

# Earlier runs

## 2026-12-16, main at f19cd20, repeated at 78c288a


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

### The zip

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

### Steps and results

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

### Repeated on the newer main (78c288a)

Main moved during the run, so the zip was built again and unzipped into another new folder.

- 651 files, the same number as tracked; 3.6 MB zipped, 8.6 MB unpacked. The same exclusion
  and link searches gave the same result.
- `uv sync --frozen` (warm cache): pass, 1 s. `make check`: pass, 1,703 tests, 7 min 23 s
  (the PostgreSQL gate was running at the same time). Seed: pass.
- Not repeated: the screen walk, the gates and PostgreSQL. The README, Makefile, lock file,
  demo script and `scripts/demo` did not change; the workbench gained the *AI monitoring*
  screen, which the demo script does not cover and this run did not open.

### Docker Compose path for graders (ADR-153), 2026-12-16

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

#### The stack on linux/amd64 under emulation (after review)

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

### Demo path without a model key

| Demo step ([demo-script](../docs/demo-script.md)) | Result |
|---|---|
| Q1 recommendation and reserve on CL-30418 | pass: `standard_review`, reserve ₹1,79,000 |
| Q1 coverage check | as documented: held `llm_unavailable` |
| Q2 fraud checks on the batch | pass (reduced scale): 10 checked, 4 signals |
| Q3 payee change request on CL-30877 | pass: version 2 pending, 1 approval voided (verification and approval steps not walked) |
| Q5 ₹4.2 lakh payout | pass: refused `excess_reason_required`, then routed to `senior_adjuster`; the later refusals were not read back |
| Document search (not in the script) | README said "held"; in fact it downloads the embedding model and shows "None." |
| Q4, Q6, role difference, trace log | not walked in this run |

### Fixed in this change

README setup (requirements and versions table, the zip path first, PostgreSQL notes), the demo
commands (headless, two terminals, port in use, where the demo script is), what works without
a key, the model download; the key commands in `.env.example`; one line in the demo script.

### Not fixed by documentation

W202 (network and downloads on first run), W203 (no `.git` in the zip), W204 (two terminals,
fixed ports, no check that the workbench reaches the right API).
