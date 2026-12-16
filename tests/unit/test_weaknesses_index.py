"""The index of docs/weaknesses.md lists every entry once, with a status a reader can trust.

The entries are the record as written at the time; the index says what is true today. An
entry without an index line, or an index line for an entry that does not exist, would let
the two drift apart unseen.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "weaknesses.md"

STATUSES = {"open", "partly", "fixed", "accepted"}
AREAS = {"red line", "NFR", "demo", "docs"}
ROW = re.compile(r"^\| (W\d+) \|(.*)$")


def _section(text: str, title: str) -> str:
    """The text from the heading `## title` up to the next `## ` heading."""
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert match, f"no section '## {title}'"
    return match.group(1)


def _rows(section: str) -> list[tuple[str, list[str]]]:
    """Each table row that starts with a W id, as (id, the remaining cells)."""
    rows = []
    for line in section.splitlines():
        match = ROW.match(line)
        if match:
            cells = [cell.strip() for cell in match.group(2).rstrip("|").split("|")]
            rows.append((match.group(1), cells))
    return rows


def index_problems(text: str) -> list[str]:
    """Every way the index and the entries disagree."""
    entries = [w for w, _ in _rows(_section(text, "Entries"))]
    index = _rows(_section(text, "Index"))
    listed = [w for w, _ in index]
    problems = [
        f"entry {w} appears more than once" for w in sorted(set(entries)) if entries.count(w) > 1
    ]
    for w in sorted(set(entries)):
        if listed.count(w) != 1:
            problems.append(f"entry {w} has {listed.count(w)} index lines")
    problems += [f"index line {w} has no entry" for w in sorted(set(listed) - set(entries))]
    for w, cells in index:
        if len(cells) != 4:
            problems.append(f"index line {w} has {len(cells)} cells after the id, not 4")
            continue
        _theme, area, status, _fixed_by = cells
        if area not in AREAS:
            problems.append(f"index line {w} has area {area!r}")
        if status not in STATUSES:
            problems.append(f"index line {w} has status {status!r}")
    return problems


def test_every_entry_has_exactly_one_index_line_with_an_allowed_status() -> None:
    assert index_problems(DOC.read_text("utf-8")) == []


def test_the_top_weaknesses_name_existing_entries() -> None:
    text = DOC.read_text("utf-8")
    entries = {w for w, _ in _rows(_section(text, "Entries"))}
    top = _section(text, "Top weaknesses for Q&A")
    named = set(re.findall(r"^\| (W\d+(?:, W\d+)*) \|", top, re.M))
    ids = {w for group in named for w in group.split(", ")}
    assert 10 <= len(named) <= 15
    assert ids - entries == set()


def test_the_index_is_read_not_silently_empty() -> None:
    """A positive control on the parser."""
    text = DOC.read_text("utf-8")
    assert len(_rows(_section(text, "Entries"))) >= 200
    assert len(_rows(_section(text, "Index"))) >= 200


def test_a_missing_duplicate_or_bad_index_line_is_reported() -> None:
    text = "\n".join(
        [
            "## Index",
            "| W | Theme | Area | Status | Fixed by |",
            "| W1 | a | red line | open | — |",
            "| W1 | a | red line | open | — |",
            "| W3 | c | elsewhere | done | — |",
            "| W9 | z | docs | fixed | — |",
            "## Entries",
            "| W1 | text | impact | plan |",
            "| W2 | text | impact | plan |",
            "| W3 | text | impact | plan |",
            "| W3 | again | impact | plan |",
            "",
        ]
    )
    assert index_problems(text) == [
        "entry W3 appears more than once",
        "entry W1 has 2 index lines",
        "entry W2 has 0 index lines",
        "index line W9 has no entry",
        "index line W3 has area 'elsewhere'",
        "index line W3 has status 'done'",
    ]
