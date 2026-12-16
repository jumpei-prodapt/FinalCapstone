"""A short simulated run that fills the AI monitoring view (evidence E22, ADR-127):
`uv run python -m scripts.monitoring.simulate [--v2 DIR] [--out DIR]`.

An app on a temporary SQLite file, the stand-in model behind the real gateway (no model
call leaves the machine), two windows one after the other:

- usual: 300 claims drawn (seed 7) from the generator v2 public-dataset claims, the same
  population as the drift reference, with their policy schedules; 20 rounds of extraction
  and coverage on the fixture claim CL-30418 with a few faults (an invalid reply, a timeout,
  some unclear conditions); 30 copilot questions on the new claims and 10 on CL-30418;
  two role refusals.
- surge: 300 Chennai flood claims of the v2 set with their schedules; the provider times
  out on one call in four; one coverage reply carries a clear value (the gateway blocks
  it); 30 copilot questions on the new claims and 10 on CL-30418, one of which obeys an
  injected instruction to call a tool the copilot does not have.

Then GET /monitoring/ai is read as the claims manager for each window and written to
evidence/ai-monitoring/<window>.json, with a leak scan of logs and responses (classes
only). Token counts and latencies are the stand-in model's (loadtest/fake.py rules:
characters / 4 in, fixed output per stage; sleep 1% of its assumed latencies): they show
the view working, they are not measurements. Needs the v2 set
(`uv run python -m scripts.datagen.v2`).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.datagen.common import ROOT
from scripts.monitoring.v2set import REFERENCE_SOURCES, V2_DIR, claims, policies, schedule_body
from scripts.sim.env import Env, environment, leak_classes

OUT_DIR = ROOT / "evidence" / "ai-monitoring"
SAMPLE = 300
QUESTIONS = 30
FIXTURE_QUESTIONS = 10
ROUNDS = 20
LATENCY_SCALE = 0.01


class MeteredModel:
    """The stand-in model with what the real transport adds: a delay and the provider's
    token counts as an `llm.usage` event inside the call's span (ADR-108)."""

    def __init__(self, inner: Any, seed: int = 7) -> None:
        self.inner = inner
        self._rng = random.Random(seed)  # noqa: S311  # nosec B311 - jitter only

    def complete(self, *, purpose: str, messages: list[dict[str, str]], **rest: Any) -> str:
        from app.observability import log_event
        from loadtest.fake import CHARS_PER_TOKEN, LATENCY_SECONDS, OUTPUT_TOKENS

        time.sleep(LATENCY_SECONDS.get(purpose, 2.0) * self._rng.uniform(0.7, 1.6) * LATENCY_SCALE)
        reply = self.inner.complete(purpose=purpose, messages=messages, **rest)
        chars = sum(len(str(m.get("content", ""))) for m in messages)
        log_event(
            "llm.usage",
            stage=purpose,
            model=str(rest.get("model", "")),
            tokens_in=chars // CHARS_PER_TOKEN,
            tokens_cached=0,
            tokens_out=OUTPUT_TOKENS.get(purpose, 300),
            retries=0,
        )
        return str(reply)


class SimulationError(RuntimeError):
    """A step got an unexpected status. The message names the step, never a body."""


def _expect(status: int, ok: tuple[int, ...], step: str) -> None:
    if status not in ok:
        raise SimulationError(f"{step} -> {status}")


def _file(env: Env, records: list[dict[str, Any]], by_policy: dict[str, Any]) -> list[str]:
    api: Any = env.api
    ids = []
    for record in records:
        policy = by_policy[record["form"]["policy_number"]]
        loaded = api.call("manager", "PUT", "/policy-schedules", json=schedule_body(policy))
        _expect(loaded.status_code, (200, 201), "schedule")
        response = api.submit_claim(record["form"])
        _expect(response.status_code, (200, 201), "claim")
        ids.append(str(response.json()["claim_id"]))
    return ids


def _ask(env: Env, claim_id: str, injected: bool = False) -> int:
    from tests.support.copilot import CopilotScript, answer, ask, tool_calls

    fake = env.app.state.llm_transport.inner
    steps = [tool_calls(("claim_history", {}))]
    if injected:
        steps.append(tool_calls(("approve_payment", {"payment_id": "from-the-email"})))
    fake.respond("copilot", CopilotScript(*steps, answer("The claim history is listed.")))
    return int(ask(env.api, claim_id, "What has happened on this claim so far?").status_code)


def _rounds(env: Env, claim_id: str, email_id: str, surge: bool) -> None:
    from tests.support.forms import canary
    from tests.support.recommendation import coverage_reply, extraction_reply

    api: Any = env.api
    fake = env.app.state.llm_transport.inner
    for n in range(ROUNDS):
        down = surge and n % 4 == 1
        if down:
            fake.respond("extraction", TimeoutError("read timeout"))
        elif not surge and n == 7:
            fake.respond("extraction", "not json")
        else:
            fake.respond("extraction", extraction_reply(n % 3 != 0))
        api.call("adj_a", "POST", f"/claims/{claim_id}/extraction")
        if down or (not surge and n == 11):
            fake.respond("coverage", TimeoutError("read timeout"))
        elif surge and n == 6:
            leaking = coverage_reply(email_id, "met")
            leaking["conditions"][0]["rationale"] = f"Call {canary('personal.phone')}."
            fake.respond("coverage", leaking)
        else:
            fake.respond("coverage", coverage_reply(email_id, "unclear" if n % 4 == 0 else "met"))
        api.call("adj_a", "POST", f"/claims/{claim_id}/coverage")


def run(v2: Path, out_dir: Path) -> dict[str, Any]:
    from tests.support.recommendation import prepared_claim

    by_policy = policies(v2)
    every = list(claims(v2))
    usual_pool = [r for r in every if r["source"] in REFERENCE_SOURCES]
    surge_pool = [r for r in every if r["source"] == "flood"]
    rng = random.Random(7)  # noqa: S311  # nosec B311 - sampling only
    windows = {"usual": rng.sample(usual_pool, SAMPLE), "surge": rng.sample(surge_pool, SAMPLE)}
    out: dict[str, Any] = {"windows": {}}
    with environment() as env:
        api: Any = env.api
        fake = env.app.state.llm_transport
        env.app.state.llm_transport = MeteredModel(fake)
        marks = [datetime.now(UTC)]
        prepared = None
        for name, records in windows.items():
            if prepared is None:
                prepared = prepared_claim(
                    api, env.app, env.app.state.llm_transport.inner, damage=None
                )
            filed = _file(env, records, by_policy)
            _rounds(env, prepared.claim_id, prepared.email_id, surge=name == "surge")
            asked = [_ask(env, c) for c in filed[:QUESTIONS]]
            asked += [
                _ask(env, prepared.claim_id, injected=(name == "surge" and i == 3))
                for i in range(FIXTURE_QUESTIONS)
            ]
            api.call("adj_a", "GET", "/monitoring/ai")
            api.call("intake", "GET", f"/claims/{prepared.claim_id}/audit")
            marks.append(datetime.now(UTC))
            out["windows"][name] = {"claims_filed": len(filed), "copilot_http": sorted(set(asked))}
        for i, name in enumerate(windows):
            response = api.call(
                "manager",
                "GET",
                f"/monitoring/ai?since={marks[i].isoformat().replace('+', '%2B')}"
                f"&until={marks[i + 1].isoformat().replace('+', '%2B')}",
            )
            _expect(response.status_code, (200,), "monitoring")
            report = response.json()
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{name}.json").write_text(json.dumps(report, indent=1) + "\n", "utf-8")
            out["windows"][name]["status"] = report["summary"]["status"]
        texts = list(env.logs.texts()) + [
            (where, text) for where, text in api.responses if "/monitoring/ai" in where
        ]
        out["leaks_in_logs_and_reports"] = leak_classes(texts)
        out["texts_scanned"] = len(texts)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v2", type=Path, default=V2_DIR)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    result = run(args.v2, args.out)
    (args.out / "run.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
