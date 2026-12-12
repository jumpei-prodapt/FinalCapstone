"""The protected-path check must flag spec changes that are not declared."""

import pytest

from harness.protected import Commit, is_protected, violations


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/acceptance/test_payments.py", True),
        ("tests/leakage/test_logs.py", True),
        ("eval/thresholds.yaml", True),
        ("harness/leak_scan.py", True),
        (".github/workflows/ci.yml", True),
        ("Makefile", True),
        ("AGENTS.md", True),
        ("tests/conftest.py", True),
        ("tests/support/api.py", True),
        ("app/payments.py", False),
        ("tests/unit/test_tokens.py", False),
        ("PLAN.md", False),
    ],
)
def test_protected_patterns(path: str, expected: bool) -> None:
    assert is_protected(path) is expected


def test_protected_change_without_trailer_is_flagged() -> None:
    commit = Commit("a" * 40, "Make T03 pass\n", ("tests/acceptance/test_payments.py",))
    assert len(violations([commit])) == 1


def test_trailer_must_start_a_line() -> None:
    commit = Commit("b" * 40, "Tweak\n\nsee Spec-Change: nope\n", ("eval/thresholds.yaml",))
    assert len(violations([commit])) == 1


def test_declared_spec_change_passes() -> None:
    message = "Add T07\n\nSpec-Change: approve within limit case\n"
    commit = Commit("c" * 40, message, ("tests/acceptance/test_payments.py",))
    assert violations([commit]) == []


def test_implementation_change_needs_no_trailer() -> None:
    commit = Commit("d" * 40, "Implement hold\n", ("app/payments.py", "tests/unit/test_x.py"))
    assert violations([commit]) == []
