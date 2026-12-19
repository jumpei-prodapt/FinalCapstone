"""Copies of a seeded demo state, so tests that change one never seed it again."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DemoTemplate:
    """A default demo seed (`scripts.demo.seed.seed(directory)`) and what it filed.
    Never changed in place: tests work on `copy_demo_state` copies."""

    directory: Path
    filed: dict[str, str]


def copy_demo_state(template: Path, copy: Path) -> Path:
    """Copy a seeded demo state directory; its env file then names the copy's database."""
    copy = copy.resolve()
    shutil.copytree(template, copy)
    env = copy / "demo.env"
    env.write_text(env.read_text("utf-8").replace(str(template.resolve()), str(copy)), "utf-8")
    return copy
