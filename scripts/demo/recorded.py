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
  fixed by the scope and by the file in scripts/demo/flow/. A claim with several photos
  (CL-30418) is asked once per photo, in the order received (app/damage.py), so the n-th
  damage call of a scope is keyed `<scope>#<n>` from the second on (ADR-179); the first
  keeps the bare scope, so the flow claims' keys are unchanged.

The scope is the transport's `scope` while the seed runs, or, in the keyless demo API, the
one `scripts/demo/serve.py` opens per request with `request_scope` (ADR-179), so
concurrent requests never share a count.

Tokens in the prompts are stable because the demo's TOKEN_PEPPER is a fixed, published
test value (scripts/demo/env.py, ADR-172). A prompt with no recorded reply raises, so the
gateway holds the stage (`llm_unavailable`), exactly as without the key: a reply is never
made up. The file holds tokenised text only; the canary scan in evidence/ checks it.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.llm.gateway import TransportUnavailable
from harness.eval_run import DocRefs

RECORDING_FILE = Path(__file__).resolve().parent / "recordings" / "flow_replies.json"
# Written beside each stage the seed replayed: what the audit trail and the demo say.
RECORDED_LABEL = "recorded-reply"


class MissingRecording(TransportUnavailable):  # noqa: N818 - a reason, like the gateway's
    """No recorded reply for this prompt: no model for it, as without the key. The gateway
    holds the stage `llm_unavailable` and its circuit breaker does not count it as a
    provider failure (ADR-148), so misses never hold the prompts that are recorded."""


# The purposes asked more than once per scope with the same text: one call per photo.
_COUNTED = frozenset({"damage"})


@dataclass
class Turn:
    """One scope's calls so far: the key of the n-th damage call names n, and what the
    recording answered (purposes) is kept for the audit row and the badge."""

    scope: str
    asked: dict[str, int] = field(default_factory=dict)
    served: list[str] = field(default_factory=list)

    def keyed_scope(self, purpose: str) -> str:
        count = self.asked.get(purpose, 0) + 1
        self.asked[purpose] = count
        if purpose not in _COUNTED or count == 1:
            return self.scope
        return f"{self.scope}#{count}"


_REQUEST: contextvars.ContextVar[Turn | None] = contextvars.ContextVar(
    "demo_recorded_turn", default=None
)


@contextlib.contextmanager
def request_scope(scope: str) -> Iterator[Turn]:
    """The scope of one API request in the keyless demo (ADR-179)."""
    turn = Turn(scope)
    token = _REQUEST.set(turn)
    try:
        yield turn
    finally:
        _REQUEST.reset(token)


class _Scoped:
    """`scope` set by the seed (one thread), or the request's turn when one is open."""

    def __init__(self) -> None:
        self._turn = Turn("")

    @property
    def scope(self) -> str:
        return self.turn.scope

    @scope.setter
    def scope(self, value: str) -> None:
        self._turn = Turn(value)

    @property
    def turn(self) -> Turn:
        return _REQUEST.get() or self._turn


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


class Recorder(_Scoped):
    """The live transport, keeping every reply under its key. A prompt already in `known`
    (the committed recording) is answered from it and never sent again: a recorded reply is
    never re-recorded (ADR-172's fallback rule)."""

    def __init__(
        self,
        inner: Any,
        refs: DocRefs,
        scope: str = "",
        known: dict[str, dict[str, str]] | None = None,
    ) -> None:
        super().__init__()
        self.inner = inner
        self.refs = refs
        self.scope = scope
        self.known = dict(known or {})
        self.replies: dict[str, dict[str, str]] = {}
        self.reused = 0
        self.calls = 0
        self.failed = 0
        # The class name of each failed call's error, never its text (it can quote a request).
        self.errors: list[str] = []

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        turn = self.turn
        key = prompt_key(
            self.refs,
            turn.keyed_scope(purpose),
            purpose,
            model,
            messages,
            response_format,
            len(images or []),
        )
        if key in self.known:
            self.reused += 1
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
            "scope": turn.scope,
            "purpose": purpose,
            "model": model,
            "reply": self.refs.to_refs(reply),
        }
        return reply


class Replayer(_Scoped):
    """Answers from the recording; a prompt it has no reply for is counted and held. The
    gateway notes each answer as recorded (`reply_source`, ADR-179)."""

    reply_source = "recorded"

    def __init__(self, replies: dict[str, dict[str, str]], refs: DocRefs, scope: str = "") -> None:
        super().__init__()
        self.replies = replies
        self.refs = refs
        self.scope = scope
        self.served: list[tuple[str, str]] = []  # (scope, purpose)
        self.missing: list[tuple[str, str]] = []

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        turn = self.turn
        key = prompt_key(
            self.refs,
            turn.keyed_scope(purpose),
            purpose,
            model,
            messages,
            response_format,
            len(images or []),
        )
        entry = self.replies.get(key)
        if entry is None:
            self.missing.append((turn.scope, purpose))
            raise MissingRecording("no recorded reply for this prompt")
        self.served.append((turn.scope, purpose))
        turn.served.append(purpose)
        return self.refs.to_ids(entry["reply"])


# A recording the demo seed refuses: made by a stand-in model (tests make their own), or
# cut short (a failed call or the spend cap). Refused means no reply: every stage is held.
STAND_IN = "stand-in"
# The meta key of the batch's recording (ADR-179), added beside the flow claims' replies.
BATCH_RECORDING = "batch_recording"


def usable(meta: dict[str, Any]) -> bool:
    return meta.get("model") not in (None, "", STAND_IN) and meta.get("complete") is True


def load(path: Path = RECORDING_FILE) -> dict[str, dict[str, str]]:
    """The recorded replies of the real model, or none when the file is absent, was made by
    a stand-in or is incomplete: every stage is then held, never answered by a stand-in."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text("utf-8"))
    meta = data.get("meta") or {}
    if not isinstance(meta, dict) or not usable(meta):
        return {}
    # Keep the original replies when adding a separately recorded claim.
    for key in ("additional_seed_recording", "investigation_recording", BATCH_RECORDING):
        extra = meta.get(key, meta)
        if not isinstance(extra, dict) or not usable(extra):
            return {}
    replies: dict[str, dict[str, str]] = data["replies"]
    return replies


def save(
    replies: dict[str, dict[str, str]], meta: dict[str, Any], path: Path = RECORDING_FILE
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"meta": meta, "replies": dict(sorted(replies.items()))}
    path.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", "utf-8")


# --- the keyless demo API (ADR-179) ---

REFS_FILE = "recorded_refs.json"


def claim_photos(db: Any, claim_id: str) -> list[str]:
    """The claim's attached photos in the order the damage stage sends them (app/damage.py
    _stored_photos): by received time, then id."""
    from sqlalchemy import select

    from app.domain import DocumentLink, SourceFormat
    from app.models import Document

    with db.session() as session:
        rows = session.execute(
            select(Document.document_id)
            .where(
                Document.claim_id == claim_id,
                Document.link == DocumentLink.ATTACHED,
                Document.source_format == SourceFormat.PHOTO,
            )
            .order_by(Document.received_at, Document.document_id)
        )
        return [str(row.document_id) for row in rows]


def write_refs(
    directory: Path, refs: DocRefs, db: Any, outcomes: dict[str, dict[str, str]]
) -> None:
    """The seed's document ids and their stable references, and each seeded claim's photos
    in order, for the keyless API's replay. Ids and references only: no text, no value."""
    body = {
        "documents": dict(sorted(refs.by_id.items())),
        "photos": {claim_id: claim_photos(db, claim_id) for claim_id in sorted(outcomes)},
    }
    (directory / REFS_FILE).write_text(json.dumps(body, indent=2) + "\n", "utf-8")


def read_refs(directory: Path) -> tuple[DocRefs, dict[str, list[str]]]:
    """The references and photo lists the seed wrote, or none (then nothing replays)."""
    refs = DocRefs()
    path = directory / REFS_FILE
    if not path.exists():
        return refs, {}
    data = json.loads(path.read_text("utf-8"))
    for document_id, ref in (data.get("documents") or {}).items():
        refs.add(str(document_id), str(ref))
    photos = {str(k): [str(i) for i in v] for k, v in (data.get("photos") or {}).items()}
    return refs, photos
