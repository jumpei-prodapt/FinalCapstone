"""Record the real model's replies for the demo's business-flow claims (ADR-172).

    uv run --env-file <the owner's env file> python -m scripts.demo.record_flow \\
        --state <sandbox folder>/state --cap-inr 20

Seeds a demo state in --state (never data/demo/) with the live model behind the gateway,
for the model stages of the flow claims (scripts/demo/flow.py) and of the Chennai batch,
and Q4's injury summary (ADR-179), and writes the replies to
scripts/demo/recordings/flow_replies.json. A prompt the committed recording already holds is
answered from it and never sent again: a recorded reply is never re-recorded (ADR-172), so
only new prompts cost anything; they are kept under the meta key `batch_recording`.
Everything the gateway checks on a live call is checked here too; only blurred photos
without Exif reach the model; every document is synthetic.

Cost: the gateway logs each answered call's token counts (`llm.usage`, ADR-108); they are
priced at the provider's list price and the exchange rate below. Once the spend reaches
--cap-inr every further call is refused before it is sent (held as llm_unavailable), so
the recording is incomplete rather than over the cap. The key is read by the transport from
the environment and never printed; the output names claims, stages and counts only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from scripts.demo import flow, recorded

# The provider's list price for the model (USD per million tokens), as the experiments
# priced it (scripts/experiments/multi_agent_compare.py), and the RBI reference rate of
# 2026-12-11 (docs/business-case.md).
PRICE_USD_PER_M = {"in": Decimal("0.10"), "cached": Decimal("0.01"), "out": Decimal("0.50")}
USD_INR = Decimal("92.7024")


class OverCap(RuntimeError):
    """The spend reached the cap: the call is not sent."""


class Usage(logging.Handler):
    """Adds up the token counts of the gateway's `llm.usage` events."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.tokens = {"in": 0, "cached": 0, "out": 0}
        self.calls = 0

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(record, "event", None) != "llm.usage":
            return
        fields: dict[str, Any] = getattr(record, "fields", {}) or {}
        self.calls += 1
        cached = int(fields.get("tokens_cached") or 0)
        self.tokens["in"] += int(fields.get("tokens_in") or 0) - cached
        self.tokens["cached"] += cached
        self.tokens["out"] += int(fields.get("tokens_out") or 0)

    def inr(self) -> Decimal:
        usd = sum(
            (Decimal(count) * PRICE_USD_PER_M[kind] for kind, count in self.tokens.items()),
            Decimal(0),
        ) / Decimal(1_000_000)
        return (usd * USD_INR).quantize(Decimal("0.01"))


class Capped:
    """The live transport, refusing every call once the measured spend reaches the cap."""

    def __init__(self, inner: Any, usage: Usage, cap: Decimal) -> None:
        self.inner = inner
        self.usage = usage
        self.cap = cap
        self.refused = 0

    def complete(self, **kwargs: Any) -> str:
        if self.usage.inr() >= self.cap:
            self.refused += 1
            raise OverCap("the spend cap is reached")
        reply: str = self.inner.complete(**kwargs)
        return reply


def _committed(path: Path) -> dict[str, Any]:
    """The committed recording (meta and replies), reused as it is; none if absent or not
    the real model's (a stand-in's replies are never kept)."""
    if not path.exists():
        return {"meta": {}, "replies": {}}
    data = json.loads(path.read_text("utf-8"))
    meta = data.get("meta") or {}
    if not recorded.usable(meta):
        return {"meta": {}, "replies": {}}
    return {"meta": meta, "replies": data.get("replies") or {}}


def main(argv: list[str] | None = None) -> int:
    from app.llm.gateway import MODEL, OpenAITransport
    from harness.eval_run import DocRefs, StandInEmbedder
    from scripts.demo.env import paths
    from scripts.demo.seed import seed

    parser = argparse.ArgumentParser(prog="record_flow", description=__doc__)
    parser.add_argument("--state", type=Path, required=True, help="a state folder to seed")
    parser.add_argument("--cap-inr", type=Decimal, required=True, help="the owner's cap (INR)")
    parser.add_argument("--out", type=Path, default=recorded.RECORDING_FILE)
    args = parser.parse_args(argv)
    if args.state.resolve() == paths().directory.resolve():
        sys.stdout.write("record_flow: refusing to use the running demo's data directory\n")
        return 2
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.stdout.write("record_flow: no OPENAI_API_KEY in the environment; nothing sent\n")
        return 2

    usage = Usage()
    logging.getLogger("app").addHandler(usage)
    capped = Capped(OpenAITransport(key), usage, args.cap_inr)
    base = _committed(args.out)
    recorder = recorded.Recorder(capped, DocRefs(), known=base["replies"])
    outcomes: dict[str, dict[str, str]] = {}
    args.state.mkdir(parents=True, exist_ok=True)
    # Embeddings stay local and are not recorded: a stand-in keeps the download out.
    seed(args.state, transport=recorder, embedder=StandInEmbedder(), report=outcomes, summary=True)

    # A stage with nothing to run (no photos) is not a failed recording.
    complete = recorder.failed == 0 and capped.refused == 0
    run = {
        "model": MODEL,
        "recorded_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "claims": sorted(c for c in outcomes if c not in flow.RECORDED_CLAIMS),
        "calls_answered": usage.calls,
        "tokens": usage.tokens,
        "spend_inr": str(usage.inr()),
        "complete": complete,
    }
    meta = dict(base["meta"]) if base["meta"] else dict(run)
    if base["meta"]:
        meta[recorded.BATCH_RECORDING] = run
    recorded.save({**base["replies"], **recorder.replies}, meta, args.out)
    for claim_id, stages in sorted(outcomes.items()):
        shown = ", ".join(f"{stage} {result}" for stage, result in stages.items())
        sys.stdout.write(f"{claim_id}: {shown}\n")
    sys.stdout.write(
        f"record_flow: {len(recorder.replies)} new replies ({recorder.reused} reused from the "
        f"committed recording), {usage.calls} calls answered, "
        f"{recorder.failed} failed {sorted(set(recorder.errors))}, "
        f"{capped.refused} refused at the cap; tokens "
        f"{json.dumps(usage.tokens)}; spend Rs {usage.inr()} of Rs {args.cap_inr}\n"
    )
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
