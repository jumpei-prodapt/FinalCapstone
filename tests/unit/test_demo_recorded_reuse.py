"""The recorder reuses a recorded reply for an identical prompt (ADR-172's fallback rule):
a change of input re-records only the prompts it changed."""

from __future__ import annotations

import json
from pathlib import Path

from harness.eval_run import DocRefs
from scripts.demo import recorded
from scripts.demo.record_flow import earlier_replies
from tests.support.llm import FakeLLM

MESSAGES = [{"role": "user", "content": "Extract the facts."}]


def _ask(recorder: recorded.Recorder, content: str = "Extract the facts.") -> str:
    return recorder.complete(
        purpose="extraction",
        model="m",
        messages=[{"role": "user", "content": content}],
        response_format=None,
    )


def test_an_identical_prompt_is_answered_from_the_earlier_recording_and_not_sent() -> None:
    first = recorded.Recorder(FakeLLM(), DocRefs(), scope="CL-1", stamp="t1")
    assert _ask(first) == '{"facts": []}'
    model = FakeLLM()
    second = recorded.Recorder(model, DocRefs(), scope="CL-1", known=first.replies, stamp="t2")
    _ask(second)
    assert (model.calls, second.reused, second.calls) == ([], 1, 0)
    assert [entry["recorded_at"] for entry in second.replies.values()] == ["t1"]


def test_a_changed_prompt_is_sent_and_stamped_with_this_run() -> None:
    first = recorded.Recorder(FakeLLM(), DocRefs(), scope="CL-1", stamp="t1")
    _ask(first)
    model = FakeLLM()
    second = recorded.Recorder(model, DocRefs(), scope="CL-1", known=first.replies, stamp="t2")
    _ask(second, "Extract the facts of the new page.")
    assert (len(model.calls), second.reused, second.calls) == (1, 0, 1)
    assert [entry["recorded_at"] for entry in second.replies.values()] == ["t2"]


def test_the_earlier_replies_carry_the_files_time_and_none_from_a_stand_in(
    tmp_path: Path,
) -> None:
    first = recorded.Recorder(FakeLLM(), DocRefs(), scope="CL-1")
    _ask(first)
    path = tmp_path / "rec.json"
    recorded.save(first.replies, {"model": "m", "complete": True, "recorded_at": "t0"}, path)
    assert {e["recorded_at"] for e in earlier_replies(path).values()} == {"t0"}
    recorded.save(first.replies, {"model": "stand-in", "complete": True}, path)
    assert earlier_replies(path) == {}
    assert json.loads(path.read_text("utf-8"))["replies"]
