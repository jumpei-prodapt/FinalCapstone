# One entry point for every check. Agents and CI call these targets, never raw tool flags.
# Fail-closed: a target that is not built yet exits 1; zero tests, skipped tests and
# missing required tests fail (see harness/pytest_plugin.py).
# Protected file: changing it needs a Spec-Change line.

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

UV ?= uv
RUN := $(UV) run --frozen
RANGE ?= HEAD~1..HEAD
BASE ?= origin/main

.PHONY: help setup task-start review-summary lint typecheck test check check-pg harness-selftest \
        adr-check adr-index adr-review \
        gate-functional security-core secrets-scan gate-security gate-ai \
        check-protected db-up db-down sim load

help:
	@echo "Dev loop:  make check        lint, types, harness self-test, tests on SQLite (task done = green)"
	@echo "           make check-pg     the same tests on PostgreSQL, plus postgres-marked ones (none yet)"
	@echo "CI gates:  make gate-functional | gate-security | gate-ai"
	@echo "Branches:  make task-start NAME=<slug>   new branch task/<slug> from origin/main"
	@echo "           make review-summary          pull request body: what to review, in order"
	@echo "Decisions: make adr-review   agent decisions waiting for a human skim"
	@echo "           make adr-index    regenerate the index in docs/adr/README.md"
	@echo "Other:     make check-protected RANGE=a..b | db-up | db-down | sim | load"

setup:
	$(UV) sync --frozen
	git config core.hooksPath .githooks

# --- Branches and pull requests (AGENTS.md): one task, one branch, one pull request ---

task-start:
	@test -n "$(NAME)" || { echo "usage: make task-start NAME=<slug>" >&2; exit 2; }
	git fetch origin main
	git switch --no-track -c "task/$(NAME)" origin/main

review-summary:
	$(RUN) python -m harness.review_summary --base "$(BASE)"

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .

typecheck:
	$(RUN) mypy

harness-selftest:
	$(RUN) pytest tests/harness

# Decision records: header rules and who may decide (harness/adr.py, AGENTS.md "Decisions").
adr-check:
	$(RUN) python -m harness.adr --check

adr-index:
	$(RUN) python -m harness.adr --write-index

adr-review:
	$(RUN) python -m harness.adr --review

test:
	$(RUN) pytest -m "not postgres"

check: lint typecheck harness-selftest adr-check test

check-pg:
	@test -n "$${TEST_DATABASE_URL:-}" || { echo "check-pg: TEST_DATABASE_URL is not set (start Postgres with make db-up)"; exit 1; }
	$(RUN) pytest

# --- CI gates (each also runs in CI as its own job; promotion needs all of them) ---

gate-functional: lint typecheck harness-selftest adr-check
	@test -n "$${TEST_DATABASE_URL:-}" || { echo "gate-functional: TEST_DATABASE_URL is not set"; exit 1; }
	$(RUN) pytest --require-gate=functional

security-core:
	$(RUN) bandit -q -r app harness -c pyproject.toml
	$(RUN) pip-audit --progress-spinner off
	$(RUN) pytest --require-gate=security tests/leakage tests/access_negative

secrets-scan:
	@command -v gitleaks >/dev/null || { echo "secrets-scan: gitleaks is not installed (brew install gitleaks)"; exit 1; }
	gitleaks detect --no-banner --redact

gate-security: secrets-scan security-core

gate-ai:
	$(RUN) pytest --require-gate=ai tests/architecture/test_no_reject.py \
		tests/acceptance/test_no_reject_generated_text.py \
		tests/architecture/test_recommendation_deterministic.py \
		"tests/acceptance/test_recommendation.py::test_the_same_inputs_give_the_same_answer_with_no_model_call"
	$(RUN) python -m harness.eval_gate

check-protected:
	$(RUN) python -m harness.protected --range "$(RANGE)"
	$(RUN) python -m harness.adr --range "$(RANGE)"

# --- Local services ---

db-up:
	docker compose up -d --wait postgres

db-down:
	docker compose down

# --- Evidence (not built yet: fail until they exist) ---

# Failure simulations (M3, evidence/failure-sims.md): LLM outage, OCR outage, intake burst.
# About 8 minutes; binds 127.0.0.1 only and never calls OpenAI. SIM_ARGS=--skip-hang skips
# the hangs (about 7 of the 8 minutes).
SIM_ARGS ?=
sim:
	$(RUN) python -m scripts.sim all --out evidence/failure-sims $(SIM_ARGS)

load:
	@echo "load: not implemented yet (surge: 1,000 claims in 10 min + 50 concurrent adjusters)"; exit 1
