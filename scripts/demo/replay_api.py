"""The keyless demo API answers from the real model's recorded replies (ADR-179).

Pattern B (no model key: `make demo`, `make demo-check`, the Docker demo) installs the
replayer of scripts/demo/recorded.py as the API's model transport. Every call still goes
through the gateway: prompt scan, image redaction, reply scan, the parsers and each
stage's own checks. A prompt the recording holds is answered with the reply the real
model gave to that same tokenised prompt; any other prompt is held `llm_unavailable`,
exactly as without the key. With a key (pattern A) nothing here runs: every call is live.

`RecordedReplies` is the ASGI middleware that scopes each model request:

- `POST /claims/{id}/extraction|coverage|damage`: the claim. Damage only while the claim's
  photos, in the order sent, are the photos the seed registered (recorded_refs.json): the
  damage prompt is the same text for every photo and the key does not hold the image, so a
  photo uploaded later is never answered with another photo's reply. It is held.
- `POST /documents/{id}/summary`: the claim the seed registered that document for.

When the response is a success (200 or 201) and the recording answered in it, one audit
row `demo.recorded_reply` (actor `demo_replay`, reason the stage, or `summary` with the
document) is written after the stage's own rows and before the response is sent, so the
claim's next read shows the badge (`recorded_stages`, app/recorded_replies.py). Nothing
else is logged; the rows name a claim, a stage and a document id only.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI

from scripts.demo import recorded

ACTOR = "demo_replay"
_STAGE = re.compile(r"^/claims/(?P<claim>CL-\d{3,8})/(?P<stage>extraction|coverage|damage)$")
_SUMMARY = re.compile(r"^/documents/(?P<document>[0-9a-f-]{36})/summary$")
_REF_CLAIM = re.compile(r"^eval-doc:(?P<claim>CL-\d{3,8}):")
# A scope no recorded key has: the request is held, never answered.
NO_REPLAY = "no-replay"


def install(
    app: FastAPI, directory: Path, recording: Path = recorded.RECORDING_FILE
) -> recorded.Replayer:
    """Pattern B: the replayer over the committed recording and the seed's references in
    `directory`, and the middleware that scopes and audits each replay."""
    refs, photos = recorded.read_refs(directory)
    replayer = recorded.Replayer(recorded.load(recording), refs)
    app.state.llm_transport = replayer
    app.add_middleware(RecordedReplies, replayer=replayer, photos=photos, db=lambda: app.state.db)
    return replayer


class RecordedReplies:
    def __init__(
        self, app: Any, *, replayer: recorded.Replayer, photos: dict[str, list[str]], db: Any
    ) -> None:
        self.app = app
        self.replayer = replayer
        self.photos = photos
        self.db = db

    def _target(self, path: str) -> tuple[str, str, str | None] | None:
        """(scope, stage, document id) of a model request, or None for any other."""
        if match := _STAGE.match(path):
            claim_id, stage = match["claim"], match["stage"]
            if stage == "damage" and not self._registered_photos(claim_id):
                return NO_REPLAY, stage, None
            return claim_id, stage, None
        if match := _SUMMARY.match(path):
            document_id = match["document"]
            ref = _REF_CLAIM.match(self.replayer.refs.by_id.get(document_id, ""))
            return (ref["claim"] if ref else NO_REPLAY), "summary", document_id
        return None

    def _registered_photos(self, claim_id: str) -> bool:
        registered = self.photos.get(claim_id)
        return bool(registered) and recorded.claim_photos(self.db(), claim_id) == registered

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        target = self._target(str(scope.get("path", "")))
        if target is None:
            await self.app(scope, receive, send)
            return
        name, stage, document_id = target
        claim_id = None if name == NO_REPLAY else name
        with recorded.request_scope(name) as turn:

            async def audited_send(message: dict[str, Any]) -> None:
                if (
                    message["type"] == "http.response.start"
                    and message.get("status") in (200, 201)
                    and turn.served
                    and claim_id is not None
                ):
                    await anyio.to_thread.run_sync(self._audit, claim_id, stage, document_id)
                await send(message)

            await self.app(scope, receive, audited_send)

    def _audit(self, claim_id: str, stage: str, document_id: str | None) -> None:
        from app import audit

        with self.db().session() as session:
            audit.record(
                session,
                actor=ACTOR,
                action="demo.recorded_reply",
                claim_id=claim_id,
                target_id=document_id,
                reason=stage,
            )
