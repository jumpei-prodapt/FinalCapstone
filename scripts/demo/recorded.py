"""Recorded model replies for the demo's business-flow claims (ADR-172).

The pattern is the eval's (ADR-090, harness/eval_run.py): a `Recorder` wraps the live
transport once and keeps each reply; a `Replayer` answers the same prompts from the file
while the demo is seeded, so the seed can store extraction, coverage and damage as
completed with no key. Only the model behind the gateway is swapped: the gateway's prompt,
image and reply checks, the stage parsers and the system's own checks all run on replay.

A reply is keyed by a hash of what the transport received, made stable:

- the scope: the flow claim the seed is running a stage for. The damage prompt is the same
  text for every photo (the photo goes as an image), so without the scope two claims would
  share one reply. Each recorded claim has one photo, so the scope names it;
- purpose, model, messages (document ids replaced by stable references, as the eval does)
  and the response format;
- the number of images. The image bytes are not in the key: the plate detector is an ONNX
  model, so the blurred bytes may differ by a pixel between machines (W370). The photo is
  fixed by the scope and by the file in scripts/demo/flow/.

Tokens in the prompts are stable because the demo's TOKEN_PEPPER is a fixed, published
test value (scripts/demo/env.py, ADR-172). A prompt with no recorded reply raises, so the
gateway holds the stage (`llm_unavailable`), exactly as without the key: a reply is never
made up. The file holds tokenised text only; the canary scan in evidence/ checks it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness.eval_run import DocRefs

RECORDING_FILE = Path(__file__).resolve().parent / "recordings" / "flow_replies.json"
# Written beside each stage the seed replayed: what the audit trail and the demo say.
RECORDED_LABEL = "recorded-reply"


class MissingRecording(LookupError):  # noqa: N818 - a reason, like the gateway's holds
    """No recorded reply for this prompt. The gateway holds the stage."""


def prompt_key(
    refs: DocRefs,
    scope: str,
    purpose: str,
    model: str,
    messages: list[dict[str, str]],
    response_format: dict[str, Any] | None,
    images: int,
) -> str:
    stable = {
        "scope": scope,
        "purpose": purpose,
        "model": model,
        "messages": [
            {key: refs.to_refs(value) for key, value in message.items()} for message in messages
        ],
        "response_format": response_format,
        "images": images,
    }
    text = json.dumps(stable, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Recorder:
    """The live transport, keeping every reply under its key.

    `known` holds replies recorded earlier (each stamped with when it was recorded): a
    prompt found there is answered from it and kept, not sent again, so a change of input
    re-records only the prompts it changed (ADR-172). Only an identical prompt matches."""

    inner: Any
    refs: DocRefs
    scope: str = ""
    model_label: str = ""
    replies: dict[str, dict[str, str]] = field(default_factory=dict)
    known: dict[str, dict[str, str]] = field(default_factory=dict)
    stamp: str = ""  # when this run records, written on each new reply
    calls: int = 0
    reused: int = 0
    failed: int = 0
    # The class name of each failed call's error, never its text (it can quote a request).
    errors: list[str] = field(default_factory=list)

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        key = prompt_key(
            self.refs, self.scope, purpose, model, messages, response_format, len(images or [])
        )
        if key in self.known:
            self.reused += 1
            self.replies[key] = self.known[key]
            return self.refs.to_ids(self.known[key]["reply"])
        self.calls += 1
        kwargs: dict[str, Any] = {}
        if images:
            kwargs["images"] = images
        try:
            reply: str = self.inner.complete(
                purpose=purpose,
                model=model,
                messages=messages,
                response_format=response_format,
                **kwargs,
            )
        except Exception as error:
            self.failed += 1
            self.errors.append(type(error).__name__)
            raise
        self.replies[key] = {
            "scope": self.scope,
            "purpose": purpose,
            "model": model,
            "reply": self.refs.to_refs(reply),
        }
        if self.stamp:
            self.replies[key]["recorded_at"] = self.stamp
        return reply


@dataclass
class Replayer:
    """Answers from the recording; a prompt it has no reply for is counted and held."""

    replies: dict[str, dict[str, str]]
    refs: DocRefs
    scope: str = ""
    served: list[tuple[str, str]] = field(default_factory=list)  # (scope, purpose)
    missing: list[tuple[str, str]] = field(default_factory=list)

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        key = prompt_key(
            self.refs, self.scope, purpose, model, messages, response_format, len(images or [])
        )
        entry = self.replies.get(key)
        if entry is None:
            self.missing.append((self.scope, purpose))
            raise MissingRecording("no recorded reply for this prompt")
        self.served.append((self.scope, purpose))
        return self.refs.to_ids(entry["reply"])


# A recording the demo seed refuses: made by a stand-in model (tests make their own), or
# cut short (a failed call or the spend cap). Refused means no reply: every stage is held.
STAND_IN = "stand-in"


def usable(meta: dict[str, Any]) -> bool:
    return meta.get("model") not in (None, "", STAND_IN) and meta.get("complete") is True


def load(path: Path = RECORDING_FILE) -> dict[str, dict[str, str]]:
    """The recorded replies of the real model, or none when the file is absent, was made by
    a stand-in or is incomplete: every stage is then held, never answered by a stand-in."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text("utf-8"))
    if not usable(data.get("meta") or {}):
        return {}
    replies: dict[str, dict[str, str]] = data["replies"]
    return replies


def save(
    replies: dict[str, dict[str, str]], meta: dict[str, Any], path: Path = RECORDING_FILE
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"meta": meta, "replies": dict(sorted(replies.items()))}
    path.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", "utf-8")
