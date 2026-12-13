"""RECOMMEND-DETERMINISTIC-NO-LLM: the recommendation and the reserve are computed by
fixed rules, never by a model (PLAN.md 2.2 and 2.3, ADR-060).

The modules that compute them, app/recommendation.py and app/reserve.py, must not import
the LLM gateway or anything that reaches a model or the embedder. The dynamic half (no
model call, the same answer twice, an answer while the model is down) is in
tests/acceptance/test_recommendation.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULES = ("app/recommendation.py", "app/reserve.py")
# Modules that reach a model or the embedder (directly or through the gateway).
MODEL_PATHS = ("app.llm", "app.vectors", "app.search", "app.extraction", "app.coverage")
SDKS = ("openai", "anthropic", "sentence_transformers", "fastembed")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text("utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def _reaches_a_model(name: str) -> bool:
    return any(name == p or name.startswith(p + ".") for p in (*MODEL_PATHS, *SDKS))


@pytest.mark.req("RECOMMEND-DETERMINISTIC-NO-LLM")
@pytest.mark.parametrize("module", MODULES)
def test_the_rules_import_nothing_that_reaches_a_model(module: str) -> None:
    path = ROOT / module
    assert path.is_file(), (
        f"{module} is missing. The recommendation and the reserve live in app/recommendation.py "
        "and app/reserve.py (ADR-060), so this check can prove they reach no model."
    )
    found = sorted(name for name in _imports(path) if _reaches_a_model(name))
    assert not found, (
        f"{module} imports {found}. Fix: read stored stage results from the database "
        "(app.models and the stage tables); never call the gateway, search or a stage runner."
    )
