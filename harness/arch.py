"""Static checks on product code, used by tests/architecture and the harness self-tests."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

LLM_SDKS = ("openai", "anthropic", "google.generativeai", "google.genai")
LOG_METHODS = {"debug", "info", "warning", "warn", "error", "critical", "log"}


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def _python_files(root: Path) -> Iterator[Path]:
    yield from sorted(p for p in root.rglob("*.py") if ".venv" not in p.parts)


def _parse(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def forbidden_llm_imports(root: Path, gateway: Path) -> list[Violation]:
    """Imports of an LLM SDK anywhere except the gateway module."""
    found: list[Violation] = []
    for path in _python_files(root):
        if path.resolve() == gateway.resolve():
            continue
        for node in ast.walk(_parse(path)):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            else:
                continue
            for name in names:
                if any(name == sdk or name.startswith(sdk + ".") for sdk in LLM_SDKS):
                    found.append(Violation(str(path), node.lineno, f"imports {name}"))
    return found


def _looks_like_logger(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return "log" in node.id.lower()
    if isinstance(node, ast.Attribute):
        return "log" in node.attr.lower()
    if isinstance(node, ast.Call):  # logging.getLogger(__name__).info(...)
        func = node.func
        return isinstance(func, ast.Attribute) and func.attr == "getLogger"
    return False


def unsafe_log_calls(root: Path) -> list[Violation]:
    """Logger calls that could carry data into logs.

    Allowed: logger.info("constant.event.name") with no other arguments. Data goes through
    app.observability.log_event, which keeps only allow-listed fields. Tracebacks are
    forbidden (logger.exception, exc_info=...) because exception text can contain values,
    for example a database error that quotes the conflicting row.
    """
    found: list[Violation] = []
    for path in _python_files(root):
        for node in ast.walk(_parse(path)):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            method = node.func.attr
            if not _looks_like_logger(node.func.value):
                continue
            if method == "exception":
                found.append(Violation(str(path), node.lineno, "logger.exception logs a traceback"))
                continue
            if method not in LOG_METHODS:
                continue
            args = node.args[1:] if method == "log" else node.args
            message_ok = (
                len(args) == 1
                and isinstance(args[0], ast.Constant)
                and isinstance(args[0].value, str)
            )
            if not message_ok or node.keywords:
                found.append(
                    Violation(str(path), node.lineno, f"logger.{method} with non-constant data")
                )
    return found
