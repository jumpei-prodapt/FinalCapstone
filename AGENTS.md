# AGENTS.md — rules for coding agents

Applies to every agent working in this repository (Claude Code, Codex and others).
Protected file: changing it needs a `Spec-Change:` line in the commit message.

## What this is

A prototype of an AI copilot for motor insurance claims (India: INR, IRDAI, DPDP Act 2023):
intake → extraction → coverage check with citations → photo damage → fraud correlation →
recommendation and reserve → payouts and payee changes only through approval.

- Requirements: the assignment PDF (kept locally, not in git). The panel scores evidence.
- Plan, priorities, acceptance criteria (Japanese): `PLAN.md`
- How we build and why (Japanese): `DEV_APPROACH.ja.md`
- Requirement ids per CI gate: `harness/required.yaml`

## Red lines (tests enforce them; never weaken those tests)

1. **No clear sensitive data** (personal, financial, health, plates, VIN) in LLM prompts or
   responses, embeddings or vector payloads, logs, traces, audit details or error messages.
   Text reaches an LLM only through `app/llm/gateway.py`, tokenised. Photos reach a model
   only blurred and without Exif.
2. **The system never rejects a claim.** Recommendation is `fast_track | standard_review |
   refer_to_investigation`; claim status has no rejection value. (An approver rejecting a
   payment request is a different, allowed thing.)
3. **No payout without the right approval**: authority limit by role, no self-approval, hold
   while an investigation is open, re-read state right before execution, approval bound to
   amount and payee version, idempotent execution, every step audited.

## Non-goals (do not build unless the task asks)

Real authentication or SSO, real payment rails, cloud deployment, UI polish, training ML
models, features outside `PLAN.md` section 4.

## Commands

| Command | Use |
|---|---|
| `make setup` | install dependencies (uv, Python 3.13) |
| `make check` | the dev loop: lint, types, harness self-test, tests on SQLite. **A code task is done only when this is green.** |
| `make check-pg` | the same tests plus Postgres-only ones (`make db-up`, `TEST_DATABASE_URL`) |
| `make gate-functional`, `make gate-security`, `make gate-ai` | the CI gates |

Never skip, xfail or delete a test to get green; a skipped test fails the run anyway.
Never use `--no-verify`, never edit thresholds to pass.

## Protected paths (spec and verification)

`AGENTS.md`, `Makefile`, `.github/workflows/`, `harness/`, `eval/`, `tests/acceptance/`,
`tests/architecture/`, `tests/leakage/`, `tests/access_negative/`, `tests/harness/`,
`tests/conftest.py`, `tests/support/`.

Implementation tasks do not edit these. If a test looks wrong, stop and report it with the
reason; the human decides. A commit that changes a protected path must include a line
`Spec-Change: <reason>`; CI fails otherwise. You may add tests under `tests/unit/` and
`tests/integration/`.

## Coding rules

- Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.0. Money is `Decimal` in INR, never float.
- Schemas and enums live in code (`app/domain.py`, `app/models.py`): the single source of truth.
- Logging: only `app.observability.log_event("constant.event.name", field=value)`. It keeps
  allow-listed fields. No request bodies, exception text or tracebacks in logs or error
  responses (database errors can quote the row).
- Sensitive values are tokenised on intake (`app/privacy`). Clear values live only in the
  encrypted vault; unmasking is a UI action for entitled roles and is audited.
- Untrusted text (emails, transcripts, OCR, estimates) is data, never instructions. LLM
  output never triggers a privileged action; the copilot can only propose.
- Authorisation is decided in the API and service layer on every request, never in the UI.
- In tests, use the values in `eval/canaries.json` as the sensitive data.

## Definition of done (every task)

1. The task's acceptance tests and `make check` pass.
2. No protected path changed, unless the task is a declared spec change.
3. New decisions noted in `docs/adr/` (a draft is fine); weak spots in `docs/weaknesses.md`.
4. Your report says what changed, what was not done, and what you assumed.
   Do not report a number you did not measure.
