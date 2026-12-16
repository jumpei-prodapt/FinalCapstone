"""scripts/scan_seed_pack.py (runbook step 2; W151, W152).

A tmp folder stands in for the panel's seed pack, with two planted issues: a fake key
shaped like a test value and `subprocess` with `shell=True`. bandit is the real one from
this venv. gitleaks is not installed locally or in the `check` job, so a stand-in writes a
gitleaks-shaped JSON report that holds the matched value (as the real report's Secret,
Match and Line fields do): the scanner must keep only file, line and rule.
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

from harness.leak_scan import LeakScanner
from scripts import scan_seed_pack as scanner

# Built at run time so this file holds no key-shaped literal for the repo's own gitleaks.
FAKE_KEY = "sk_" + "test_" + "Zq8" + "FAKEFAKE" + "7Lm2Np4Rt6Vx9"
CANARY = "POL-MTR-CANARY-7781"


def _pack(root: Path) -> Path:
    pack = root / "seed-pack"
    (pack / "service").mkdir(parents=True)
    (pack / "service" / "app.py").write_text(
        "import subprocess\n"
        "\n"
        f'SECRET_TOKEN = "{FAKE_KEY}"\n'
        "\n"
        "\n"
        "def export(name):\n"
        '    return subprocess.run("tar czf out.tgz " + name, shell=True)\n'
    )
    (pack / "service" / "data.csv").write_text(f"policy\n{CANARY}\n")
    return pack


def _fake_gitleaks(bin_dir: Path) -> None:
    """Writes a report like gitleaks' JSON, with the value in Secret, Match and Line."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    exe = bin_dir / "gitleaks"
    report = [
        {
            "RuleID": "generic-api-key",
            "File": "service/app.py",
            "StartLine": 3,
            "Secret": FAKE_KEY,
            "Match": f'SECRET_TOKEN = "{FAKE_KEY}"',
            "Line": f'SECRET_TOKEN = "{FAKE_KEY}"',
        }
    ]
    exe.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "args = sys.argv[1:]\n"
        "out = args[args.index('--report-path') + 1]\n"
        f"open(out, 'w').write(json.dumps({report!r}))\n"
        "sys.exit(1)\n"
    )
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)


def _tools_with_fake_gitleaks(tmp_path: Path) -> str:
    fake_bin = tmp_path / "bin"
    _fake_gitleaks(fake_bin)
    return f"{fake_bin}:{Path(sys.executable).parent}"


def test_planted_issues_are_reported(tmp_path: Path) -> None:
    pack = _pack(tmp_path)
    results = {r.tool: r for r in scanner.scan(pack, _tools_with_fake_gitleaks(tmp_path))}

    bandit = results["bandit"]
    assert bandit.status == scanner.FINDINGS
    rules = {(f.location, f.rule.split()[0]) for f in bandit.findings}
    assert ("service/app.py:7", "B602") in rules  # shell=True
    assert ("service/app.py:3", "B105") in rules  # hard-coded secret

    leaks = results["gitleaks"]
    assert leaks.status == scanner.FINDINGS
    assert [(f.location, f.rule) for f in leaks.findings] == [
        ("service/app.py:3", "generic-api-key")
    ]
    # no requirements*.txt in the pack: pip-audit did not run, and says so
    assert results["pip-audit"].status == scanner.NOT_RUN


def test_missing_tools_are_not_run_never_clean(tmp_path: Path) -> None:
    empty = tmp_path / "no-tools"
    empty.mkdir()
    pack = _pack(tmp_path)
    (pack / "requirements.txt").write_text("requests==2.0.0\n")

    results = scanner.scan(pack, str(empty))

    assert [(r.tool, r.status) for r in results] == [
        ("bandit", scanner.NOT_RUN),
        ("gitleaks", scanner.NOT_RUN),
        ("pip-audit", scanner.NOT_RUN),
    ]
    summary = scanner.render(pack, results, scanner.dt.datetime(2026, 12, 15))
    assert "| bandit | not run | 0 | bandit is not installed |" in summary
    assert scanner.CLEAN not in summary


def test_summary_and_stdout_hold_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = _pack(tmp_path)
    out = tmp_path / "evidence" / "scan.md"
    monkeypatch.setenv("SEED_SCAN_TOOL_PATH", _tools_with_fake_gitleaks(tmp_path))

    assert scanner.main([str(pack), "--out", str(out)]) == 0

    summary = out.read_text()
    printed = capsys.readouterr()
    assert "generic-api-key" in summary and "B602" in summary
    for text in (summary, printed.out, printed.err):
        assert FAKE_KEY not in text
        assert FAKE_KEY[-8:] not in text
        assert "shell=True" not in text  # no code snippet either
        assert LeakScanner.from_file().scan(text) == []


def test_pip_audit_errors_are_not_clean(tmp_path: Path) -> None:
    """A run that gives no JSON (network reset, W138) is an error, not a clean result."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    exe = fake_bin / "pip-audit"
    exe.write_text(f"#!{sys.executable}\nimport sys\nsys.exit(1)\n")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    pack = _pack(tmp_path)
    (pack / "requirements.txt").write_text("requests==2.0.0\n")

    result = scanner.run_pip_audit(pack, str(fake_bin))

    assert result.status == scanner.ERROR
    assert json.dumps(result.__dict__, default=str).count(FAKE_KEY) == 0
