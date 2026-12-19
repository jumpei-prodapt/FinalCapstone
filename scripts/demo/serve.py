"""Run the API for the demo: `uv run python -m scripts.demo.serve` (127.0.0.1:8000).

Reads data/demo/demo.env (run scripts.demo.seed first). OPENAI_API_KEY is taken from the
shell if the owner set it (pattern A: every model call is live). Without it (pattern B) the
API answers from the real model's recorded replies where the recording holds the prompt,
each disclosed by an audit row and the `recorded_stages` badge, and holds every other model
call (`llm_unavailable`): scripts/demo/replay_api.py, ADR-179.
"""

from __future__ import annotations

import argparse
import os

import uvicorn
from fastapi import FastAPI

from scripts.demo.env import load_env, paths


def keyless() -> bool:
    return not os.environ.get("OPENAI_API_KEY", "").strip()


def app_factory() -> FastAPI:
    from app.config import Settings
    from app.main import create_app
    from scripts.demo import replay_api

    load_env()
    app = create_app(Settings.from_env())
    if keyless():
        replay_api.install(app, paths().directory)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(app_factory, factory=True, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
