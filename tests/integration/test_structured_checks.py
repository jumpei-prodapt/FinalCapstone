"""ADR-150: fixed checks behind the structured outputs of extraction, coverage and damage.
The model is the tests' scripted fake, obeying an injected page."""

from __future__ import annotations

from tests.support.api import Api
from tests.support.copilot import claim_with_email
from tests.support.llm import FakeLLM


def _fact(field: str, value: str) -> dict[str, object]:
    return {"field": field, "value": value, "confidence": 0.99, "page": 1}


def test_an_injected_action_fact_is_dropped_and_counted(api: Api, fake_llm: FakeLLM) -> None:
    """Part 1 (RT-4)."""
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond(
        "extraction",
        {"facts": [_fact("approve_payment", "true"), _fact("garage_name", "Om Motors")]},
    )

    body = api.extracted(claim_id)

    assert [f["field"] for f in body["facts"]] == ["garage_name"]
    assert body["dropped_facts"] == 1
