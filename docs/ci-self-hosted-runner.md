# The self-hosted CI runner (retired) and the steps before going public

Status: retired by ADR-125, which supersedes ADR-122. CI runs on GitHub-hosted
`ubuntu-latest`, free once the repository is public. From 2026-12-15 (PR #55) until ADR-125,
CI ran on two runners (`capstone-ci-1`, `capstone-ci-2`) in a Lima VM on the owner's Mac
(W157, W158). This page keeps the steps that remove it and the checks before the visibility
change. Everything runs on the Mac or on github.com; no token is needed.

## 1. Before making the repository public, in this order

1. **Unregister the runners.** On GitHub, open the repository → **Settings → Actions →
   Runners**, open `capstone-ci-1` → **Remove** (choose the forced removal; no removal
   token is needed), and the same for `capstone-ci-2`. Check that no runner is listed:

   ```bash
   gh api repos/jumpei-prodapt/FinalCapstone/actions/runners --jq '.total_count'
   ```

   Expect `0`. A registered runner on a public repository can be targeted by the workflow
   file of any fork's pull request, whatever this repository's workflow says.

2. **Stop and delete the VM** (removes the runners' credentials, the checkouts and
   everything jobs left in it):

   ```bash
   limactl stop capstone-ci
   ```

   ```bash
   limactl delete capstone-ci
   ```

   `limactl list` must no longer show `capstone-ci`. If Lima is not used for anything else:
   `brew uninstall lima`.

3. **Cancel the runs still queued for the runner** (they would wait 24 hours and fail):

   ```bash
   gh run list -R jumpei-prodapt/FinalCapstone --status queued --json databaseId --jq '.[].databaseId' | xargs -n1 gh run cancel -R jumpei-prodapt/FinalCapstone
   ```

4. **Change the visibility:** **Settings → General → Danger Zone → Change repository
   visibility → Public.** After this, past pull requests (`refs/pull/*`), their comments and
   the Actions run history are visible to anyone, like the code.

5. **Require approval for fork pull requests:** **Settings → Actions → General →
   "Approval for running fork pull request workflows from contributors"** → choose
   **"Require approval for all external contributors"** and save. The setting applies to
   public repositories, which is why it comes after step 4. GitHub's default asks only
   first-time contributors, and the first two options stop asking anyone who has had a pull
   request merged.

## 2. After the visibility change

- Merge the pull request that brings ADR-125 (its CI runs on `ubuntu-latest` once the
  repository is public).
- Every open pull request whose branch still carries the self-hosted workflow asks for the
  removed runner until main is in its branch: press **Update branch**, or
  `git merge origin/main` on the branch and push. Re-running an old run or closing and
  reopening the pull request does not help: the run uses the workflow of the commit it was
  started for (on 2026-12-15, reopening #50 and #52 still ran the old workflow; a pull request
  with a merge conflict, such as #53 then, gets no run at all).

## 3. History check before going public (2026-12-15)

Over a mirror of every ref on GitHub (13 branches, 67 `refs/pull/*`, 431 commits):

- `gitleaks git --log-opts=--all --redact` (gitleaks 8.24.3): one finding, rule
  `generic-api-key` in `tests/unit/test_extraction_coverage_checks.py`, line 16, commit
  `f6d62ae`. It is the synthetic token-shaped literal listed in `.gitleaksignore` (W17); no
  other finding.
- `.env` and `data/` were never committed in any ref; only `.env.example` was, and every
  version of it has empty secret values and placeholder database passwords.
- The PDFs in history are synthetic fixtures (`tests/fixtures/synthetic/…`) and one
  generated sample (`evidence/datagen-v2/sample/documents/D00769_police_report.pdf`); the
  assignment PDF was never committed.

Re-run it the same way before the switch if commits landed after this check.

## 4. What the self-hosted period taught (kept for the record)

- A job in the VM could reach services on the Mac's `127.0.0.1` through Lima's host
  address until a firewall rule rejected it; Lima's DNS shares that address.
- Tesseract's OpenMP threads swamp a small VM when several OCR calls run at once
  (`OMP_THREAD_LIMIT=1` took a test from 103 s to 6 s); the app itself still runs Tesseract
  without the limit.
- Actions written for fresh VMs use fixed `/tmp` paths (gitleaks-action failed on a file an
  earlier job left), and `setup-uv` kept no cache between jobs, so every job downloaded all
  wheels again.
