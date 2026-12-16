"""Static scan of the panel's seed pack, or of this repository (runbook step 2; W151, W152).

    uv run python -m scripts.scan_seed_pack <path>          # a received seed pack (a folder)
    uv run python -m scripts.scan_seed_pack .               # this repository (the baseline)

Runs the three scanners of the CI security gate (`.github/workflows/ci.yml`, `make
security-core`, `make secrets-scan`) and writes a Markdown summary to
`evidence/seeded-vulnerability/scan-<date>.md` (`--out` to change it).

- bandit: on this repository exactly as `make security-core` does (`-r app harness -c
  pyproject.toml`). On a pack: the whole folder with no config, so the pack's own tests
  are scanned too (the seed may sit anywhere).
- gitleaks: on this repository as `make secrets-scan` does (git history, `.gitleaksignore`
  applies). On a pack: the files, without git (`--no-git`), since a pack may have no history.
  Always `--redact`; the JSON report goes to a temporary file that is deleted.
- pip-audit: on this repository as `make security-core` does (the installed environment).
  On a pack: each `requirements*.txt` with `--disable-pip --no-deps`, so nothing is installed
  and no code of the pack or of its dependencies runs. A pack with only a `pyproject.toml`
  is not audited: pip-audit would build the project, which runs the pack's code.

The pack's code is never imported or run: the scanners read files.

`SEED_SCAN_TOOL_PATH`, if set, is the only PATH searched for the scanners (tests use it).

A scanner that is not installed is reported as "not run", never as clean. A scanner that
fails is reported as "error" with its exit code, never as clean. The summary names the
file, the line and the rule of each finding; it never holds a matched secret, a code
snippet or a scanner's stderr (which can quote what it matched).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess  # nosec B404: runs the fixed scanner binaries, never the pack's code
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO / "evidence" / "seeded-vulnerability"
TIMEOUT_S = 600

NOT_RUN = "not run"
FINDINGS = "findings"
CLEAN = "no findings"
ERROR = "error"


@dataclass
class Finding:
    location: str  # file:line, or package==version for a dependency
    rule: str
    detail: str = ""  # scanner's fixed rule text or advisory id, never matched content


@dataclass
class ToolResult:
    tool: str
    command: str
    status: str
    note: str = ""
    findings: list[Finding] = field(default_factory=list)


def find_tool(name: str, search_path: str | None = None) -> str | None:
    """The scanner's executable: on `search_path` if given, else PATH and this venv's bin."""
    if search_path is not None:
        return shutil.which(name, path=search_path)
    found = shutil.which(name)
    if found:
        return found
    return shutil.which(name, path=str(Path(sys.executable).parent))


def _run(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  # nosec B603: fixed argv, no shell
        argv, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_S, check=False
    )


def _rel(path: str, root: Path) -> str:
    """`path` (absolute, or relative to `root`) relative to `root`."""
    try:
        return str((root / path).resolve().relative_to(root.resolve()))
    except ValueError:
        return Path(path).name


def _is_repo(target: Path) -> bool:
    return target.resolve() == REPO.resolve()


def run_bandit(target: Path, search_path: str | None = None) -> ToolResult:
    exe = find_tool("bandit", search_path)
    if _is_repo(target):
        args = ["-r", "app", "harness", "-c", "pyproject.toml"]
        cwd = REPO
    else:
        args = ["-r", ".", "-x", "./.venv,./node_modules"]
        cwd = target
    shown = "bandit -q " + " ".join(args) + " -f json"
    if exe is None:
        return ToolResult("bandit", shown, NOT_RUN, "bandit is not installed")
    proc = _run([exe, "-q", *args, "-f", "json"], cwd)
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return ToolResult("bandit", shown, ERROR, f"exit code {proc.returncode}, no JSON report")
    if proc.returncode not in (0, 1) or data.get("errors"):
        return ToolResult(
            "bandit",
            shown,
            ERROR,
            f"exit code {proc.returncode}, {len(data.get('errors', []))} file errors",
        )
    findings = [
        Finding(
            f"{_rel(r['filename'], cwd)}:{r['line_number']}",
            f"{r['test_id']} {r['test_name']}",
            f"severity {r['issue_severity']}, confidence {r['issue_confidence']}",
        )
        for r in data.get("results", [])
    ]
    return ToolResult("bandit", shown, FINDINGS if findings else CLEAN, findings=findings)


def run_gitleaks(target: Path, search_path: str | None = None) -> ToolResult:
    exe = find_tool("gitleaks", search_path)
    repo = _is_repo(target)
    mode = [] if repo else ["--no-git"]
    shown = " ".join(["gitleaks detect --no-banner --redact", *mode, "--source <target>"])
    if exe is None:
        return ToolResult("gitleaks", shown, NOT_RUN, "gitleaks is not installed")
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "gitleaks.json"
        argv = [exe, "detect", "--no-banner", "--redact", *mode, "--source", str(target)]
        argv += ["--report-format", "json", "--report-path", str(report), "--exit-code", "1"]
        proc = _run(argv, target)
        if proc.returncode not in (0, 1) or not report.exists():
            return ToolResult("gitleaks", shown, ERROR, f"exit code {proc.returncode}")
        try:
            data = json.loads(report.read_text() or "[]")
        except json.JSONDecodeError:
            return ToolResult("gitleaks", shown, ERROR, "unreadable JSON report")
    # Only file, line and rule are kept. Secret, Match and Line hold the value: dropped.
    findings = [
        Finding(
            f"{_rel(str(r.get('File', '?')), target)}:{r.get('StartLine', '?')}",
            str(r.get("RuleID", "?")),
            f"commit {str(r['Commit'])[:12]}" if r.get("Commit") else "",
        )
        for r in data or []
    ]
    return ToolResult("gitleaks", shown, FINDINGS if findings else CLEAN, findings=findings)


def run_pip_audit(target: Path, search_path: str | None = None) -> ToolResult:
    exe = find_tool("pip-audit", search_path)
    if _is_repo(target):
        runs = [("pip-audit --progress-spinner off -f json", [])]
    else:
        reqs = sorted(target.rglob("requirements*.txt"))
        if not reqs:
            note = (
                "no requirements*.txt; a pyproject.toml is not audited because pip-audit "
                "would build the pack's project and run its code"
                if (target / "pyproject.toml").exists()
                else "no dependency manifest found"
            )
            return ToolResult("pip-audit", "pip-audit -r <requirements>", NOT_RUN, note)
        runs = [
            (
                f"pip-audit --progress-spinner off -f json --disable-pip --no-deps "
                f"-r {_rel(str(r), target)}",
                ["--disable-pip", "--no-deps", "-r", str(r)],
            )
            for r in reqs
        ]
    shown = "; ".join(cmd for cmd, _ in runs)
    if exe is None:
        return ToolResult("pip-audit", shown, NOT_RUN, "pip-audit is not installed")
    findings: list[Finding] = []
    for _, extra in runs:
        proc = _run([exe, "--progress-spinner", "off", "-f", "json", *extra], target)
        try:
            data = json.loads(proc.stdout or "")
        except json.JSONDecodeError:
            # Network failures (W138) and unpinned requirements end here: an error, not clean.
            return ToolResult("pip-audit", shown, ERROR, f"exit code {proc.returncode}")
        deps = data.get("dependencies", data) if isinstance(data, dict) else data
        for dep in deps:
            for vuln in dep.get("vulns", []):
                fixes = ", ".join(vuln.get("fix_versions", [])) or "none"
                findings.append(
                    Finding(
                        f"{dep.get('name')}=={dep.get('version')}",
                        str(vuln.get("id")),
                        f"fixed in {fixes}",
                    )
                )
    return ToolResult("pip-audit", shown, FINDINGS if findings else CLEAN, findings=findings)


def scan(target: Path, search_path: str | None = None) -> list[ToolResult]:
    return [
        run_bandit(target, search_path),
        run_gitleaks(target, search_path),
        run_pip_audit(target, search_path),
    ]


def render(target: Path, results: list[ToolResult], when: dt.datetime) -> str:
    label = "this repository" if _is_repo(target) else f"`{target.name}` (seed pack folder)"
    lines = [
        f"# Seed-pack scan: {label}",
        "",
        f"- Date: {when.isoformat(timespec='seconds')}",
        "- Command: `uv run python -m scripts.scan_seed_pack <path>`",
        "- Scanners: the CI security gate's (bandit, gitleaks, pip-audit). They find code"
        " patterns, secrets and known CVEs only; logic flaws such as IDOR or a missing role"
        " check need the review checklist in `docs/seeded-vulnerability-runbook.md` (W151).",
        '- "not run" means the scanner did not run: it is not a clean result.',
        "",
        "| Scanner | Status | Findings | Note |",
        "|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r.tool} | {r.status} | {len(r.findings)} | {r.note} |")
    for r in results:
        lines += ["", f"## {r.tool}: {r.status}", "", f"Command: `{r.command}`", ""]
        if r.note:
            lines += [r.note, ""]
        if r.findings:
            lines += ["| Location | Rule | Detail |", "|---|---|---|"]
            lines += [f"| `{f.location}` | {f.rule} | {f.detail} |" for f in r.findings]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path, help="seed pack folder, or . for this repository")
    parser.add_argument("--out", type=Path, default=None, help="summary file to write")
    args = parser.parse_args(argv)
    target: Path = args.path.resolve()
    if not target.is_dir():
        sys.stderr.write(f"not a folder: {args.path}\n")
        return 2
    when = dt.datetime.now(dt.UTC)
    out: Path = args.out or DEFAULT_OUT_DIR / f"scan-{when.date().isoformat()}.md"
    results = scan(target, os.environ.get("SEED_SCAN_TOOL_PATH"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(target, results, when))
    for r in results:
        sys.stdout.write(f"{r.tool}: {r.status} ({len(r.findings)} findings)\n")
    sys.stdout.write(f"summary: {out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
