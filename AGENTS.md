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
| `make setup` | install dependencies (uv, Python 3.13) and the git hooks that keep work off main |
| `make task-start NAME=<slug>` | start a task: branch `task/<slug>` from `origin/main` |
| `make review-summary` | the pull request body: changed files in review order |
| `make check` | the dev loop: lint, types, harness self-test, tests on SQLite. **A code task is done only when this is green.** |
| `make adr-review` | agent decisions a human has not skimmed yet |
| `make check-pg` | the same tests on PostgreSQL, plus tests marked `postgres` (none yet) (`make db-up`, `TEST_DATABASE_URL`) |
| `make gate-functional`, `make gate-security`, `make gate-ai` | the CI gates |

Never skip, xfail or delete a test to get green; a skipped test fails the run anyway.
Never use `--no-verify`, never edit thresholds to pass.

## Protected paths (spec and verification)

`AGENTS.md`, `Makefile`, `.github/workflows/`, `.githooks/`, `harness/`, `eval/`, `tests/acceptance/`,
`tests/architecture/`, `tests/leakage/`, `tests/access_negative/`, `tests/harness/`,
`tests/conftest.py`, `tests/support/`.

Implementation tasks do not edit these. If a test looks wrong, stop and report it with the
reason; the human decides. A commit that changes a protected path must include a line
`Spec-Change: <reason>`; CI fails otherwise. You may add tests under `tests/unit/` and
`tests/integration/`.

## Branches and pull requests

Main changes only through a pull request that the owner merges, so each task is one diff
the owner can read.

1. Start every task with `make task-start NAME=<slug>`. Never commit or push to main; the
   hooks from `make setup` refuse both.
2. Commit in reading order: spec and tests (with `Spec-Change:`), then implementation, then
   ADRs and docs. One commit, one purpose.
3. When `make check` is green, push the branch and open a pull request. Its body is the
   output of `make review-summary` with the hand-written parts filled in: the summary, the
   commands you ran and their results, and what you did not do or assumed.
4. In CI, `check` and `protected-paths` decide the pull request. The three gates stay red
   until every required test exists; report which required ids are still missing.
5. Only the owner merges, with "Create a merge commit". Squashing would fold the
   `Spec-Change:` and `Decision-Approved:` lines that the harness checks commit by commit.
   Agents never merge.
6. After a merge, `git switch main && git pull --ff-only` before the next task.

## Decisions (ADR)

One file per decision: `docs/adr/ADR-NNN-<slug>.md`, started from `docs/adr/TEMPLATE.md`.
`harness/adr.py` checks the header and who decided (`make check`); its criteria decide
importance and only a human changes them.

1. When a task needs a decision that is not recorded yet, write the ADR as `proposed`.
2. Apply the criteria. If any applies, or you are unsure, importance is `high`. You may
   raise importance; you never lower it.
3. Low: research it, decide it (`decided_by: ai`, `reviewed: false`) and carry on.
4. High: research it, write the options and your recommendation, then stop and ask the
   human. Record the answer (`decided_by: human`, `approved_in`). Write the commit line
   `Decision-Approved: ADR-NNN` only after the human approved that decision in chat; changing
   or removing an accepted high decision needs the same line.
5. Sources are links with the date checked, or commands anyone can re-run. A fact a machine
   can check (versions, wheels, package metadata) is checked by running it, not by reading.
6. The human skims agent decisions with `make adr-review`; set `reviewed: true` when told.
   After changing a header, run `make adr-index` (the index in `docs/adr/README.md` is generated).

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
3. New decisions recorded in `docs/adr/` as in Decisions above; weak spots in `docs/weaknesses.md`.
4. Your report says what changed, what was not done, and what you assumed.
   Do not report a number you did not measure.
5. The work is on its own branch with an open pull request; the owner merges it.
