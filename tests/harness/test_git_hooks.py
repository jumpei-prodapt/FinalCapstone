"""The git hooks that keep work off main (.githooks, enabled by make setup)."""

from __future__ import annotations

import subprocess  # nosec B404
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[2] / ".githooks"


def _git(cwd: Path, *args: str) -> None:
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args]
    subprocess.run(command, cwd=cwd, check=True, capture_output=True)  # noqa: S603  # nosec


def _run_hook(name: str, cwd: Path, stdin: str = "") -> int:
    result = subprocess.run(  # noqa: S603  # nosec B603 B607
        ["sh", str(HOOKS / name)],  # noqa: S607
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
    )
    return result.returncode


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def test_hooks_are_executable() -> None:
    for name in ("pre-commit", "pre-push"):
        assert (HOOKS / name).stat().st_mode & 0o111, f"{name} must be executable"


def test_a_commit_on_main_is_refused(repo: Path) -> None:
    assert _run_hook("pre-commit", repo) == 1


def test_a_commit_on_a_task_branch_is_allowed(repo: Path) -> None:
    _git(repo, "switch", "-q", "-c", "task/example")
    assert _run_hook("pre-commit", repo) == 0


def test_a_push_to_main_is_refused(repo: Path) -> None:
    line = f"refs/heads/task/x {'a' * 40} refs/heads/main {'b' * 40}\n"
    assert _run_hook("pre-push", repo, line) == 1


def test_a_push_of_main_among_other_refs_is_refused(repo: Path) -> None:
    lines = (
        f"refs/heads/task/x {'a' * 40} refs/heads/task/x {'0' * 40}\n"
        f"refs/heads/main {'a' * 40} refs/heads/main {'b' * 40}\n"
    )
    assert _run_hook("pre-push", repo, lines) == 1


def test_a_push_of_a_task_branch_is_allowed(repo: Path) -> None:
    line = f"refs/heads/task/x {'a' * 40} refs/heads/task/x {'0' * 40}\n"
    assert _run_hook("pre-push", repo, line) == 0
