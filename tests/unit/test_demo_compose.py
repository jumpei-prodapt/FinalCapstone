"""The graders' Docker Compose demo (ADR-153): the key reaches the api service only, ports
bind to 127.0.0.1 only, and nothing secret can be copied into the image.

These read the files; they do not run Docker (docker-compose.demo.yml was run by hand,
evidence/zip-dry-run.md).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEMO_COMPOSE = ROOT / "docker-compose.demo.yml"
DOCKERIGNORE = ROOT / ".dockerignore"
DOCKERFILE = ROOT / "Dockerfile"
SERVICES = {"seed", "api", "web"}  # no workbench since ADR-169


def _services() -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(DEMO_COMPOSE.read_text("utf-8"))
    services: dict[str, dict[str, Any]] = data["services"]
    return services


def _env_names(service: dict[str, Any]) -> set[str]:
    environment = service.get("environment") or {}
    if isinstance(environment, list):
        return {entry.partition("=")[0] for entry in environment}
    return set(environment)


def test_the_demo_has_the_three_services() -> None:
    assert set(_services()) == SERVICES


def test_the_model_key_goes_to_the_api_only() -> None:
    services = _services()
    for name, service in services.items():
        # No env_file anywhere: a whole .env would also carry DATABASE_URL and the keys.
        assert "env_file" not in service, name
        openai = {n for n in _env_names(service) if n.startswith("OPENAI_")}
        if name == "api":
            # The key alone: an empty OPENAI_BASE_URL would become the SDK's base URL.
            assert openai == {"OPENAI_API_KEY"}
        else:
            assert not openai, name
    text = DEMO_COMPOSE.read_text("utf-8")
    # The key is only ever interpolated at run time, never written as a value.
    assert re.findall(r"OPENAI_API_KEY: (.*)", text) == ["${OPENAI_API_KEY:-}"]


def test_ports_bind_to_localhost_only() -> None:
    published = 0
    for name, service in _services().items():
        for entry in service.get("ports", []):
            assert isinstance(entry, str), name
            assert entry.startswith("127.0.0.1:"), (name, entry)
            published += 1
    assert published == 2  # api and web; the seed publishes nothing


def test_dockerignore_keeps_secrets_and_local_data_out() -> None:
    lines = {
        line.strip()
        for line in DOCKERIGNORE.read_text("utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    for pattern in (".env", ".env.*", "data/", "research/", ".git", ".venv"):
        assert pattern in lines, pattern


def test_the_image_is_pinned_and_runs_as_a_non_root_user() -> None:
    text = DOCKERFILE.read_text("utf-8")
    for image in re.findall(r"^ARG \w+_IMAGE=(\S+)$", text, flags=re.MULTILINE):
        assert re.search(r":[\w.-]*\d[\w.-]*@sha256:[0-9a-f]{64}$", image), image
    users = re.findall(r"^USER (\S+)$", text, flags=re.MULTILINE)
    assert users and users[-1] not in {"root", "0"}
    assert "COPY .env" not in text
