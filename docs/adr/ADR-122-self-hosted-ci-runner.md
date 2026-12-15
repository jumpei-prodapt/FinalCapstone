---
id: ADR-122
title: CI runs on a self-hosted runner in an isolated Lima VM on the owner's Mac, a push to main runs only protected-paths, and GitHub-hosted runners stay as a fallback
importance: high
criteria: [spec_change]
decided_by: human
status: superseded
date: 2026-12-15
sources:
  - "command: gh run list -R jumpei-prodapt/FinalCapstone -L 15 (every job since 07:30 UTC on 2026-12-15 fails within 2 seconds: the account's Actions minutes are spent and the spending limit blocks the jobs)"
  - "command: gh api repos/jumpei-prodapt/FinalCapstone/actions/runs/49485557102/jobs (a passing PR run: check 7 min, functional 9 min, security 2 min, ai-quality 1 min, protected-paths 15 s on ubuntu-latest)"
  - "command: gh api repos/jumpei-prodapt/FinalCapstone/actions/secrets (no repository secret, so secrets.OPENAI_API_KEY was empty in CI)"
  - "command: python3 over uv.lock: every locked package with compiled wheels has a manylinux aarch64 wheel except pywin32 (Windows only)"
  - https://docs.github.com/en/actions/use-cases-and-examples/using-containerized-services/about-service-containers (service containers need a Linux runner with Docker; checked 2026-12-15)
  - https://docs.github.com/en/actions/hosting-your-own-runners/managing-self-hosted-runners/about-self-hosted-runners (self-hosted runners "are free to use with GitHub Actions" and do not need a clean instance for every job; checked 2026-12-15)
  - https://docs.github.com/en/actions/reference/security/secure-use (hardening for self-hosted runners, almost never for public repositories; no guarantee of a clean VM per job, so untrusted workflow code can compromise one persistently; checked 2026-12-15)
  - https://blog.github.com/changelog/2025-12-16-coming-soon-simpler-pricing-and-a-better-experience-for-github-actions/ (the announced per-minute charge for self-hosted runners is postponed with no new date; checked 2026-12-15)
  - https://docs.github.com/billing/reference/actions-runner-pricing (Linux 2-core x64 hosted runner 0.006 USD a minute, each job rounded up to a whole minute; checked 2026-12-15)
  - https://lima-vm.io/docs/reference/limactl_create/ (--plain disables mounts, port forwarding and containerd; --mount-none removes all mounts; checked 2026-12-15)
  - https://github.com/actions/runner/releases/tag/v2.339.0 (actions-runner-linux-arm64-2.339.0.tar.gz SHA-256 e129f0ff…0e21429; checked 2026-12-15)
  - "command: gh api 'repos/gitleaks/gitleaks-action/contents/src/gitleaks.js?ref=v2' (downloads gitleaks for process.platform and process.arch, so linux arm64 is supported)"
revisit_when: The billing issue is fixed or the monthly minutes reset and hosted runs are affordable again; GitHub starts charging for self-hosted minutes; anyone but the owner can open pull requests, or the repository becomes public; after the evaluation
approved_in: "Owner in chat in the self-hosted-ci session on 2026-12-15, answering 「承認、VM構築も任せる」 to the question 「ADR-122（Lima VM 上のセルフホストランナー）を承認しますか？」"
superseded_by: ADR-125
---

## Context

GitHub Actions stopped on 2026-12-15: this month's jobs used about 2,045 minutes (98 pull
request runs 1,307, 51 runs on push to main 639, 8 manual 99) against 2,000 free minutes, and
the spending limit now blocks every job. Pull requests #50, #52, #53 and #54 have no CI, and
the submission is on 2026-12-17/18. The owner chose to move CI to their Mac and to cut
wasted runs. The workflow is a protected path, and the runner would execute code on the
machine that holds `.env` with a shared OpenAI key.

## Options

1. **Self-hosted runner in a dedicated Lima VM, no host mounts (recommended).** An Ubuntu
   24.04 arm64 VM made with `limactl create --plain --mount-none` (no Mac folder, no port
   forwarding), Docker inside it for the pgvector service container, GitHub's runner as a
   user without sudo, a firewall rule rejecting new connections to the Mac. Costs: Lima to
   install, about 6 GiB of RAM while it runs, CI only while the Mac is awake, an arm64
   environment that differs from `ubuntu-latest`. Buys: free minutes, every job and gate
   unchanged, `.env`, SSH keys and browser data out of reach of job code.
2. **The official runner image in Docker Desktop (already installed).** Service containers
   need the Docker socket mounted into the runner container; anything holding that socket
   can start a container that mounts `/Users` (Docker Desktop shares it by default) and read
   `.env`. Taking `/Users` out of file sharing breaks the owner's other Docker use, and the
   runner container also needs host networking so the job reaches the service on
   127.0.0.1. Rejected: the isolation depends on a setting that is easy to undo.
3. **Runner directly on macOS.** Jobs run as the owner's user with the whole home folder,
   `.env`, SSH keys and the keychain in reach, and service containers do not work on a
   macOS runner, so the `functional` job cannot run as it is. Rejected.
4. **Pay for hosted minutes (spending limit above zero).** Linux 2-core minutes cost
   0.006 USD; the measured 1,307 minutes for 98 pull request runs is about 13 job-minutes,
   about 0.08 USD, a run. Costs: a working payment method (GitHub reports failed account
   payments) and a recurring cost (external_commitment). Buys: the environment the gates
   were measured on, no dependence on the Mac. Kept as the fallback, not the main path.
5. **Make the repository public** (standard hosted runners are free there). Publishes the
   code, decisions, evaluation material and synthetic data before the evaluation, and
   cannot be taken back once cloned. Rejected.

Cutting wasted runs, in every option: a push to main runs only `protected-paths` (the
heavy gates already passed on the pull request; the check stays as the backstop for a
commit that reaches main another way, W16). This removes about 30% of the month's minutes.
A newer push cancels the older pull request run (cancel-in-progress, never on main).
Docs-only pull requests are not skipped: `make check` validates `docs/adr` (adr-check), the
harness tests read documentation, and `protected-paths` must run on every pull request, so
no gate's own rules allow a skip.

## Decision

Option 1, with option 4 as the fallback (label `ci-github-hosted` or
`workflow_dispatch` with `runner: github-hosted`). It is the only option that keeps every
job and gate as it is, costs nothing, and keeps job code away from the owner's files.

Changes in `.github/workflows/ci.yml`: `runs-on` picks `[self-hosted, capstone-ci]` unless
the fallback is asked for; the heavy jobs skip on push; `cancel-in-progress` is off for
push; the PostgreSQL service maps to a free host port (two runners on one VM); Tesseract is
installed only when missing (preinstalled in the VM, same Ubuntu 24.04 package); a manual
run on a task branch checks protected paths from its merge base with main, not only the
last commit; `ai-quality` no longer passes `secrets.OPENAI_API_KEY` (empty today; the gate
replays recordings, ADR-090), so a key added later cannot reach the Mac. The jobs, their
`make` targets, timeouts and `harness/required.yaml` are unchanged.

## Consequences

- CI is free and back for the remaining pull requests, about two jobs at a time.
- CI depends on the owner's Mac being on, awake and running the VM (W157). The merge commit
  on main is not re-run through the heavy gates; if main moved after the pull request run,
  the combined code is untested until the next pull request (W157).
- The gates now run on arm64 Ubuntu in a VM that is not reset between jobs, not on GitHub's
  x86_64 image; results that depend on architecture or preinstalled tools may differ, and a
  job can leave state for the next (W158). Job code can still reach the internet, the local
  network and the runners' own credentials inside the VM (docs/ci-self-hosted-runner.md).
- Whether GitHub starts jobs on a self-hosted runner while the account has a billing
  block is checked by this pull request's own run, not assumed.
- Re-running an old pull request run keeps its old workflow; open pull requests need a new
  event (close and reopen) after this is merged.
