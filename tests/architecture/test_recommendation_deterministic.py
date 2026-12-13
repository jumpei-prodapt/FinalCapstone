"""RECOMMEND-DETERMINISTIC-NO-LLM: the recommendation and the reserve are computed by
fixed rules, never by a model (PLAN.md 2.2 and 2.3, ADR-060).

The code that computes them, `app/recommendation` and `app/reserve` (each a module or a
package), must not import the LLM gateway or anything that reaches a model or the
embedder: the stage runners read the claim and call the model, so the rules read the
stored results instead. Relative imports are resolved before checking. The dynamic half
(no model call, the same answer twice, an answer while the model is down) is in
tests/acceptance/test_recommendation.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
UNITS = ("recommendation", "reserve")
# Modules that reach a model or the embedder (directly or through the gateway).
MODEL_PATHS = (
    "app.llm",
    "app.vectors",
    "app.search",
    "app.extraction",
    "app.coverage",
    "app.damage",
    "app.imaging",
)
SDKS = ("openai", "anthropic", "sentence_transformers", "fastembed")


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imports(source: str, module: str, is_package: bool = False) -> set[str]:
    """Every module a source imports, relative imports resolved against `module`."""
    package = module.split(".") if is_package else module.split(".")[:-1]
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - (node.level - 1)] if node.level else []
            prefix = ".".join([*base, *([node.module] if node.module else [])])
            if prefix:
                found.add(prefix)
            found.update(f"{prefix}.{alias.name}".strip(".") for alias in node.names)
    return found


def reaches_a_model(name: str) -> bool:
    return any(name == p or name.startswith(p + ".") for p in (*MODEL_PATHS, *SDKS))


def _sources(unit: str) -> list[Path]:
    module, package = ROOT / "app" / f"{unit}.py", ROOT / "app" / unit
    return [module] if module.is_file() else sorted(package.rglob("*.py"))


@pytest.mark.req("RECOMMEND-DETERMINISTIC-NO-LLM")
@pytest.mark.parametrize("unit", UNITS)
def test_the_rules_import_nothing_that_reaches_a_model(unit: str) -> None:
    sources = _sources(unit)
    assert sources, (
        f"app/{unit}.py (or the package app/{unit}/) is missing. The recommendation and the "
        "reserve live there (ADR-060), so this check can prove they reach no model."
    )
    found = sorted(
        f"{path.relative_to(ROOT)}: {name}"
        for path in sources
        for name in imports(path.read_text("utf-8"), _module_name(path), path.name == "__init__.py")
        if reaches_a_model(name)
    )
    assert not found, (
        f"app/{unit} imports what reaches a model: {found}. Fix: read stored stage results "
        "from the database (app.models and the stage tables); never call the gateway, "
        "search or a stage runner."
    )


@pytest.mark.parametrize(
    ("source", "caught"),
    [
        ("from app import coverage", True),
        ("from . import coverage", True),
        ("from .llm.gateway import LLMGateway", True),
        ("import app.vectors as v", True),
        ("from app.damage import run", True),
        ("import openai", True),
        ("from app import models, audit", False),
        ("from .models import Claim", False),
        ("from app.fraud.models import FraudSignal", False),
    ],
)
def test_the_import_check_resolves_what_it_reads(source: str, caught: bool) -> None:
    """The check itself: relative and aliased imports are seen, harmless ones pass."""
    found = {name for name in imports(source, "app.recommendation") if reaches_a_model(name)}
    assert bool(found) is caught, (source, found)
