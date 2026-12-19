"""Fixtures for the integration tests. The demo tests share one default demo seed per
session (`demo_template`) and copy it, instead of seeding the same state per module: the
seed runs the batch's model stages, photo redaction included, which takes seconds."""

from __future__ import annotations

import pytest

from scripts.demo import seed as demo_seed
from tests.integration.demo_state import DemoTemplate


@pytest.fixture(scope="session")
def demo_template(tmp_path_factory: pytest.TempPathFactory) -> DemoTemplate:
    directory = tmp_path_factory.mktemp("demo-template")
    filed = demo_seed.seed(directory)
    return DemoTemplate(directory.resolve(), dict(filed))
