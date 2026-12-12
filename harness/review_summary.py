"""Write the body of a pull request so the reviewer knows where to look first.

Usage: python -m harness.review_summary [--base origin/main] [--head HEAD]

The files changed since the merge base are grouped in review order: code behind a red line,
then the spec and harness (protected paths), decisions (ADRs), implementation, tests and the
rest. Every group is printed, with "なし" when empty, so "no red-line code changed" is
stated rather than implied. Only facts read from git are generated; the summary, the checks
that were run and what was not done are left for the author to write, because a number
nobody measured must not appear in a pull request.

The output is in Japanese because the owner reviews in Japanese.
Protected file: changing it needs a Spec-Change line.
"""

from __future__ import annotations

import argparse
import subprocess  # nosec B404 - runs fixed git commands only
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

from harness.adr import APPROVAL, FILE_NAME, Header, HeaderError, parse_header
from harness.protected import TRAILER, is_protected

RED_LINES = {
    1: "機微情報を平文で外に出さない",
    2: "請求を却下しない",
    3: "正しい承認なしに支払わない",
}
# Code that implements a red-line control. A new module that does so is added here, which is
# itself a protected change the owner sees.
RED_LINE_PATHS: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("app/privacy/*", (1,)),
    ("app/llm/*", (1,)),
    ("app/observability.py", (1,)),
    ("app/errors.py", (1,)),
    ("app/domain.py", (2,)),
    ("app/models.py", (1, 2, 3)),
    ("app/payments.py", (3,)),
    ("app/investigations.py", (3,)),
    ("app/audit.py", (3,)),
    ("app/idempotency.py", (3,)),
    ("app/users.py", (3,)),
)

GROUPS = (
    ("red_line", "1. 赤線に関わるコード"),
    ("spec", "2. 仕様と検証（保護パス。コミットに Spec-Change が必要）"),
    ("decision", "3. 判断（ADR）"),
    ("implementation", "4. 実装"),
    ("tests", "5. テスト"),
    ("other", "6. その他"),
)
ADR_DIR = "docs/adr"

_STATUS = {"A": "追加", "M": "変更", "D": "削除"}
_IMPORTANCE = {"high": "高", "low": "低"}
_DECIDER = {"human": "人が決定", "ai": "AIが決定"}
_ADR_STATUS = {"proposed": "提案", "accepted": "承認済み", "superseded": "置き換え済み"}


@dataclass(frozen=True)
class FileChange:
    path: str
    status: str
    added: int | None
    removed: int | None


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    subject: str
    message: str


def red_lines_of(path: str) -> tuple[int, ...]:
    for pattern, lines in RED_LINE_PATHS:
        if fnmatch(path, pattern):
            return lines
    return ()


def is_adr_file(path: str) -> bool:
    return Path(path).parent.as_posix() == ADR_DIR and FILE_NAME.match(Path(path).name) is not None


def classify(path: str) -> str:
    if is_protected(path):
        return "spec"
    if red_lines_of(path):
        return "red_line"
    if path.startswith(f"{ADR_DIR}/"):
        return "decision"
    if path.startswith("app/"):
        return "implementation"
    if path.startswith("tests/"):
        return "tests"
    return "other"


def _size(change: FileChange) -> str:
    if change.added is None or change.removed is None:
        return "バイナリ"
    return f"+{change.added} −{change.removed}"


def _header_words(header: Mapping[str, object]) -> str:
    importance = _IMPORTANCE.get(str(header.get("importance")), str(header.get("importance")))
    decider = _DECIDER.get(str(header.get("decided_by")), str(header.get("decided_by")))
    status = _ADR_STATUS.get(str(header.get("status")), str(header.get("status")))
    return f"{header.get('id', '?')} 重要度{importance}・{decider}・{status}"


def _adr_notes(
    before: Mapping[str, object] | None, after: Mapping[str, object] | None
) -> list[str]:
    notes: list[str] = []
    if after:
        if after.get("importance") == "high" and after.get("status") == "proposed":
            notes.append("**人の承認待ち**")
        if after.get("decided_by") == "ai" and after.get("reviewed") is False:
            notes.append("目を通す対象（make adr-review）")
    if before and after:
        for key, label in (("importance", "重要度"), ("status", "状態"), ("decided_by", "決定者")):
            if before.get(key) != after.get(key):
                notes.append(f"{label}が {before.get(key)} → {after.get(key)}")
    return notes


def _file_line(
    change: FileChange,
    group: str,
    adr_before: Mapping[str, Header],
    adr_after: Mapping[str, Header],
) -> str:
    line = f"- `{change.path}` {_STATUS.get(change.status, '変更')} ({_size(change)})"
    if group == "red_line":
        names = "、".join(f"赤線{n}: {RED_LINES[n]}" for n in red_lines_of(change.path))
        line += f" — {names}"
    if group == "decision" and is_adr_file(change.path):
        before, after = adr_before.get(change.path), adr_after.get(change.path)
        header = after or before
        if header:
            line += f" — {_header_words(header)}: {header.get('title', '')}"
        notes = _adr_notes(before, after)
        if notes:
            line += "\n  - " + "、".join(notes)
    return line


def _trailers(message: str) -> list[str]:
    found = ["Spec-Change"] if TRAILER.search(message) else []
    found += [f"Decision-Approved: {adr_id}" for adr_id in APPROVAL.findall(message)]
    return found


def render(
    files: Iterable[FileChange],
    commits: Iterable[CommitInfo],
    adr_before: Mapping[str, Header],
    adr_after: Mapping[str, Header],
    base: str,
) -> str:
    files = sorted(files, key=lambda f: f.path)
    commits = list(commits)
    added = sum(f.added or 0 for f in files)
    removed = sum(f.removed or 0 for f in files)
    out = [
        "## 要約",
        "",
        "<!-- 手で書く: 何のための変更か、1〜3行 -->",
        "",
        "## レビューの順番（自動生成: make review-summary）",
        "",
        f"base `{base}` との差分: {len(files)} ファイル（+{added} −{removed}）、"
        f"コミット {len(commits)}。上から順に見る。",
    ]
    for group, title in GROUPS:
        members = [f for f in files if classify(f.path) == group]
        out += ["", f"### {title}（{len(members)}）", ""]
        if not members:
            out.append("なし")
        out += [_file_line(f, group, adr_before, adr_after) for f in members]
    out += ["", "### コミット（古い順。1つずつ読める）", ""]
    if not commits:
        out.append("なし")
    for commit in commits:
        trailers = _trailers(commit.message)
        suffix = f" [{', '.join(trailers)}]" if trailers else ""
        out.append(f"- `{commit.sha[:7]}` {commit.subject}{suffix}")
    out += [
        "",
        "## 確認したこと",
        "",
        "<!-- 手で書く: 実行したコマンドと結果。走らせていないものや測っていない数字は書かない -->",
        "",
        "## やっていないこと・前提",
        "",
        "<!-- 手で書く -->",
        "",
    ]
    return "\n".join(out)


def _git(*args: str, cwd: Path | None = None) -> str:
    # Fixed git command with no shell; args come from this module, not from users.
    result = subprocess.run(  # noqa: S603  # nosec B603 B607
        ["git", *args],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    return result.stdout


def _count(value: str) -> int | None:
    return None if value == "-" else int(value)


def _header_at(rev: str, path: str, cwd: Path | None) -> Header | None:
    try:
        return parse_header(_git("show", f"{rev}:{path}", cwd=cwd))
    except (HeaderError, subprocess.CalledProcessError):
        return None


def summarize(base: str, head: str = "HEAD", cwd: Path | None = None) -> str:
    merge_base = _git("merge-base", base, head, cwd=cwd).strip()
    statuses: dict[str, str] = {}
    for line in _git(
        "diff", "--name-status", "--no-renames", merge_base, head, cwd=cwd
    ).splitlines():
        status, _, path = line.partition("\t")
        statuses[path] = status[:1]
    files: list[FileChange] = []
    for line in _git("diff", "--numstat", "--no-renames", merge_base, head, cwd=cwd).splitlines():
        added, removed, path = line.split("\t", 2)
        files.append(FileChange(path, statuses.get(path, "M"), _count(added), _count(removed)))
    adr_before: dict[str, Header] = {}
    adr_after: dict[str, Header] = {}
    for change in files:
        if not is_adr_file(change.path):
            continue
        if change.status != "A" and (header := _header_at(merge_base, change.path, cwd)):
            adr_before[change.path] = header
        if change.status != "D" and (header := _header_at(head, change.path, cwd)):
            adr_after[change.path] = header
    log = _git("log", "--reverse", "--format=%H%x00%s%x00%B%x1e", f"{merge_base}..{head}", cwd=cwd)
    commits = []
    for entry in log.split("\x1e"):
        if entry.strip():
            sha, subject, message = entry.strip("\n").split("\x00", 2)
            commits.append(CommitInfo(sha, subject, message))
    return render(files, commits, adr_before, adr_after, base)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base", default="origin/main", help="branch the PR merges into")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args(argv)
    print(summarize(args.base, args.head), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
