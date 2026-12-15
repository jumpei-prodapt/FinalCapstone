"""The roadmap's relative links point at files that exist, and the docs link to it."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROADMAP = ROOT / "docs" / "roadmap.md"


def test_every_relative_link_in_the_roadmap_resolves() -> None:
    targets = re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", ROADMAP.read_text(encoding="utf-8"))
    local = [t for t in targets if not t.startswith(("http://", "https://"))]
    assert local
    missing = [t for t in local if not (ROADMAP.parent / t).exists()]
    assert missing == []


def test_readme_release_notes_and_scope_matrix_link_the_roadmap() -> None:
    for doc, link in [
        ("README.md", "](docs/roadmap.md)"),
        ("docs/release-notes.md", "](roadmap.md)"),
        ("docs/scope-matrix.md", "](roadmap.md)"),
    ]:
        assert link in (ROOT / doc).read_text(encoding="utf-8"), doc
