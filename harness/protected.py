"""Protected paths: spec and verification files that implementation work must not change.

A commit that touches one of them must carry a line "Spec-Change: <reason>" in its
message. CI runs this check over the pushed commits and fails otherwise.

Usage: python -m harness.protected --range BASE..HEAD
"""

from __future__ import annotations

import argparse
import re
import subprocess  # nosec B404 - runs fixed git commands only
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatch

PROTECTED_PATTERNS = (
    "AGENTS.md",
    "Makefile",
    ".github/workflows/*",
    ".githooks/*",
    "harness/*",
    "eval/*",
    "tests/acceptance/*",
    "tests/architecture/*",
    "tests/leakage/*",
    "tests/access_negative/*",
    "tests/harness/*",
    "tests/conftest.py",
    "tests/support/*",
)
TRAILER = re.compile(r"^Spec-Change:[ \t]*\S", re.MULTILINE)


@dataclass(frozen=True)
class Commit:
    sha: str
    message: str
    files: tuple[str, ...]


def is_protected(path: str) -> bool:
    return any(fnmatch(path, pattern) for pattern in PROTECTED_PATTERNS)


def violations(commits: Iterable[Commit]) -> list[str]:
    found: list[str] = []
    for commit in commits:
        touched = sorted(f for f in commit.files if is_protected(f))
        if touched and not TRAILER.search(commit.message):
            found.append(
                f"{commit.sha[:10]} changes protected paths without a 'Spec-Change:' line: "
                + ", ".join(touched)
            )
    return found


def _git(*args: str) -> str:
    # Fixed git command with no shell; args come from this module, not from users.
    result = subprocess.run(  # noqa: S603  # nosec B603 B607
        ["git", *args],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def commits_in_range(rev_range: str) -> list[Commit]:
    shas = _git("rev-list", "--reverse", rev_range).split()
    commits = []
    for sha in shas:
        message = _git("log", "-1", "--format=%B", sha)
        files = _git("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha).split()
        commits.append(Commit(sha, message, tuple(files)))
    return commits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--range", required=True, help="git revision range, e.g. origin/main..HEAD")
    args = parser.parse_args(argv)
    commits = commits_in_range(args.range)
    found = violations(commits)
    for line in found:
        print(f"protected-paths: {line}")
    if found:
        print(
            "protected-paths: FAIL. Implementation work must not change tests, thresholds, "
            "canaries or the harness. If this is a deliberate spec change, amend the commit "
            "message with 'Spec-Change: <reason>'."
        )
        return 1
    print(f"protected-paths: OK ({len(commits)} commit(s) checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
