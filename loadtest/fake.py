"""A model that only takes time, for rehearsal and CI (PLAN.md section 9). It answers each
stage with the smallest reply that completes it. Its latencies and token counts are
assumptions, so no number it produces is a performance or cost result."""

from __future__ import annotations

import json
import random
import threading
import time
from collections.abc import Callable
from typing import Any

# [assumption] median seconds per call; each call takes 0.7 to 1.6 times this.
LATENCY_SECONDS = {
    "extraction": 2.0,
    "coverage": 4.0,
    "damage": 3.0,
    "summary": 8.0,
    "copilot": 2.0,
}
# [assumption] for the cost estimate: 4 characters a token, one image, and the output.
CHARS_PER_TOKEN = 4
IMAGE_TOKENS = 1500
OUTPUT_TOKENS = {
    "extraction": 500,
    "coverage": 700,
    "damage": 200,
    "summary": 800,
    "copilot": 300,
}

_REPLIES: dict[str, dict[str, Any]] = {
    "extraction": {"facts": []},
    "coverage": {"conditions": []},
    "damage": {"damages": []},
}
_LOOK_UP = {"tool_calls": [{"tool": "claim_history", "args": {}}]}
_ANSWER = {"answer": "Rehearsal answer from the stand-in model.", "citations": []}
_SUMMARY = {"points": [{"pages": [1], "text": "Rehearsal summary point."}]}


class FakeTransport:
    def __init__(
        self,
        on_usage: Callable[..., None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        scale: float = 1.0,
    ) -> None:
        self._on_usage = on_usage
        self._sleep = sleep
        self._scale = scale
        self._rng = random.Random(7)  # noqa: S311  # nosec B311 - jitter only
        self._lock = threading.Lock()

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        with self._lock:
            jitter = self._rng.uniform(0.7, 1.6)
        self._sleep(LATENCY_SECONDS.get(purpose, 2.0) * jitter * self._scale)
        if purpose == "copilot":
            turns = sum(1 for m in messages if m["role"] == "assistant")
            reply = _ANSWER if turns else _LOOK_UP
        elif purpose == "summary":
            reply = _SUMMARY
        else:
            reply = _REPLIES.get(purpose, {})
        if self._on_usage is not None:
            chars = sum(len(m["content"]) for m in messages)
            self._on_usage(
                stage=purpose,
                tokens_in=chars // CHARS_PER_TOKEN + IMAGE_TOKENS * len(images or ()),
                tokens_cached=0,
                tokens_out=OUTPUT_TOKENS.get(purpose, 300),
                retries=0,
            )
        return json.dumps(reply)
