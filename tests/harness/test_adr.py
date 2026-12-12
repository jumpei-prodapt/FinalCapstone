"""The decision check must stop the agent from taking or changing a human's decision.

Every rule has a passing case next to its failing case, so a check that rejects
everything (or nothing) would fail here too.
"""

from __future__ import annotations

import subprocess  # nosec B404
from pathlib import Path

import pytest

from harness.adr import (
    CRITERIA,
    INDEX_END,
    INDEX_START,
    Change,
    HeaderError,
    Record,
    changes_in_range,
    check,
    index_problem,
    parse_header,
    problems,
    range_violations,
    render_index,
    unreviewed,
)

LOW_NAME = "ADR-030-queue-library.md"
HIGH_NAME = "ADR-031-llm-provider.md"


def _low(**overrides: object) -> dict[str, object]:
    header: dict[str, object] = {
        "id": "ADR-030",
        "title": "Use the Postgres job table",
        "importance": "low",
        "criteria": [],
        "decided_by": "ai",
        "status": "accepted",
        "date": "2026-12-12",
        "sources": ["https://example.org/queues (checked 2026-12-12)"],
        "revisit_when": "More than 1,000 jobs per second",
        "reviewed": False,
    }
    header.update(overrides)
    return header


def _high(**overrides: object) -> dict[str, object]:
    header: dict[str, object] = {
        "id": "ADR-031",
        "title": "LLM provider",
        "importance": "high",
        "criteria": ["external_commitment"],
        "decided_by": "human",
        "status": "accepted",
        "date": "2026-12-12",
        "sources": ["command: uv pip compile requirements.in"],
        "revisit_when": "The provider changes its residency terms",
        "approved_in": "chat 2026-12-12",
    }
    header.update(overrides)
    return header


def _file(header: dict[str, object], body: str = "\n## Decision\n\nText.\n") -> str:
    lines = ["---"]
    for key, value in header.items():
        lines.append(f"{key}: {value!r}" if not isinstance(value, list) else f"{key}: {value}")
    lines.append("---")
    return "\n".join(lines) + "\n" + body


# --- one header ----------------------------------------------------------------------


def test_valid_agent_decision_passes() -> None:
    assert problems(LOW_NAME, _low()) == []


def test_valid_human_decision_passes() -> None:
    assert problems(HIGH_NAME, _high()) == []


def test_unsure_agent_may_choose_high_without_a_criterion() -> None:
    header = _high(criteria=[], decided_by="ai", status="proposed")
    del header["approved_in"]
    assert problems(HIGH_NAME, header) == []


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (_low(criteria=["external_commitment"]), "importance must be high"),
        (_low(criteria=["made_up_criterion"]), "criteria must be a list"),
        (_low(criteria="external_commitment"), "criteria must be a list"),
        (_high(decided_by="ai"), "accepted only by a human"),
        (_high(approved_in=""), "approved_in"),
        (_low(reviewed="no"), "reviewed: true or false"),
        (_low(sources=[]), "sources must list"),
        (_low(sources=["  "]), "sources must list"),
        (_low(importance="medium"), "importance must be one of"),
        (_low(status="done"), "status must be one of"),
        (_low(decided_by="robot"), "decided_by must be one of"),
        (_low(title=""), "title is empty"),
        (_low(revisit_when=""), "revisit_when is empty"),
        (_low(date="12/12/2026"), "date must be"),
        (_low(status="superseded"), "superseded_by"),
        (_low(id="ADR-099"), "id does not match"),
    ],
)
def test_each_rule_rejects_its_violation(header: dict[str, object], expected: str) -> None:
    found = problems(LOW_NAME if header["importance"] != "high" else HIGH_NAME, header)
    assert any(expected in p for p in found), found


@pytest.mark.parametrize("criterion", sorted(CRITERIA))
def test_every_criterion_makes_a_decision_high(criterion: str) -> None:
    assert any("must be high" in p for p in problems(LOW_NAME, _low(criteria=[criterion])))
    header = _high(criteria=[criterion])
    assert problems(HIGH_NAME, header) == []


def test_red_line_controls_are_high_even_when_they_tighten() -> None:
    """Choosing which identifiers to mask is a coverage decision: a gap is a leak."""
    assert "red_line_control" in CRITERIA
    assert "Tightening counts too" in CRITERIA["red_line_control"]


def test_missing_fields_are_named() -> None:
    header = _low()
    del header["revisit_when"]
    assert problems(LOW_NAME, header) == ["missing fields: revisit_when"]


def test_file_name_must_carry_id_and_slug() -> None:
    assert any("file name" in p for p in problems("ADR-30.md", _low()))


def test_human_low_decision_needs_no_review_flag() -> None:
    header = _low(decided_by="human")
    del header["reviewed"]
    assert problems(LOW_NAME, header) == []


@pytest.mark.parametrize(
    "text",
    ["no header\n", "---\nid: ADR-030\n", "---\n- a\n- b\n---\n", "---\nid: [\n---\n"],
)
def test_unreadable_headers_are_rejected(text: str) -> None:
    with pytest.raises(HeaderError):
        parse_header(text)


def test_header_is_read_from_the_file_text() -> None:
    assert parse_header(_file(_low()))["id"] == "ADR-030"


# --- the directory and the generated index -------------------------------------------


def _write_dir(tmp_path: Path, headers: dict[str, dict[str, object]]) -> Path:
    for name, header in headers.items():
        (tmp_path / name).write_text(_file(header), encoding="utf-8")
    records = [Record(name, header) for name, header in headers.items()]
    readme = f"# Decisions\n\n{INDEX_START}\n{render_index(records)}\n{INDEX_END}\n"
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    return tmp_path


def test_consistent_directory_passes(tmp_path: Path) -> None:
    adr_dir = _write_dir(tmp_path, {LOW_NAME: _low(), HIGH_NAME: _high()})
    assert check(adr_dir) == []


def test_stale_index_fails(tmp_path: Path) -> None:
    adr_dir = _write_dir(tmp_path, {LOW_NAME: _low()})
    (adr_dir / HIGH_NAME).write_text(_file(_high()), encoding="utf-8")
    assert any("out of date" in p for p in check(adr_dir))


def test_duplicate_ids_fail(tmp_path: Path) -> None:
    adr_dir = _write_dir(tmp_path, {LOW_NAME: _low(), "ADR-030-other-name.md": _low(title="Other")})
    assert any("already used" in p for p in check(adr_dir))


def test_index_without_markers_fails() -> None:
    assert index_problem("# Decisions\n", []) is not None


def test_index_marks_unreviewed_agent_decisions() -> None:
    index = render_index([Record(LOW_NAME, _low())])
    assert "ai (not yet reviewed)" in index


def test_review_lists_only_unreviewed_agent_decisions() -> None:
    records = [
        Record(LOW_NAME, _low()),
        Record("ADR-032-seen.md", _low(id="ADR-032", reviewed=True)),
        Record(HIGH_NAME, _high()),
    ]
    assert [r.file_name for r in unreviewed(records)] == [LOW_NAME]


# --- approval lines over commits -----------------------------------------------------


def _change(
    message: str,
    before: dict[str, dict[str, object]],
    after: dict[str, dict[str, object]],
) -> Change:
    return Change("e" * 40, message, before, after)


def test_accepting_a_high_decision_without_approval_fails() -> None:
    change = _change("Pick provider\n", {}, {"ADR-031": _high()})
    assert len(range_violations([change])) == 1


def test_accepting_a_high_decision_with_approval_passes() -> None:
    change = _change("Pick provider\n\nDecision-Approved: ADR-031\n", {}, {"ADR-031": _high()})
    assert range_violations([change]) == []


def test_approval_for_another_decision_does_not_count() -> None:
    change = _change("Pick\n\nDecision-Approved: ADR-099\n", {}, {"ADR-031": _high()})
    assert len(range_violations([change])) == 1


def test_approval_line_must_start_a_line() -> None:
    change = _change("Pick (see Decision-Approved: ADR-031)\n", {}, {"ADR-031": _high()})
    assert len(range_violations([change])) == 1


def test_editing_an_accepted_high_decision_needs_approval() -> None:
    change = _change("Reword\n", {"ADR-031": _high()}, {"ADR-031": _high(title="Other")})
    assert len(range_violations([change])) == 1


def test_removing_an_accepted_high_decision_needs_approval() -> None:
    change = _change("Drop\n", {"ADR-031": _high()}, {})
    assert len(range_violations([change])) == 1


def test_lowering_a_decision_needs_approval() -> None:
    proposed = _high(decided_by="ai", status="proposed")
    lowered = _low(id="ADR-031")
    change = _change("Lower\n", {"ADR-031": proposed}, {"ADR-031": lowered})
    assert len(range_violations([change])) == 1


def test_agent_decision_needs_no_approval() -> None:
    change = _change("Pick queue\n", {}, {"ADR-030": _low()})
    assert range_violations([change]) == []


def test_raising_a_proposal_needs_no_approval() -> None:
    raised = _high(decided_by="ai", status="proposed")
    change = _change("Raise\n", {"ADR-031": _low(id="ADR-031")}, {"ADR-031": raised})
    assert range_violations([change]) == []


def test_records_accepted_before_the_check_may_be_created_once() -> None:
    created = _change("Move ADRs to files\n", {}, {"ADR-009": _high(id="ADR-009")})
    edited = _change("Edit\n", {"ADR-009": _high(id="ADR-009")}, {"ADR-009": _high(id="ADR-009")})
    assert range_violations([created]) == []
    assert len(range_violations([edited])) == 1


def _git(cwd: Path, *args: str) -> str:
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args]
    result = subprocess.run(  # noqa: S603  # nosec B603 B607
        command, cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout


def test_changes_are_read_from_git_history(tmp_path: Path) -> None:
    adr_dir = tmp_path / "docs" / "adr"
    adr_dir.mkdir(parents=True)
    _git(tmp_path, "init", "-q")
    (adr_dir / HIGH_NAME).write_text(_file(_high(status="proposed")), encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "Propose provider")
    (adr_dir / HIGH_NAME).write_text(_file(_high()), encoding="utf-8")
    _git(tmp_path, "commit", "-q", "-am", "Accept provider without approval")

    changes = changes_in_range("HEAD~1..HEAD", cwd=tmp_path)

    assert [sorted(c.after) for c in changes] == [["ADR-031"]]
    assert changes[0].before["ADR-031"]["status"] == "proposed"
    assert len(range_violations(changes)) == 1
