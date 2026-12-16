"""The threat model's references point at things that exist (docs/threat-model.md).

The document names controls and tests as `path::name` (a function, a class, a
`Class.method`, or a module-level constant) and links other documents by relative path. A
reference that names a missing file or a missing function would let the document claim a
control or a test that is not there, so each one is checked here.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "threat-model.md"

# `path/to/file.py::name` or `path/to/file.py::Class.method`, inside backticks.
REFERENCE = re.compile(r"`([A-Za-z0-9_./-]+\.py)::([A-Za-z_][A-Za-z0-9_.]*)`")
# A markdown link [text](target); targets with a scheme or only an anchor are not files.
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
# A repository path in backticks without `::`, such as `app/intake/linking.py`.
BARE_PATH = re.compile(r"`((?:app|tests|ui|harness|scripts|eval|docs)/[A-Za-z0-9_./-]+)`")


def _names(tree: ast.Module) -> set[str]:
    """Every function, class, `Class.method` and module-level assigned name in a module."""
    found: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            found.add(node.name)
        elif isinstance(node, ast.ClassDef):
            found.add(node.name)
            for item in node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    found.add(f"{node.name}.{item.name}")
        elif isinstance(node, ast.Assign):
            found.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            found.add(node.target.id)
    return found


def missing_references(text: str, root: Path) -> list[str]:
    """`path::name` references whose file or name does not exist."""
    problems: list[str] = []
    cache: dict[Path, set[str]] = {}
    for path, name in REFERENCE.findall(text):
        file = root / path
        if not file.is_file():
            problems.append(f"{path}::{name} (no such file)")
            continue
        if file not in cache:
            cache[file] = _names(ast.parse(file.read_text("utf-8")))
        if name not in cache[file]:
            problems.append(f"{path}::{name} (no such name)")
    return problems


def missing_links(text: str, doc: Path, root: Path) -> list[str]:
    """Relative markdown links and bare repository paths that point at nothing."""
    problems: list[str] = []
    for target in LINK.findall(text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        path = target.split("#", 1)[0]
        if not (doc.parent / path).exists():
            problems.append(f"link {target}")
    for path in BARE_PATH.findall(text):
        if not (root / path).exists():
            problems.append(f"path {path}")
    return problems


def test_every_reference_in_the_threat_model_exists() -> None:
    text = DOC.read_text("utf-8")
    assert missing_references(text, ROOT) == []


def test_every_relative_link_in_the_threat_model_exists() -> None:
    text = DOC.read_text("utf-8")
    assert missing_links(text, DOC, ROOT) == []


def test_the_threat_model_cites_tests_and_controls() -> None:
    """A positive control on the parser: the document is read, not silently empty."""
    references = REFERENCE.findall(DOC.read_text("utf-8"))
    tests = {path for path, _ in references if path.startswith("tests/")}
    controls = {path for path, _ in references if path.startswith("app/")}
    assert len(references) >= 150
    assert len(tests) >= 30
    assert len(controls) >= 25


def test_a_missing_file_or_name_is_reported(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text(
        "LIMIT = 5\n\ndef here():\n    pass\n\nclass Box:\n    def open(self):\n        pass\n",
        "utf-8",
    )
    text = (
        "`mod.py::here` `mod.py::Box.open` `mod.py::LIMIT` `mod.py::Box` "
        "`mod.py::gone` `mod.py::Box.shut` `nope.py::here`"
    )
    assert missing_references(text, tmp_path) == [
        "mod.py::gone (no such name)",
        "mod.py::Box.shut (no such name)",
        "nope.py::here (no such file)",
    ]


def test_a_broken_relative_link_is_reported(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "here.md").write_text("x", "utf-8")
    doc = tmp_path / "docs" / "doc.md"
    text = (
        "[ok](here.md#part) [web](https://example.org/x) [anchor](#top) "
        "[bad](gone.md) `docs/here.md` `app/gone.py`"
    )
    assert missing_links(text, doc, tmp_path) == ["link gone.md", "path app/gone.py"]
