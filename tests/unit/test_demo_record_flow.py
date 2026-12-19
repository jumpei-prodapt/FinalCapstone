"""The spend cap of the demo's recording run (scripts/demo/record_flow.py, ADR-172): token
counts come from the gateway's `llm.usage` events, and once the measured spend reaches the
cap no further call is sent."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

import pytest

from app.observability import log_event
from scripts.demo import record_flow


class Model:
    def __init__(self) -> None:
        self.sent = 0

    def complete(self, **_kwargs: Any) -> str:
        self.sent += 1
        return '{"facts": []}'


def test_spend_is_priced_from_the_gateways_usage_events() -> None:
    usage = record_flow.Usage()
    logger = logging.getLogger("app")
    logger.addHandler(usage)
    level = logger.level
    logger.setLevel(logging.INFO)
    try:
        log_event("llm.usage", stage="coverage", model="m", tokens_in=1_000_000, tokens_out=0)
        log_event("llm.usage", stage="damage", model="m", tokens_in=0, tokens_out=1_000_000)
        log_event("http.request", method="POST")
    finally:
        logger.removeHandler(usage)
        logger.setLevel(level)
    assert usage.calls == 2
    # $0.10 + $0.50 at Rs 92.7024 per dollar
    assert usage.inr() == Decimal("55.62")


def test_no_call_is_sent_once_the_cap_is_reached() -> None:
    usage = record_flow.Usage()
    model = Model()
    capped = record_flow.Capped(model, usage, Decimal("1.00"))
    capped.complete(purpose="extraction")
    usage.tokens["out"] = 1_000_000  # Rs 46.35 measured
    with pytest.raises(record_flow.OverCap):
        capped.complete(purpose="extraction")
    assert (model.sent, capped.refused) == (1, 1)


def test_a_prompt_already_recorded_is_answered_from_the_recording_never_sent_again() -> None:
    """ADR-179: the recording run only sends prompts the committed file does not hold."""
    from harness.eval_run import DocRefs
    from scripts.demo import recorded

    asked = {"purpose": "coverage", "model": "m", "messages": [{"role": "user", "content": "q"}]}
    first = recorded.Recorder(Model(), DocRefs(), scope="CL-30418")
    first.complete(**asked, response_format=None)
    model = Model()
    again = recorded.Recorder(model, DocRefs(), scope="CL-30418", known=first.replies)
    assert again.complete(**asked, response_format=None) == '{"facts": []}'
    assert (model.sent, again.reused, again.replies) == (0, 1, {})


def test_each_photo_of_a_claim_has_its_own_key_and_the_first_keeps_the_bare_scope() -> None:
    from scripts.demo import recorded

    turn = recorded.Turn("CL-30418")
    keys = [turn.keyed_scope("damage") for _ in range(3)]
    assert keys == ["CL-30418", "CL-30418#2", "CL-30418#3"]
    assert turn.keyed_scope("extraction") == turn.keyed_scope("extraction") == "CL-30418"
