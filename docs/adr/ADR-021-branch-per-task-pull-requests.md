---
id: ADR-021
title: One task, one branch, one pull request; only the owner merges, with a merge commit
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: Owner in chat on 2026-12-12 ("PR運用で進める"), choosing it over local branches only
sources:
  - "command: gh api repos/jumpei-prodapt/FinalCapstone/branches/main/protection (HTTP 403: upgrade to GitHub Pro or make the repository public)"
  - "command: gh repo view jumpei-prodapt/FinalCapstone --json visibility (PRIVATE)"
  - "command: make check (tests/harness/test_review_summary.py, tests/harness/test_git_hooks.py)"
revisit_when: The repository moves to a plan with branch protection, or a second person reviews or merges
---

## Context

Fifteen commits went straight to main, so the owner saw each change only through the
agent's report. The owner asked for diffs that are easy to review per task.

## Options

- Pull requests on GitHub: one branch and one pull request per task, CI on every pull
  request, the owner reviews "Files changed" and merges.
- Local branches only: review with `git diff main...task/<slug>` and merge locally. No push,
  but CI never runs, so there is no CI evidence for the panel.
- Keep committing to main and write better reports: no change in what the owner can see.

## Decision

Pull requests on GitHub.

- `make task-start NAME=<slug>` branches from `origin/main`; `.githooks` (enabled by
  `make setup`) refuse commits on main and pushes to main.
- `make review-summary` writes the pull request body: changed files grouped in review order
  (red-line code, spec and harness, ADRs, implementation, tests, other), every group printed
  even when empty, and the commits with their `Spec-Change:` and `Decision-Approved:` lines.
  Test results are written by hand, only for runs that happened.
- CI gets a `check` job (`make check`). `check` and `protected-paths` decide a pull request;
  the gates stay red by design until every required test exists.
- Only the owner merges, with "Create a merge commit", because the harness checks trailers
  commit by commit and squashing would fold them.

## Consequences

Each task is one readable diff, and CI runs on every pull request. GitHub cannot enforce
any of this on a private repository without GitHub Pro (branch protection returns 403), so
the guard is local hooks plus the owner's merge (W16). The repository settings can still
allow merge commits only and delete merged branches; that is the owner's setting.

- Updated (ADR-125, owner, 2026-12-15): the repository is public, so branch protection no
  longer needs GitHub Pro; it is not switched on (no protection and no ruleset on main:
  `gh api repos/jumpei-prodapt/FinalCapstone/branches/main --jq .protected` gives false and
  `.../rulesets` an empty list, visibility public, checked 2026-12-16), so the guard is still the hooks and the owner's merge (W16).
