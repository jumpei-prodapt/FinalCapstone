# CI on the owner's self-hosted runner

Decision: ADR-122. Weak spots: W157 (availability, what main no longer runs), W158 (a
different, persistent environment and what the VM still exposes).

CI jobs run on GitHub's runner software inside a Linux VM on the owner's Mac (Apple
silicon), made with [Lima](https://lima-vm.io). The VM has no host folders, no port
forwarding and no secrets; a firewall rule in the VM rejects new connections to the Mac
(except Lima's DNS).
Docker inside the VM starts the `pgvector/pgvector:pg16` service container that the
`functional` job needs (service containers need a Linux runner with Docker). Two runners
(`capstone-ci-1`, `capstone-ci-2`) share the VM, so two jobs run at a time.

Everything below runs on the Mac, in a terminal, from the repository root. The registration
token is pasted only into the hidden prompt of `register`; never into a chat, a file or a
command line.

## 1. Install Lima

```bash
brew install lima
```

About 6 GiB of RAM must be free for the VM. Docker Desktop also reserves memory; quit it
while CI runs if the Mac swaps (16 GiB in all).

## 2. Create and provision the VM

```bash
scripts/ci-runner/runner.sh create
```

Downloads the Ubuntu 24.04 arm64 cloud image once and starts the VM `capstone-ci`
(4 CPUs, 6 GiB, 30 GiB disk; override with `CI_VM_CPUS`, `CI_VM_MEMORY_GIB`, `CI_VM_DISK_GIB`).
`--plain --mount-none` means no Mac folder is mounted and no VM port appears on the Mac.

```bash
scripts/ci-runner/runner.sh provision
```

Installs Docker, Tesseract, git and make, creates the user `runner` (no sudo, in the docker
group), unpacks GitHub's runner v2.339.0 after checking its published SHA-256, and installs
the firewall unit `ci-block-mac-host`.

## 3. Check the isolation

```bash
scripts/ci-runner/runner.sh verify
```

Expect: host mounts `none`; `/Users` visible `no`; `0` secret-like variables; in each of
`OUTPUT` and `DOCKER-USER` two `ACCEPT … --dport 53` lines and one `REJECT` line; the VM's
curl to the Mac exits 7 (refused) and the container's `nc` exits 1; GitHub reachable
(`200`); `aarch64`.

Lima's DNS answers on the Mac-side address 192.168.5.2, which is why port 53 is let through.
Without the rule the VM does reach a server listening on the Mac's `127.0.0.1`: on
2026-12-15 a test server on the Mac answered `200` to the VM until the rule was in place,
then the VM and a container were refused.

## 4. Register the runners

1. On GitHub: the repository → **Settings → Actions → Runners → New self-hosted runner**,
   choose **Linux** and **ARM64**. The page shows a `./config.sh --url … --token XXXX` line.
   Copy only the token value. It is valid for one hour and only registers runners.
2. Run the command below and paste the token at the hidden prompt:

```bash
scripts/ci-runner/runner.sh register
```

It registers `capstone-ci-1` and `capstone-ci-2` with the label `capstone-ci` and installs
each as a systemd service in the VM (they start again whenever the VM starts).

## 5. Check that the runners are idle

On GitHub, **Settings → Actions → Runners** lists both runners as **Idle**. Or:

```bash
gh api repos/jumpei-prodapt/FinalCapstone/actions/runners --jq '.runners[] | [.name, .status, .busy] | @tsv'
```

Expect `online` and `false` for both.

## 6. Re-run the open pull requests

A pull request opened before the self-hosted workflow reached main keeps asking for
`ubuntu-latest` (and stays blocked) until **its branch contains main**. Bring main into each
such branch: press **Update branch** on the pull request, or

```bash
git switch <branch> && git fetch origin && git merge origin/main && git push
```

The push starts a run with the new workflow; its jobs show the runner name `capstone-ci-1` or
`capstone-ci-2` in their log header.

What does not work:

- **Re-run jobs** re-runs the old commit with the old workflow.
- **Closing and reopening** did not switch the runner. On 2026-12-15, two minutes after the
  merge, pull requests #50 and #52 were closed and reopened. The new runs (49534025362,
  49534038655) carried the new base commit in their event but still requested
  `ubuntu-latest`, which only the old workflow does. Inferred: the run read the workflow
  from the test merge commit computed before main changed, and GitHub rebuilt that commit
  only during the reopen. Merging main into the branch does not depend on that timing.
- A pull request with a **merge conflict** gets no `pull_request` run at all (#53 on
  2026-12-15): resolve the conflict in the merge above first.

## 7. Day to day

- The Mac must be on, awake and online, and the VM running, for CI to run (W157). Jobs
  wait in the queue while the runner is offline and fail after 24 hours.
- After a Mac restart: `scripts/ci-runner/runner.sh start`. To keep the Mac awake while
  CI runs: `caffeinate -i` in a spare terminal.
- `scripts/ci-runner/runner.sh status` shows the VM and the runner services.
- A push to main (a merge) runs only `protected-paths`; the heavy jobs ran on the pull
  request. To record a release run on main: **Actions → ci → Run workflow** on `main`.

## 8. Fallback to GitHub-hosted runners

When the Mac cannot run CI, either:

- add the label `ci-github-hosted` to the pull request, then push to it (the label is read
  when the run starts); remove the label to go back, or
- **Actions → ci → Run workflow**, pick the branch and `runner: github-hosted`.

Hosted runs use the account's Actions minutes, so they run only after the billing issue is
fixed or the monthly minutes reset.

## 9. Stop or remove

- Stop for now: `scripts/ci-runner/runner.sh stop` (jobs queue until `start`).
- Remove for good: on GitHub, **Settings → Actions → Runners**, open each `capstone-ci-*`
  runner and **Remove** it (force remove: the token-based removal is not needed). Then:

```bash
scripts/ci-runner/runner.sh delete
```

and, if Lima is not used for anything else, `brew uninstall lima`.

- After a job you do not trust ran on it, delete and recreate the VM (steps 2 to 5): the VM
  is not reset between jobs (W158).

## What the VM can see, and what it cannot

Cannot: the Mac's home folder, `.env` (with the shared OpenAI key), SSH keys, browser data,
the keychain, Docker Desktop's containers, or services listening on the Mac (rejected by
`ci-block-mac-host`). No repository secret is passed to the jobs: the repository has none,
and the workflow passes no `OPENAI_API_KEY` (the eval gate replays recordings).

Still exposed (W158): code from any pull request branch runs in the VM with internet access
and can reach other devices on the Mac's local network; it can read the runners'
registration credentials in `/home/runner/runner-*/` (and so take jobs as that runner), the
job's short-lived `GITHUB_TOKEN` (read-only), the repository checkout, and whatever an
earlier job left in the VM. As the `docker` group member it is root inside the VM. A
hypervisor escape would run as the owner's macOS user. Only the owner's two accounts can
open pull requests on this private repository; never use this runner for a public one.
