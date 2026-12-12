"""The pull request body generator (harness/review_summary.py)."""

from __future__ import annotations

import subprocess  # nosec B404
from pathlib import Path

import pytest

from harness.review_summary import (
    GROUPS,
    RED_LINE_PATHS,
    RED_LINES,
    CommitInfo,
    FileChange,
    classify,
    render,
    summarize,
)

ADR_PATH = "docs/adr/ADR-030-example-choice.md"


def _change(path: str, status: str = "M", added: int = 3, removed: int = 1) -> FileChange:
    return FileChange(path, status, added, removed)


def _section(text: str, number: int) -> str:
    """The lines of group N, from its heading to the next heading."""
    start = text.index(f"### {number}. ")
    end = text.index("\n### ", start + 1)
    return text[start:end]


@pytest.mark.parametrize(
    ("path", "group"),
    [
        ("app/payments.py", "red_line"),
        ("app/privacy/tokens.py", "red_line"),
        ("app/llm/gateway.py", "red_line"),
        ("app/domain.py", "red_line"),
        ("AGENTS.md", "spec"),
        ("harness/adr.py", "spec"),
        ("tests/leakage/test_logs_and_errors.py", "spec"),
        (".githooks/pre-commit", "spec"),
        (ADR_PATH, "decision"),
        ("docs/adr/README.md", "decision"),
        ("app/claims.py", "implementation"),
        ("tests/unit/test_money.py", "tests"),
        ("README.md", "other"),
        ("docs/weaknesses.md", "other"),
    ],
)
def test_each_path_lands_in_one_review_group(path: str, group: str) -> None:
    assert classify(path) == group


def test_red_line_paths_name_known_red_lines() -> None:
    for pattern, lines in RED_LINE_PATHS:
        assert lines, pattern
        assert set(lines) <= set(RED_LINES), pattern


def test_groups_appear_in_review_order_and_empty_ones_say_none() -> None:
    text = render([_change("README.md")], [], {}, {}, "origin/main")

    positions = [text.index(f"### {title}") for _, title in GROUPS]
    assert positions == sorted(positions)
    assert "なし" in _section(text, 1).splitlines(), "an empty group must say so"
    assert "`README.md`" in _section(text, 6)


def test_a_red_line_file_names_its_red_line() -> None:
    text = render([_change("app/payments.py", added=10, removed=2)], [], {}, {}, "origin/main")

    section = _section(text, 1)
    assert "`app/payments.py` 変更 (+10 −2)" in section
    assert f"赤線3: {RED_LINES[3]}" in section
    assert "なし" not in section.splitlines()


def test_totals_count_files_and_lines() -> None:
    files = [_change("a.py", added=5, removed=1), _change("b.py", "A", 7, 0)]
    text = render(files, [], {}, {}, "origin/main")
    assert "2 ファイル（+12 −1）" in text


def test_a_binary_file_is_marked_and_not_counted() -> None:
    text = render([FileChange("docs/diagram.png", "A", None, None)], [], {}, {}, "main")
    assert "`docs/diagram.png` 追加 (バイナリ)" in text
    assert "1 ファイル（+0 −0）" in text


def test_a_high_decision_waiting_for_the_owner_is_flagged() -> None:
    header: dict[str, object] = {
        "id": "ADR-030",
        "title": "Example",
        "importance": "high",
        "decided_by": "ai",
        "status": "proposed",
    }
    text = render([_change(ADR_PATH, "A")], [], {}, {ADR_PATH: header}, "main")

    section = _section(text, 3)
    assert "ADR-030 重要度高・AIが決定・提案: Example" in section
    assert "**人の承認待ち**" in section


def test_an_unreviewed_agent_decision_points_to_adr_review() -> None:
    header: dict[str, object] = {
        "id": "ADR-030",
        "title": "Example",
        "importance": "low",
        "decided_by": "ai",
        "status": "accepted",
        "reviewed": False,
    }
    text = render([_change(ADR_PATH, "A")], [], {}, {ADR_PATH: header}, "main")
    assert "make adr-review" in _section(text, 3)


def test_a_changed_importance_or_status_is_shown() -> None:
    before: dict[str, object] = {"id": "ADR-030", "importance": "high", "status": "proposed"}
    after: dict[str, object] = {"id": "ADR-030", "importance": "low", "status": "accepted"}
    text = render([_change(ADR_PATH)], [], {ADR_PATH: before}, {ADR_PATH: after}, "main")

    section = _section(text, 3)
    assert "重要度が high → low" in section
    assert "状態が proposed → accepted" in section


def test_commits_show_their_spec_and_approval_lines() -> None:
    commits = [
        CommitInfo("a" * 40, "Change the spec", "Change the spec\n\nSpec-Change: why\n"),
        CommitInfo(
            "b" * 40,
            "Accept it",
            "Accept it\n\nDecision-Approved: ADR-030\nDecision-Approved: ADR-031\n",
        ),
        CommitInfo("c" * 40, "Plain", "Plain\n"),
    ]
    text = render([], commits, {}, {}, "main")

    assert "`aaaaaaa` Change the spec [Spec-Change]" in text
    assert "[Decision-Approved: ADR-030, Decision-Approved: ADR-031]" in text
    assert "`ccccccc` Plain\n" in text


def test_hand_written_sections_are_left_for_the_author() -> None:
    text = render([], [], {}, {}, "main")
    for heading in ("## 要約", "## 確認したこと", "## やっていないこと・前提"):
        assert heading in text
    assert "測っていない数字は書かない" in text


def _git(cwd: Path, *args: str) -> None:
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args]
    subprocess.run(command, cwd=cwd, check=True, capture_output=True)  # noqa: S603  # nosec


def test_summary_is_read_from_the_branch_in_git(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "payments.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "old.txt").write_text("old\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "task/example")

    (tmp_path / "app" / "payments.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    (tmp_path / "Makefile").write_text("check:\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "Spec and code", "-m", "Spec-Change: example")
    adr = tmp_path / ADR_PATH
    adr.parent.mkdir(parents=True)
    adr.write_text(
        "---\nid: ADR-030\ntitle: Example\nimportance: high\ncriteria: [spec_change]\n"
        "decided_by: ai\nstatus: proposed\n---\n\nBody\n",
        encoding="utf-8",
    )
    (tmp_path / "old.txt").unlink()
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "Propose a decision")

    text = summarize("main", "HEAD", cwd=tmp_path)

    assert "base `main` との差分: 4 ファイル" in text
    assert "コミット 2" in text
    assert "`app/payments.py` 変更 (+1 −0)" in _section(text, 1)
    assert "`Makefile` 追加" in _section(text, 2)
    assert "**人の承認待ち**" in _section(text, 3)
    assert "`old.txt` 削除" in _section(text, 6)
    assert text.index("Spec and code [Spec-Change]") < text.index("Propose a decision")
