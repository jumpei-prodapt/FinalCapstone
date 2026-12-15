#!/bin/sh
# The owner's self-hosted CI runner: a Lima Linux VM on the Mac with no host folders, no port
# forwarding and no secrets, running GitHub's runner as a user without sudo (ADR-122).
# Steps and checks: docs/ci-self-hosted-runner.md.
#
# Usage (on the Mac, from the repository root):
#   scripts/ci-runner/runner.sh create     create and start the VM (no host mounts)
#   scripts/ci-runner/runner.sh provision  install Docker, Tesseract, the runner, the firewall
#   scripts/ci-runner/runner.sh verify     show what the VM can and cannot see
#   scripts/ci-runner/runner.sh register   asks for the registration token (hidden input)
#   scripts/ci-runner/runner.sh status     VM and runner services
#   scripts/ci-runner/runner.sh start|stop start or stop the VM (runners come back on start)
#   scripts/ci-runner/runner.sh delete     delete the VM (remove the runners on GitHub first)
set -eu

VM="${CI_VM:-capstone-ci}"
REPO_URL="${CI_REPO_URL:-https://github.com/jumpei-prodapt/FinalCapstone}"
LABEL="${CI_RUNNER_LABEL:-capstone-ci}"
RUNNERS="${RUNNERS:-2}"
here=$(cd "$(dirname "$0")" && pwd)

need_lima() {
  command -v limactl >/dev/null || { echo "limactl not found: brew install lima" >&2; exit 1; }
}

in_vm() { limactl shell --workdir / "$VM" -- "$@"; }

case "${1:-}" in
  create)
    need_lima
    # --plain: no host mounts, no port forwarding, no containerd. Nothing of the Mac's
    # disk is visible in the VM, and nothing the VM listens on appears on the Mac.
    limactl create --name="$VM" --plain --mount-none --vm-type=vz \
      --cpus="${CI_VM_CPUS:-4}" --memory="${CI_VM_MEMORY_GIB:-6}" --disk="${CI_VM_DISK_GIB:-30}" \
      --tty=false template:ubuntu-24.04
    limactl start "$VM"
    ;;
  provision)
    need_lima
    in_vm sudo env RUNNERS="$RUNNERS" sh -s < "$here/provision.sh"
    ;;
  verify)
    need_lima
    echo "== host mounts (expect none)"
    in_vm sh -c "mount | grep -Ei 'virtiofs| 9p|sshfs|fuse\\.' || echo none"
    echo "== /Users visible? (expect: no)"
    in_vm sh -c "ls /Users >/dev/null 2>&1 && echo YES || echo no"
    echo "== variables named like secrets in the runner user's environment (expect 0)"
    in_vm sudo -u runner -i sh -c "env | grep -Eci '^[^=]*(key|token|secret|password)[^=]*=' || true"
    echo "== firewall: to the Mac only DNS (expect per chain: ACCEPT udp 53, ACCEPT tcp 53, REJECT)"
    in_vm sh -c "sudo iptables -S OUTPUT | grep -E 'ACCEPT|REJECT'; sudo iptables -S DOCKER-USER | grep -E 'ACCEPT|REJECT'"
    echo "== a port on the Mac from the VM and from a container (expect refused, not reachable)"
    in_vm sh -c "curl -s -m 5 -o /dev/null http://host.lima.internal:22; echo vm curl exit \$? '(7 = refused)'"
    in_vm sudo -u runner docker run --rm busybox sh -c "nc -w 5 192.168.5.2 22 </dev/null; echo container nc exit \$?"
    echo "== internet (expect reachable)"
    in_vm sh -c "curl -s -m 10 -o /dev/null -w '%{http_code}\n' https://api.github.com"
    echo "== tools"
    in_vm sh -c "docker --version; tesseract --version 2>&1 | head -1; uname -m"
    ;;
  register)
    need_lima
    printf "Paste the registration token from GitHub (input hidden): " >&2
    stty -echo 2>/dev/null || true
    IFS= read -r token
    stty echo 2>/dev/null || true
    printf "\n" >&2
    [ -n "$token" ] || { echo "no token given" >&2; exit 1; }
    i=1
    while [ "$i" -le "$RUNNERS" ]; do
      # The token goes over stdin into the VM, so it is in no command line or shell history
      # on the Mac. It is valid for one hour and only for registering runners.
      printf '%s\n' "$token" | in_vm sudo -u runner -H sh -c \
        "IFS= read -r t && cd /home/runner/runner-$i && ./config.sh --unattended --replace \
          --url '$REPO_URL' --token \"\$t\" --name '$VM-$i' --labels '$LABEL' --work _work"
      i=$((i + 1))
    done
    token=""
    # Per-runner TMPDIR (see provision.sh) needs the .env that config.sh just wrote.
    in_vm sudo env RUNNERS="$RUNNERS" sh -s < "$here/provision.sh" >/dev/null
    # Services start only after every runner is configured: no job runs in the VM while the
    # token is on a config.sh command line there (a job could read it with ps).
    i=1
    while [ "$i" -le "$RUNNERS" ]; do
      # /home/runner is not readable by the VM's login user (mode 750), so cd as root.
      in_vm sudo sh -c "cd /home/runner/runner-$i && ./svc.sh install runner && ./svc.sh start"
      i=$((i + 1))
    done
    echo "registered $RUNNERS runner(s) with label $LABEL; check Settings -> Actions -> Runners"
    ;;
  status)
    need_lima
    limactl list "$VM"
    in_vm sh -c "systemctl list-units --no-pager --all 'actions.runner.*' 'ci-block-mac-host*'"
    ;;
  start) need_lima; limactl start "$VM" ;;
  stop) need_lima; limactl stop "$VM" ;;
  delete) need_lima; limactl delete --force "$VM" ;;
  *)
    sed -n '2,15p' "$0"
    exit 2
    ;;
esac
