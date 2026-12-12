"""Pytest rules for the harness (loaded with -p harness.pytest_plugin).

1. A skipped (or xfailed) test fails the run. Required checks must run, not be skipped.
2. --require-gate=<gate> fails the run when any requirement id of that gate in
   harness/required.yaml has no collected test marked @pytest.mark.req("<id>").
   The collected tests still run first, so a gate that is not complete yet still shows
   whether the tests that exist pass (ADR-022).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REQUIRED_FILE = Path(__file__).resolve().parent / "required.yaml"


def load_required(path: Path = REQUIRED_FILE) -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def missing_requirements(
    gates: list[str], found_ids: set[str], path: Path = REQUIRED_FILE
) -> dict[str, list[str]]:
    required = load_required(path)
    missing: dict[str, list[str]] = {}
    for gate in gates:
        if gate not in required:
            raise pytest.UsageError(f"unknown gate {gate!r}; known: {sorted(required)}")
        absent = sorted(set(required[gate]) - found_ids)
        if absent:
            missing[gate] = absent
    return missing


class HarnessRules:
    """One instance per pytest run (so nested runs in pytester do not share state)."""

    def __init__(self, config: pytest.Config) -> None:
        self.config = config
        self.skipped: list[str] = []
        self.missing: dict[str, list[str]] = {}

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        gates: list[str] = self.config.getoption("--require-gate")
        if not gates:
            return
        found = {
            str(marker.args[0]) for item in session.items for marker in item.iter_markers("req")
        }
        # Recorded, not raised: the tests run and the gate fails at the end of the session.
        self.missing = missing_requirements(gates, found)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.skipped:
            self.skipped.append(report.nodeid)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if (self.skipped or self.missing) and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        if self.skipped:
            terminalreporter.write_line(
                f"harness: {len(self.skipped)} skipped test(s) fail the run: "
                + ", ".join(self.skipped),
                red=True,
            )
        if self.missing:
            terminalreporter.write_line(
                "harness: Required tests are missing, so the gate fails:", red=True
            )
            for gate, ids in self.missing.items():
                terminalreporter.write_line(f"  {gate}: {', '.join(ids)}", red=True)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--require-gate",
        action="append",
        default=[],
        help="fail unless every requirement id of this gate has a test (harness/required.yaml)",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "req(id): links a test to a requirement id in harness/required.yaml"
    )
    config.pluginmanager.register(HarnessRules(config), f"harness-rules-{id(config)}")
