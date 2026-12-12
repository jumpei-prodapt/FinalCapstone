"""Positive controls for the architecture checks: each must catch a planted violation."""

from pathlib import Path

import pytest

from harness.arch import forbidden_llm_imports, unsafe_log_calls


def _module(root: Path, name: str, source: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def test_llm_import_outside_gateway_is_caught(tmp_path: Path) -> None:
    gateway = _module(tmp_path, "llm/gateway.py", "import openai\n")
    _module(tmp_path, "coverage.py", "from openai import OpenAI\n")
    _module(tmp_path, "intake.py", "import openai.types\n")
    found = forbidden_llm_imports(tmp_path, gateway)
    assert sorted(Path(v.path).name for v in found) == ["coverage.py", "intake.py"]


def test_gateway_itself_may_import_the_sdk(tmp_path: Path) -> None:
    gateway = _module(tmp_path, "llm/gateway.py", "import openai\n")
    assert forbidden_llm_imports(tmp_path, gateway) == []


@pytest.mark.parametrize(
    "source",
    [
        'logger.info(f"claim {claim}")\n',
        'logger.info("claim %s", claim)\n',
        'logger.warning("x", extra={"name": name})\n',
        'log.error("x", exc_info=True)\n',
        'logger.exception("failed")\n',
        "logging.getLogger(__name__).warning(message)\n",
        'self.logger.log(logging.INFO, "x %s", value)\n',
    ],
)
def test_unsafe_log_calls_are_caught(tmp_path: Path, source: str) -> None:
    _module(tmp_path, "mod.py", source)
    assert len(unsafe_log_calls(tmp_path)) == 1


@pytest.mark.parametrize(
    "source",
    [
        'logger.info("payment.held")\n',
        'self.logger.log(logging.INFO, "queue.drained")\n',
        'warnings.warn("deprecated")\n',
        'result.error("not a logger")\n',
    ],
)
def test_safe_calls_pass(tmp_path: Path, source: str) -> None:
    _module(tmp_path, "mod.py", source)
    assert unsafe_log_calls(tmp_path) == []
