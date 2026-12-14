"""Run the API for the demo: `uv run python -m scripts.demo.serve` (127.0.0.1:8000).

Reads data/demo/demo.env (run scripts.demo.seed first). OPENAI_API_KEY is taken from the
shell if the owner set it; without it every model stage is held (`llm_unavailable`).
"""

from __future__ import annotations

import argparse

import uvicorn
from fastapi import FastAPI

from scripts.demo.env import load_env


def app_factory() -> FastAPI:
    from app.config import Settings
    from app.main import create_app

    load_env()
    return create_app(Settings.from_env())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(app_factory, factory=True, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
