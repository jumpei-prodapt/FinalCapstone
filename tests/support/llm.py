"""Stand-ins for the model and the embedder, installed behind the LLM gateway (ADR-003).

The gateway checks every prompt, response and embedding input, then hands the request to
`app.state.llm_transport` or `app.state.embedder`. tests/conftest.py puts these fakes
there for every test, so no test can reach OpenAI, and what a fake records is exactly
what would have left the system. The fakes import nothing from app/: their methods are
the transport interface the gateway calls.

A test scripts the model per stage (`purpose`): a fixed reply, a function of the request
(to obey an injected instruction or echo a value), or an error (the model is down).
Without a script the model answers that it found nothing.

Images (ADR-046): the `damage` stage sends photos as `images`, a list of JPEG bytes
passed next to the messages. Every call records them (an empty list for text-only
stages), so the image leak tests read exactly the bytes that would have left the system.
The keyword has a default, so callers that send text only are unchanged.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

EMBEDDING_DIMENSIONS = 384  # ADR-004

# What the model says when a test has not scripted the stage: nothing found.
DEFAULT_REPLIES: dict[str, Any] = {
    "extraction": {"facts": []},
    "coverage": {"conditions": []},
    "damage": {"damages": []},
}


@dataclass
class LLMCall:
    """One request that reached the transport, and the reply it got."""

    purpose: str
    model: str
    messages: list[dict[str, str]]
    response_format: dict[str, Any] | None
    reply: str | None = None
    images: list[bytes] = field(default_factory=list)

    def prompt_text(self) -> str:
        """Everything sent, as one text: purpose, model, messages and the schema."""
        return json.dumps(
            {
                "purpose": self.purpose,
                "model": self.model,
                "messages": self.messages,
                "response_format": self.response_format,
                "images": len(self.images),
            },
            ensure_ascii=False,
        )

    def content(self) -> str:
        """The message texts only, joined: what a reader of the prompt would see."""
        return "\n".join(str(message.get("content", "")) for message in self.messages)


Reply = str | dict[str, Any] | Callable[[LLMCall], "str | dict[str, Any]"] | BaseException


@dataclass
class FakeLLM:
    """The transport behind the gateway: records each request, answers from a script."""

    calls: list[LLMCall] = field(default_factory=list)
    replies: dict[str, Reply] = field(default_factory=dict)

    def respond(self, purpose: str, reply: Reply) -> None:
        """Script the model for one stage. A dict is sent as JSON; a callable gets the
        request and returns the reply; an exception is raised (the model is down)."""
        self.replies[purpose] = reply

    def fail_with(self, error: BaseException) -> None:
        """Every stage fails, as when the provider is unreachable."""
        for purpose in (*DEFAULT_REPLIES, "*"):
            self.replies[purpose] = error

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None = None,
        images: list[bytes] | None = None,
    ) -> str:
        call = LLMCall(
            purpose,
            model,
            [dict(m) for m in messages],
            response_format,
            images=[bytes(image) for image in images or ()],
        )
        self.calls.append(call)
        reply = self.replies.get(purpose, self.replies.get("*", DEFAULT_REPLIES.get(purpose, {})))
        if isinstance(reply, BaseException):
            raise reply
        if callable(reply):
            reply = reply(call)
        text = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        call.reply = text
        return text

    # --- what the tests read ---

    def of(self, purpose: str) -> list[LLMCall]:
        return [call for call in self.calls if call.purpose == purpose]

    def images_sent(self) -> list[bytes]:
        """Every image that reached the model, in the order sent, from any stage."""
        return [image for call in self.calls for image in call.images]

    def prompts(self) -> list[tuple[str, str]]:
        """(where, text) pairs for the leak scanner: every request as sent."""
        return [(f"llm:prompt:{c.purpose}:{i}", c.prompt_text()) for i, c in enumerate(self.calls)]

    def replies_sent(self) -> list[tuple[str, str]]:
        """(where, text) pairs: every reply the fake model gave."""
        return [
            (f"llm:reply:{c.purpose}:{i}", c.reply)
            for i, c in enumerate(self.calls)
            if c.reply is not None
        ]


@dataclass
class FakeEmbedder:
    """The local embedding model's stand-in: a deterministic unit vector per text."""

    calls: list[list[str]] = field(default_factory=list)

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [_vector(text) for text in texts]

    def texts(self) -> list[str]:
        return [text for batch in self.calls for text in batch]

    def inputs(self) -> list[tuple[str, str]]:
        """(where, text) pairs for the leak scanner: every text sent to be embedded."""
        return [(f"embed:{i}", text) for i, text in enumerate(self.texts())]


def _vector(text: str) -> list[float]:
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [
        (seed[i % len(seed)] ^ (i * 31 % 256)) / 255.0 - 0.5 for i in range(EMBEDDING_DIMENSIONS)
    ]
    norm = math.sqrt(sum(x * x for x in raw)) or 1.0
    return [x / norm for x in raw]


def page_one_of(document_id: str) -> dict[str, Any]:
    """An evidence citation as the model is asked to give it (ADR-034)."""
    return {"document_id": document_id, "page": 1}
