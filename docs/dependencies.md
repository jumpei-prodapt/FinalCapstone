# Dependencies: libraries, vulnerabilities, versions and support periods

**As of 2026-12-19, main at `cd73983`.** Versions are the ones `uv.lock` pins; licences are
read from each installed package's metadata (`importlib.metadata`, `License-Expression`, else
`License`, else the licence classifier) in an environment made by `uv sync --frozen` on
2026-12-19. Support dates come from each project's own page, with the date it was checked.

Related: [architecture.md](architecture.md) §5 (the prototype as built),
[threat-model.md](threat-model.md) §3.13 (CI and the supply chain),
[ADR-018](adr/ADR-018-python-version.md) (Python 3.13), [web/static/VENDORED.md](../web/static/VENDORED.md),
[app/imaging/models/README.md](../app/imaging/models/README.md).

## 1. Python packages

`pyproject.toml` names 14 runtime dependencies, 11 in the `dev` group and 1 in the `browser`
group. `uv.lock` locks **118 packages** in all: the project itself, these 26 direct ones and
their transitive dependencies. Only the direct ones are listed here; `uv tree --frozen` prints
the rest.

### 1.1 Runtime (`[project] dependencies`)

| Package | Locked | Licence | Used for |
|---|---|---|---|
| fastapi | 0.168.0 | MIT | The API and the web UI (`app/main.py`, `web/`) |
| pydantic | 2.14.4 | MIT | Request, response and domain schemas |
| sqlalchemy | 2.1.10 | MIT | ORM and schema; SQLite in the dev loop, PostgreSQL in CI and Compose |
| psycopg[binary] | 3.3.10 | LGPL-3.0-only | PostgreSQL driver (psycopg-binary 3.3.10, same licence) |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | Fernet vault for clear values and originals; HMAC tokens |
| uvicorn | 0.56.0 | BSD-3-Clause | ASGI server for the API and the web UI |
| python-multipart | 0.0.34 | Apache-2.0 | Multipart parsing of uploads (kept in memory, ADR-037) |
| pillow | 13.0.0 | MIT-CMU | Image decoding, Exif removal, synthetic photos |
| pypdf | 7.3.1 | BSD-3-Clause | PDF text layer and page count |
| openai | 3.68.0 | Apache-2.0 | The model client behind `app/llm/gateway.py` only |
| fastembed | 0.9.1 | Apache-2.0 | Local embeddings (ONNX), no text leaves the machine for them |
| opencv-python-headless | 4.14.0.94 | Apache 2.0 | Face cascades, LPD-YuNet and PP-OCRv3 through `cv2.dnn`, blur (pinned below 5, ADR-055) |
| onnxruntime | 1.32.0 | MIT License | The YOLOv9-t plate detector (ADR-137) |
| jinja2 | 3.1.6 | BSD License (classifier) | Web UI templates with autoescape |

Starlette, which FastAPI is built on, is locked at 1.10.0 (BSD-3-Clause).

### 1.2 Development (`dev` group) and browser tests (`browser` group)

| Package | Locked | Licence | Used for |
|---|---|---|---|
| pytest | 9.2.0 | MIT | Test runner |
| httpx | 0.29.0 | BSD-3-Clause | Test client; the web UI's calls to the API |
| ruff | 0.17.7 | MIT | Lint and format |
| mypy | 2.4.1 | MIT | Type check |
| bandit | 1.9.4 | Apache-2.0 | Static security scan of `app/` and `harness/` |
| pip-audit | 2.10.1 | Apache Software License (classifier) | Known-vulnerability audit of the locked packages |
| pyyaml | 6.0.4 | MIT | `harness/required.yaml` and ADR headers |
| types-PyYAML | 6.0.12.20261206 | Apache-2.0 | Type stubs |
| reportlab | 5.1.3 | BSD license | Synthetic PDFs in the data generator (ADR-029) |
| pytest-timeout | 2.4.0 | MIT | A hung test fails instead of blocking CI |
| locust | 2.48.0 | MIT | Load test driver (`loadtest/`) |
| playwright (`browser`) | 1.66.0 | Apache-2.0 | Browser walks in `web/browser_tests/` |

**Licence note.** psycopg is LGPL-3.0: used unmodified as a library, which LGPL allows; a
production build that ships it should have the usual legal review. Every other direct
dependency is permissive.

## 2. Pieces outside Python

| Piece | Version | Licence | Where | Note |
|---|---|---|---|---|
| HTMX | 2.0.11, vendored | 0BSD ([web/static/htmx.LICENSE](../web/static/htmx.LICENSE)) | `web/static/htmx.min.js` | Served from our own origin only (CSP `script-src 'self'`); SHA-256 and source in [VENDORED.md](../web/static/VENDORED.md) |
| LPD-YuNet plate detector | `2023mar` | Apache-2.0 | `app/imaging/models/` | SHA-256 checked before loading; a missing or changed file holds every photo |
| YOLOv9-t plate detector | `640-license-plates-end2end` | MIT (weights; trained with GPL-3.0 code, legal review needed for production) | `app/imaging/models/` | [README](../app/imaging/models/README.md), W199, W200 |
| PP-OCRv3 text detector | `en_ppocrv3_2023may` | Apache-2.0 | `app/imaging/models/` | Small-plate pass (ADR-157) |
| Embedding model | `BAAI/bge-small-en-v1.5` through fastembed | Not recorded in this repository: read the model card before production use | Downloaded on first use (`make demo-warm`, about 64 MB, W202) | `app/llm/embeddings.py` |
| Tesseract OCR | 5.5.5 tried (README) | Apache-2.0 (Homebrew formula metadata) | Installed by the user (`brew` or `apt-get`) | Not pinned: whatever the machine has |
| PostgreSQL with pgvector | image `pgvector/pgvector:pg16` | PostgreSQL Licence for PostgreSQL; the image's other licences not checked here | `docker-compose.yml` | Major version pinned (16), minor not |
| uv | CI: 0.14.0 (installed by `astral-sh/setup-uv@v5` on 2026-12-18, not pinned); locally 0.11.6 | — | `.github/workflows/` | An unpinned uv picks up the newest release at each run |
| Python | 3.13 (`.python-version`; 3.13.13 locally) | PSF | `pyproject.toml` `requires-python = ">=3.13,<3.14"` | ADR-018 |
| Model ids | `gpt-6-luna` for every stage (`app/llm/gateway.py`, `MODEL`, ADR-010); `gpt-6.1-terra` as the offline judge (`scripts/llm_judge`, ADR-133) | Provider terms | Reached only through the gateway | Needs `OPENAI_API_KEY`; without it model stages are held `llm_unavailable` |

## 3. Vulnerabilities

| Check | Where | Date and commit | Result |
|---|---|---|---|
| pip-audit, CI | security job of run [50389795625](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50389795625), the latest green run on main when this was written | 2026-12-18 21:15 UTC, main `3c748d9` (after #140; no dependency changed after it up to `cd73983`) | "No known vulnerabilities found" |
| bandit, CI | same job (`bandit -q -r app harness -c pyproject.toml`) | same | No finding (quiet mode prints findings only; the step passed) |
| Leakage and access-negative tests, CI | same job | same | 154 passed |
| pip-audit, local | `uv run --frozen pip-audit` on the owner's machine (macOS, Apple silicon) | 2026-12-18 21:31 UTC (2026-12-19 03:01 IST), main `cd73983` | "No known vulnerabilities found" |

Earlier security-job results are in [evidence/README.md](../evidence/README.md) E1 (run
50287670569, main 782feb6, the same result). gitleaks runs in CI on pull requests (W17).

Re-run:

```bash
uv run --frozen pip-audit
```

```bash
uv run --frozen bandit -q -r app harness -c pyproject.toml
```

```bash
make gate-security
```

`make gate-security` runs gitleaks (it must be installed), bandit, pip-audit and the leakage
and access-negative tests. pip-audit needs network access to pypi.org and the advisory
service.

## 4. Main stack: versions and support periods

Checked on 2026-12-19 on each project's own page. Where a project publishes no end date, it
says so; no date here is estimated.

| Component | Version here | Support period as published | Source (checked 2026-12-19) |
|---|---|---|---|
| Python | 3.13 | Security fixes only; end of life **2029-10** (marked as scheduled and adjustable), as in ADR-018 | <https://devguide.python.org/versions/> |
| PostgreSQL | 16 | Final release **2028-11-09** (five years from 2023-09-14) | <https://www.postgresql.org/support/versioning/> |
| SQLAlchemy | 2.1.10 | 2.1 is the "Current Release"; 2.0 is in "Maintenance" (critical fixes as needed); no end date published for either | <https://www.sqlalchemy.org/download.html> |
| Pydantic | 2.14.4 | No end-of-life published for V2; deprecated features stay until V3; V1 gets critical and security fixes until V3 is released | <https://pydantic.dev/docs/validation/latest/get-started/version-policy/> |
| FastAPI | 0.168.0 | No published end-of-life; still 0.x, and the project advises pinning a minor range | <https://fastapi.tiangolo.com/deployment/versions/> |
| Starlette | 1.10.0 | No published end-of-life (the repository and its security policy state none) | <https://github.com/Kludex/starlette>, <https://github.com/Kludex/starlette/security/policy> |
| psycopg | 3.3.10 | No published end-of-life; the project lists Python 3.10–3.14 and PostgreSQL 10–18 as supported | <https://www.psycopg.org/> |
| uvicorn | 0.56.0 | No published end-of-life (the repository and its security policy state none) | <https://github.com/Kludex/uvicorn>, <https://github.com/Kludex/uvicorn/security/policy> |
| ONNX Runtime | 1.32.0 | No published end-of-life; releases "at least every 6 months", semantic versioning | <https://github.com/microsoft/onnxruntime/blob/main/docs/ReleaseManagement.md> |
| OpenCV | 4.14 | No published end-of-life; the repository says all work goes to 5.x and **4.x no longer accepts new patches** | <https://github.com/opencv/opencv> |
| Tesseract | 5.5.5 | No published end-of-life; 5 is the current stable major version (since 5.0.0, 2021-11-30) | <https://github.com/tesseract-ocr/tesseract> |
| HTMX | 2.0.11 | No published end-of-life for 2.x; htmx 4.0 is released but not yet marked `latest` on npm, so 2.x users are not moved ("at some point in 2027") | <https://htmx.org/> |

### What this means for a team taking it over

- **OpenCV 4.x** gets no new patches upstream, and this project is pinned below 5 because
  5.x dropped the bundled face cascades (ADR-055). Moving to 5.x means replacing the face
  detector; until then security fixes for 4.x are not expected.
- **PostgreSQL 16** has a dated end (2028-11-09) and **Python 3.13** one in 2029-10; both are
  inside a pilot's horizon.
- **FastAPI** is 0.x and its project asks users to pin a minor range; `pyproject.toml` sets
  only a lower bound, so `uv.lock` is what pins it. Upgrade with `uv lock --upgrade-package`
  and run `make check`.
- **SQLAlchemy:** `AGENTS.md` says "SQLAlchemy 2.0", but 2.1.10 is locked and installed (the
  lower bound in `pyproject.toml` is `>=2.0.36`). The code runs and is tested on 2.1.10.
  `AGENTS.md` is a protected file and is not changed here.
- **uv in CI is not pinned**: `astral-sh/setup-uv@v5` installs the newest uv at each run.
