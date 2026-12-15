#!/bin/sh
# Runs as root INSIDE the CI VM (scripts/ci-runner/runner.sh provision pipes it in).
# Installs what the CI jobs need, a dedicated `runner` user without sudo, the GitHub Actions
# runner (pinned version, checked against its published SHA-256), and a firewall rule that
# stops jobs from opening connections to the Mac. ADR-122, docs/ci-self-hosted-runner.md.
set -eu

RUNNER_VERSION="${RUNNER_VERSION:-2.339.0}"
# From https://github.com/actions/runner/releases/tag/v2.339.0 (checked 2026-12-15).
RUNNER_SHA256="${RUNNER_SHA256:-e129f0ffb318df105d5bfe077981e1e064fda500be5e9f115574f490d0e21429}"
RUNNERS="${RUNNERS:-2}"

export DEBIAN_FRONTEND=noninteractive
apt-get update
# Docker runs the jobs' service containers (pgvector); Tesseract is the package the hosted
# jobs install (ADR-004); git, make and curl are on GitHub's image and not on a cloud image.
apt-get install -y --no-install-recommends \
  ca-certificates curl git make jq docker.io tesseract-ocr iptables
systemctl enable --now docker

# The jobs run as `runner`: no sudo, member of docker (needed for service containers; inside
# this VM that is root-equivalent, which is why the VM is the isolation boundary).
id runner >/dev/null 2>&1 || useradd --create-home --shell /bin/bash runner
usermod -aG docker runner

tarball="actions-runner-linux-arm64-${RUNNER_VERSION}.tar.gz"
cd /tmp
if [ ! -f "$tarball" ]; then
  curl -fsSLo "$tarball" \
    "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/${tarball}"
fi
echo "${RUNNER_SHA256}  ${tarball}" | sha256sum -c -

i=1
while [ "$i" -le "$RUNNERS" ]; do
  dir="/home/runner/runner-$i"
  if [ ! -x "$dir/config.sh" ]; then
    install -d -o runner -g runner "$dir"
    tar -xzf "/tmp/$tarball" -C "$dir"
    chown -R runner:runner "$dir"
  fi
  i=$((i + 1))
done
/home/runner/runner-1/bin/installdependencies.sh

# Tesseract is built with OpenMP and starts a thread per CPU in every process. The tests run
# several OCR calls at once and the VM runs two jobs at once, so the threads swamp the CPUs:
# tests/integration/test_surge_sim.py took 103 s alone in this VM and 6 s with one thread
# (measured 2026-12-15), against a 120 s test timeout. Every service in the VM, the runners
# included, gets one OpenMP thread per process (W158).
# Each runner's jobs get their own temporary folder, the runner's _work/_temp, which the runner
# empties before every job. GitHub's hosted VMs are fresh per job, so actions may use fixed
# paths in /tmp: gitleaks-action downloads to /tmp/gitleaks.tmp and failed on all retries
# when an earlier job had left that file (run 49534605363). Also keeps the two runners apart.
# Applied to runners that are already registered (.runner exists); register applies it too.
i=1
while [ "$i" -le "$RUNNERS" ]; do
  dir="/home/runner/runner-$i"
  if [ -f "$dir/.runner" ]; then
    touch "$dir/.env"
    grep -v '^TMPDIR=' "$dir/.env" > "$dir/.env.new" || true
    echo "TMPDIR=$dir/_work/_temp" >> "$dir/.env.new"
    mv "$dir/.env.new" "$dir/.env"
    chown runner:runner "$dir/.env"
  fi
  i=$((i + 1))
done
rm -f /tmp/gitleaks.tmp

install -d /etc/systemd/system.conf.d
printf '[Manager]\nDefaultEnvironment=OMP_THREAD_LIMIT=1\n' > /etc/systemd/system.conf.d/ci-openmp.conf
systemctl daemon-reexec
for unit in $(systemctl list-units --plain --no-legend 'actions.runner.*' | awk '{print $1}'); do
  systemctl restart "$unit"
done

# Jobs must not reach the Mac: reject new connections from the VM and from its containers to
# the host address Lima gives the guest. Lima's DNS answers on the same address (port 53,
# served by Lima's network process, not by the Mac), so DNS is let through first.
cat > /usr/local/sbin/ci-block-mac-host <<'EOF'
#!/bin/sh
set -eu
host_ip=$(getent ahostsv4 host.lima.internal | awk 'NR==1 {print $1}')
[ -n "$host_ip" ] || host_ip=192.168.5.2
for chain in OUTPUT DOCKER-USER; do
  iptables -n -L "$chain" >/dev/null 2>&1 || iptables -N "$chain"
  iptables -C "$chain" -d "$host_ip" -m conntrack --ctstate NEW -j REJECT 2>/dev/null ||
    iptables -I "$chain" -d "$host_ip" -m conntrack --ctstate NEW -j REJECT
  for proto in udp tcp; do
    iptables -C "$chain" -d "$host_ip" -p "$proto" --dport 53 -j ACCEPT 2>/dev/null ||
      iptables -I "$chain" -d "$host_ip" -p "$proto" --dport 53 -j ACCEPT
  done
done
echo "ci-block-mac-host: new connections to $host_ip are rejected, except DNS"
EOF
chmod 755 /usr/local/sbin/ci-block-mac-host
cat > /etc/systemd/system/ci-block-mac-host.service <<'EOF'
[Unit]
Description=Reject connections from CI jobs to the Mac host (ADR-122)
After=docker.service network-online.target
Wants=docker.service network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/ci-block-mac-host

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now ci-block-mac-host.service
systemctl restart ci-block-mac-host.service

echo "provision: done (runner ${RUNNER_VERSION}, ${RUNNERS} runner folder(s) under /home/runner)"
