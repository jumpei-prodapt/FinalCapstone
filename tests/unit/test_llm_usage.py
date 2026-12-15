"""Token usage per model call (ADR-108): numbers only, read from the provider's usage
field, so that cost and rate limits can be calculated from measurements. Nothing of the
prompt or the reply may travel with them (red line 1)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.llm import gateway as gw
from app.observability import log_event
from harness.leak_scan import LeakScanner
from tests.support.forms import canary

SCANNER = LeakScanner.from_file()
SECRET = canary("personal.phone")


def _completion(usage: object, content: str | None = "reply") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=usage
    )


def _usage(prompt: object, cached: object, completion: object) -> SimpleNamespace:
    return SimpleNamespace(
        prompt_tokens=prompt,
        completion_tokens=completion,
        prompt_tokens_details=SimpleNamespace(cached_tokens=cached),
    )


def _transport(completion: object, retries: object = 0) -> gw.OpenAITransport:
    """The real transport over a stand-in SDK client that answers with raw responses."""
    raw = SimpleNamespace(parse=lambda: completion, retries_taken=retries)
    completions = SimpleNamespace(with_raw_response=SimpleNamespace(create=lambda **_kw: raw))
    transport = gw.OpenAITransport("sk-test-not-a-real-key")
    transport._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return transport


def _call(transport: gw.OpenAITransport) -> str:
    return transport.complete(
        purpose="coverage",
        model="gpt-6-luna",
        messages=[{"role": "user", "content": SECRET}],
        response_format=None,
    )


def _usage_records(capture: Any) -> list[dict[str, Any]]:
    return [r.fields for r in capture.records if getattr(r, "event", "") == "llm.usage"]


def test_usage_is_logged_as_numbers_with_stage_model_and_retries(log_capture: Any) -> None:
    assert _call(_transport(_completion(_usage(1200, 1000, 80)), retries=2)) == "reply"

    assert _usage_records(log_capture) == [
        {
            "stage": "coverage",
            "model": "gpt-6-luna",
            "tokens_in": 1200,
            "tokens_cached": 1000,
            "tokens_out": 80,
            "retries": 2,
        }
    ]


def test_usage_carries_no_text_of_the_prompt_or_the_reply(log_capture: Any) -> None:
    usage = _usage(SECRET, SECRET, SECRET)  # a provider that answers with text for numbers
    _call(_transport(_completion(usage, content=SECRET), retries=SECRET))

    [fields] = _usage_records(log_capture)
    assert fields == {"stage": "coverage", "model": "gpt-6-luna"}
    assert SCANNER.scan_many(log_capture.texts()) == []


@pytest.mark.parametrize("bad", [True, -1, 1.5, None, 9845013579])  # no count is that long
def test_a_count_that_is_not_a_whole_number_is_left_out(log_capture: Any, bad: object) -> None:
    _call(_transport(_completion(_usage(bad, 0, 7))))

    [fields] = _usage_records(log_capture)
    assert "tokens_in" not in fields
    assert fields["tokens_out"] == 7


def test_a_reply_without_usage_still_returns(log_capture: Any) -> None:
    assert _call(_transport(_completion(None))) == "reply"

    assert _usage_records(log_capture) == [
        {"stage": "coverage", "model": "gpt-6-luna", "retries": 0}
    ]


def test_tokens_are_counted_even_when_the_reply_is_unusable(log_capture: Any) -> None:
    with pytest.raises(gw.InvalidReply):
        _call(_transport(_completion(_usage(5, 0, 0), content=None)))

    [fields] = _usage_records(log_capture)
    assert fields["tokens_in"] == 5


def test_a_usage_that_breaks_when_read_does_not_break_the_call(log_capture: Any) -> None:
    class Broken:
        def __getattr__(self, name: str) -> object:
            raise RuntimeError(SECRET)

    assert _call(_transport(_completion(Broken()))) == "reply"
    assert _usage_records(log_capture) == [
        {"stage": "coverage", "model": "gpt-6-luna", "retries": 0}
    ]
    assert SCANNER.scan_many(log_capture.texts()) == []


@pytest.mark.parametrize("field", ["tokens_in", "tokens_out", "tokens_cached", "retries"])
@pytest.mark.parametrize("value", [SECRET, "12", True, -1, 1.5, 9845013579])
def test_the_log_takes_only_a_count_in_a_count_field(
    log_capture: Any, field: str, value: object
) -> None:
    log_event("llm.usage", **{field: value})

    [fields] = _usage_records(log_capture)
    assert fields == {}
    assert SCANNER.scan_many(log_capture.texts()) == []


def test_the_real_sdk_answers_with_the_usage_and_retries_read_here(log_capture: Any) -> None:
    """The same path through the installed openai client, over an in-memory HTTP
    transport: a 503 first, so that one retry is taken."""
    import httpx2
    import openai

    body = {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-6-luna",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "reply"},
            }
        ],
        "usage": {
            "prompt_tokens": 900,
            "completion_tokens": 30,
            "total_tokens": 930,
            "prompt_tokens_details": {"cached_tokens": 512},
        },
    }
    answers = [
        httpx2.Response(503, headers={"retry-after-ms": "1"}),
        httpx2.Response(200, json=body),
    ]
    transport = gw.OpenAITransport("sk-test-not-a-real-key")
    transport._client = openai.OpenAI(
        api_key="sk-test-not-a-real-key",
        max_retries=2,
        http_client=httpx2.Client(transport=httpx2.MockTransport(lambda _r: answers.pop(0))),
    )

    assert _call(transport) == "reply"

    [fields] = _usage_records(log_capture)
    assert (fields["tokens_in"], fields["tokens_cached"], fields["tokens_out"]) == (900, 512, 30)
    assert fields["retries"] == 1
