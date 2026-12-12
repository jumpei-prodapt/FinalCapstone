"""The local embedding model (ADR-004, ADR-039): bge-small-en-v1.5 through fastembed (ONNX).

It runs in-process, so tokenised text never leaves for an embedding provider. The model is
loaded on the first call, not when the app starts: tests replace this object with a fake
and never load it. Only the gateway calls it (app/llm/gateway.py checks the inputs first).
The first load downloads the model files (about 67 MB) into `FASTEMBED_CACHE_PATH`, or
fastembed's default cache when that is not set.
"""

from __future__ import annotations

import os
import threading
from typing import Any

MODEL_NAME = "BAAI/bge-small-en-v1.5"
MODEL_VERSION = "fastembed:BAAI/bge-small-en-v1.5"  # stored beside each vector (ADR-004)
DIMENSIONS = 384


class LocalEmbedder:
    """The embedder on app.state by default. Thread-safe lazy load."""

    def __init__(self, model_name: str = MODEL_NAME) -> None:
        self.model_name = model_name
        self._model: Any = None
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return f"LocalEmbedder({self.model_name!r}, loaded={self._model is not None})"

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def _get_model(self) -> Any:
        with self._lock:
            if self._model is None:
                # No usage telemetry from the libraries (ADR-039): set before they load.
                os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
                import onnxruntime  # type: ignore[import-untyped]

                onnxruntime.disable_telemetry_events()
                from fastembed import TextEmbedding

                cache = os.environ.get("FASTEMBED_CACHE_PATH") or None
                self._model = TextEmbedding(self.model_name, cache_dir=cache)
            return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(x) for x in vector] for vector in self._get_model().embed(texts)]
