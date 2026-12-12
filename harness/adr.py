"""Decision records (ADRs): which decisions the agent may take and which need a human.

Each decision is one file, docs/adr/ADR-NNN-<slug>.md, that starts with a YAML header
(docs/adr/TEMPLATE.md). Importance follows from the fixed criteria below. They live here
because this file is a protected path: the agent that applies them cannot redefine them.
If any criterion applies, the decision is high. The agent may also choose high when it
is unsure, and it never lowers a decision.

High decisions are taken by a human. An accepted high decision says where the human
approved it (approved_in), and the commit that accepts, changes or removes it carries a
line 'Decision-Approved: ADR-NNN'. Lowering a decision from high to low needs the same
line. Low decisions may be taken by the agent (decided_by: ai); they stay reviewed: false
until a human has skimmed them.

Usage:
  python -m harness.adr --check              validate every ADR and the generated index
  python -m harness.adr --write-index        regenerate the index in docs/adr/README.md
  python -m harness.adr --review             list agent decisions a human has not skimmed
  python -m harness.adr --range BASE..HEAD   check approval lines over a commit range
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess  # nosec B404 - runs fixed git commands only
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

ADR_DIR = Path("docs/adr")
FILE_NAME = re.compile(r"^(ADR-\d{3})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
APPROVAL = re.compile(r"^Decision-Approved:[ \t]*(ADR-\d{3})\b", re.MULTILINE)

CRITERIA: Mapping[str, str] = {
    "red_line_control": (
        "decides what a red-line control covers or how it behaves when it fails: which "
        "sensitive data is detected, masked or blocked, which checks run before a payout, "
        "failing open or closed. Tightening counts too: a gap in coverage is how leaks happen"
    ),
    "external_commitment": (
        "commits to a vendor, provider, region, licence, legal or regulatory reading, "
        "or a recurring cost"
    ),
    "hard_to_reverse": (
        "persisted data that cannot be regenerated, a deletion, or anything else that is "
        "costly to undo within the project"
    ),
    "spec_change": "changes acceptance criteria, thresholds or protected paths",
    "presented_claim": (
        "a number or claim shown at the evaluation, such as the business case or a metric "
        "definition"
    ),
    "narrows_high_decision": "removes options from an open high-importance decision",
}
REQUIRED = (
    "id",
    "title",
    "importance",
    "criteria",
    "decided_by",
    "status",
    "date",
    "sources",
    "revisit_when",
)
IMPORTANCE = ("high", "low")
DECIDERS = ("human", "ai")
STATUSES = ("proposed", "accepted", "superseded")

# Accepted before this check existed; each file's approved_in says where the human
# approved it. Creating these files needed no approval line; every later change does.
ACCEPTED_BEFORE_CHECK = frozenset({"ADR-002", "ADR-007", "ADR-008", "ADR-009"})

INDEX_START = "<!-- adr-index:start -->"
INDEX_END = "<!-- adr-index:end -->"

Header = dict[str, object]


class HeaderError(ValueError):
    """The file does not start with a readable YAML header."""


@dataclass(frozen=True)
class Record:
    file_name: str
    header: Header


@dataclass(frozen=True)
class Change:
    """The ADR headers a commit changed, before and after, keyed by ADR id."""

    sha: str
    message: str
    before: Mapping[str, Header]
    after: Mapping[str, Header]


def parse_header(text: str) -> Header:
    if not text.startswith("---\n"):
        raise HeaderError("does not start with a '---' header")
    end = text.find("\n---\n", 3)
    if end == -1:
        raise HeaderError("header is not closed with a '---' line")
    try:
        data = yaml.safe_load(text[4:end])
    except yaml.YAMLError as exc:
        raise HeaderError("header is not valid YAML") from exc
    if not isinstance(data, dict):
        raise HeaderError("header is not a mapping")
    return {str(key): value for key, value in data.items()}


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def problems(file_name: str, header: Mapping[str, object]) -> list[str]:
    """Everything wrong with one ADR header, as short sentences."""
    found: list[str] = []
    match = FILE_NAME.match(file_name)
    if match is None:
        found.append("file name must be ADR-NNN-short-slug.md")
    missing = [key for key in REQUIRED if key not in header]
    if missing:
        found.append("missing fields: " + ", ".join(missing))
        return found
    if match is not None and header["id"] != match.group(1):
        found.append("id does not match the file name")

    importance, decided_by, status = header["importance"], header["decided_by"], header["status"]
    if importance not in IMPORTANCE:
        found.append("importance must be one of: " + ", ".join(IMPORTANCE))
    if decided_by not in DECIDERS:
        found.append("decided_by must be one of: " + ", ".join(DECIDERS))
    if status not in STATUSES:
        found.append("status must be one of: " + ", ".join(STATUSES))
    if not _text(header["title"]):
        found.append("title is empty")
    if not _text(header["revisit_when"]):
        found.append("revisit_when is empty")
    date = header["date"]
    if not isinstance(date, dt.date) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date)):
        found.append("date must be YYYY-MM-DD")

    criteria = header["criteria"]
    if not isinstance(criteria, list) or not all(
        isinstance(item, str) and item in CRITERIA for item in criteria
    ):
        found.append("criteria must be a list drawn from: " + ", ".join(CRITERIA))
    elif criteria and importance != "high":
        found.append("a criterion applies, so importance must be high")

    sources = header["sources"]
    if not isinstance(sources, list) or not sources or not all(_text(s) for s in sources):
        found.append("sources must list at least one link or re-runnable command")

    if importance == "high" and status == "accepted":
        if decided_by != "human":
            found.append("a high-importance decision is accepted only by a human")
        if not _text(header.get("approved_in")):
            found.append("approved_in must say where the human approved it")
    if decided_by == "ai" and importance == "low" and not isinstance(header.get("reviewed"), bool):
        found.append("an agent decision needs reviewed: true or false")
    if status == "superseded" and not _text(header.get("superseded_by")):
        found.append("superseded_by is missing")
    return found


def load(adr_dir: Path) -> tuple[list[Record], list[str]]:
    records: list[Record] = []
    errors: list[str] = []
    for path in sorted(adr_dir.glob("ADR-*.md")):
        try:
            header = parse_header(path.read_text(encoding="utf-8"))
        except HeaderError as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        records.append(Record(path.name, header))
    return records, errors


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_index(records: Iterable[Record]) -> str:
    rows = [
        "| Id | Decision | Importance | Decided by | Status |",
        "|---|---|---|---|---|",
    ]
    for record in sorted(records, key=lambda r: str(r.header.get("id"))):
        header = record.header
        decider = _cell(header.get("decided_by"))
        if header.get("decided_by") == "ai" and header.get("reviewed") is False:
            decider += " (not yet reviewed)"
        rows.append(
            f"| [{_cell(header.get('id'))}]({record.file_name}) | {_cell(header.get('title'))} "
            f"| {_cell(header.get('importance'))} | {decider} | {_cell(header.get('status'))} |"
        )
    return "\n".join(rows)


def _split_index(text: str) -> tuple[str, str, str] | None:
    start, end = text.find(INDEX_START), text.find(INDEX_END)
    if start == -1 or end == -1 or end < start:
        return None
    head = text[: start + len(INDEX_START)]
    return head, text[len(head) : end], text[end:]


def index_problem(readme: str, records: Iterable[Record]) -> str | None:
    parts = _split_index(readme)
    if parts is None:
        return f"README.md: the markers {INDEX_START} and {INDEX_END} are missing"
    if parts[1].strip() != render_index(records):
        return "README.md: the index is out of date (run make adr-index)"
    return None


def check(adr_dir: Path) -> list[str]:
    records, found = load(adr_dir)
    seen: dict[str, str] = {}
    for record in records:
        found += [f"{record.file_name}: {p}" for p in problems(record.file_name, record.header)]
        adr_id = str(record.header.get("id"))
        if adr_id in seen:
            found.append(f"{record.file_name}: id {adr_id} is already used by {seen[adr_id]}")
        else:
            seen[adr_id] = record.file_name
    readme = adr_dir / "README.md"
    problem = index_problem(readme.read_text(encoding="utf-8") if readme.exists() else "", records)
    if problem:
        found.append(problem)
    return found


def write_index(adr_dir: Path) -> None:
    readme = adr_dir / "README.md"
    parts = _split_index(readme.read_text(encoding="utf-8"))
    if parts is None:
        raise SystemExit(f"{readme}: add the markers {INDEX_START} and {INDEX_END} first")
    records, _ = load(adr_dir)
    readme.write_text(f"{parts[0]}\n{render_index(records)}\n{parts[2]}", encoding="utf-8")


def unreviewed(records: Iterable[Record]) -> list[Record]:
    return [
        r
        for r in records
        if r.header.get("decided_by") == "ai" and r.header.get("reviewed") is False
    ]


def _accepted_high(header: Mapping[str, object] | None) -> bool:
    return (
        header is not None
        and header.get("importance") == "high"
        and header.get("status") == "accepted"
    )


def range_violations(changes: Iterable[Change]) -> list[str]:
    """Commits that change a human's decision without the human's approval line."""
    found: list[str] = []
    for change in changes:
        approved = set(APPROVAL.findall(change.message))
        for adr_id in sorted(set(change.before) | set(change.after)):
            old, new = change.before.get(adr_id), change.after.get(adr_id)
            if old is None and adr_id in ACCEPTED_BEFORE_CHECK:
                continue
            reason = ""
            if _accepted_high(old) or _accepted_high(new):
                reason = "changes an accepted high-importance decision"
            elif (
                old is not None
                and old.get("importance") == "high"
                and new is not None
                and new.get("importance") == "low"
            ):
                reason = "lowers a decision from high to low"
            if reason and adr_id not in approved:
                found.append(
                    f"{change.sha[:10]} {reason} ({adr_id}) "
                    f"without a 'Decision-Approved: {adr_id}' line"
                )
    return found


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


def _header_at(rev: str, path: str, cwd: Path | None) -> Header:
    try:
        return parse_header(_git("show", f"{rev}:{path}", cwd=cwd))
    except HeaderError:
        return {}


def changes_in_range(rev_range: str, cwd: Path | None = None) -> list[Change]:
    changes: list[Change] = []
    for sha in _git("rev-list", "--reverse", rev_range, cwd=cwd).split():
        message = _git("log", "-1", "--format=%B", sha, cwd=cwd)
        parents = _git("rev-list", "--parents", "-n", "1", sha, cwd=cwd).split()[1:]
        listing = _git(
            "diff-tree",
            "--no-commit-id",
            "--name-status",
            "--no-renames",
            "-r",
            "--root",
            sha,
            "--",
            ADR_DIR.as_posix(),
            cwd=cwd,
        )
        before: dict[str, Header] = {}
        after: dict[str, Header] = {}
        for line in listing.splitlines():
            status, _, path = line.partition("\t")
            match = FILE_NAME.match(Path(path).name)
            if match is None or Path(path).parent != ADR_DIR:
                continue
            adr_id = match.group(1)
            if status != "D":
                after[adr_id] = _header_at(sha, path, cwd)
            if status != "A" and parents:
                before[adr_id] = _header_at(parents[0], path, cwd)
        changes.append(Change(sha, message, before, after))
    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="validate the ADRs and the index")
    mode.add_argument("--write-index", action="store_true", help="regenerate the index")
    mode.add_argument("--review", action="store_true", help="list unreviewed agent decisions")
    mode.add_argument("--range", metavar="BASE..HEAD", help="check approval lines")
    args = parser.parse_args(argv)

    if args.range:
        violations = range_violations(changes_in_range(args.range))
        for line in violations:
            print(f"decisions: {line}")
        if violations:
            print(
                "decisions: FAIL. A high-importance decision is the human's. Add the line "
                "only after the human approved that decision in chat."
            )
            return 1
        print("decisions: OK (approval lines)")
        return 0

    if args.write_index:
        write_index(ADR_DIR)
        print(f"decisions: index written to {ADR_DIR / 'README.md'}")
        return 0

    records, _ = load(ADR_DIR)
    if args.review:
        pending = unreviewed(records)
        for record in pending:
            print(f"{record.header.get('id')}  {record.header.get('title')}  ({record.file_name})")
        print(f"decisions: {len(pending)} agent decision(s) waiting for a human to skim")
        return 0

    found = check(ADR_DIR)
    for line in found:
        print(f"decisions: {line}")
    if found:
        print("decisions: FAIL (see AGENTS.md, Decisions)")
        return 1
    high = sum(1 for r in records if r.header.get("importance") == "high")
    print(
        f"decisions: OK ({len(records)} records: {high} high, {len(records) - high} low; "
        f"{len(unreviewed(records))} agent decision(s) not yet reviewed)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
