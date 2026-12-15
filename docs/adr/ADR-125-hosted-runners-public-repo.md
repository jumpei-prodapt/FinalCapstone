---
id: ADR-125
title: CI goes back to GitHub-hosted ubuntu-latest with the full gates on push to main, and the self-hosted runner is removed before the repository is made public
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
date: 2026-12-15
sources:
  - https://docs.github.com/en/billing/concepts/product-billing/github-actions ("The use of standard GitHub-hosted runners is free" in public repositories, and it does not reduce the included usage; larger runners are billed; checked 2026-12-15)
  - https://docs.github.com/en/actions/reference/security/secure-use (self-hosted runners "should almost never be used for public repositories", because any user can open a pull request and compromise the environment; checked 2026-12-15)
  - https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository (Settings, Actions, General, "Approval for running fork pull request workflows from contributors", with "Require approval for all external contributors"; by default only first-time contributors need approval; checked 2026-12-15)
  - "command: gh api repos/jumpei-prodapt/FinalCapstone/actions/runs/<id>/jobs over the runs of 2026-12-15 on capstone-ci-1/-2 (mean job minutes on the VM: check 9.4, functional 7.0, security 2.2, ai-quality 1.1, protected-paths 0.8; two runners clear about one pull request run every 10 minutes)"
  - "command: gitleaks 8.24.3 git --log-opts=--all --redact over a mirror clone of every ref on GitHub, refs/pull/* included (1 finding, the allow-listed fixture in .gitleaksignore)"
revisit_when: The repository goes private again (hosted minutes are billed again); GitHub starts billing standard hosted runners for public repositories; the evaluation is over
approved_in: "Owner in chat in the self-hosted-ci session on 2026-12-15, answering 「承認する」 to the question 「ADR-125（ホスト型に戻し、セルフホスト経路は削除）を承認しますか？」"
---

## Context

The owner will make the repository public for the submission. Standard GitHub-hosted
runners are free in public repositories, and the hosted runs were stable. The self-hosted
runner of ADR-122 is a liability on a public repository: anyone can open a pull request, and
a pull request from a fork brings its own workflow file, which can ask for any label a
registered runner has. Running on the Mac also meant two runners, an hour-long queue when
several pull requests moved at once (W157), and an environment that kept state between jobs
and differed from the one the gates were measured on (W158).

## Options

1. **Hosted only; remove the self-hosted path and the runner (recommended).** Every job
   runs on `ubuntu-latest`; a push to main runs the full gates again (free once public); the
   runner is unregistered and the VM deleted before the repository is made public; the fork
   approval setting asks for approval for all external contributors. Costs: while the
   repository is still private, no CI at all (billing block), including for this change.
   Buys: the environment the gates were measured on, no exposure of the owner's Mac, no
   dead code.
2. **Hosted by default, self-hosted as an opt-in for manual runs.** `workflow_dispatch`
   needs write access, so only the owner could pick it. But the option works only while a
   runner stays registered, and a registered runner on a public repository can be targeted
   by a fork's own workflow file, whatever this workflow says. Rejected: the only safe state
   for the runner on a public repository is unregistered, and then the option is dead code.
3. **Stay on the self-hosted runner after going public.** Rejected: against GitHub's own
   guidance for public repositories, and the reasons for it (billing) disappear.

## Decision

Option 1. ADR-122 is superseded. Kept from ADR-122: the concurrency setting (a
newer push cancels an older pull request run; runs on main are never cancelled), the
merge-base range for a manual run on a task branch, and no `OPENAI_API_KEY` passed to the
jobs. Back as before ADR-122: `runs-on: ubuntu-latest`, the full gates on push to main,
Tesseract installed per job, PostgreSQL on port 5432. `scripts/ci-runner/` is deleted. The
jobs, their `make` targets, timeouts and `harness/required.yaml` are unchanged.

## Consequences

- Until the repository is public, no CI run starts (hosted minutes are spent). This pull
  request is checked by `make check` locally and gets its CI run once the repository is
  public.
- Open pull requests whose branch carries the self-hosted workflow keep asking for the
  removed runner until main is merged into them (docs/ci-self-hosted-runner.md).
- A pull request from a fork needs the owner's approval before its workflows run.
- The order matters: unregister the runners and delete the VM before the visibility change
  (docs/ci-self-hosted-runner.md).
- The OpenMP thread limit found on the VM points at a real issue in the app's OCR under
  concurrency; it is not handled here.
