"""The bad-release drill's stand-in model and its affected-claims rule (ADR-115).

The stand-in answers the coverage prompt from what the prompt says, by fixed rules, so the
drill needs no real model: a condition whose statement lets an add-on give the cover back
is met when the schedule page lists one; a statement without that is not_met on the same
claim. The affected-claims rule reads stored rows only.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from app.llm.prompts import ThirdPartyText, build_messages
from scripts.drill.identify import Row, affected
from scripts.drill.model import StandInModel

GOOD_EX2 = (
    "- engine_water_covered (clause EX-2): Exclusion EX-2 (water damage of the kind the "
    "clause names) does not take away cover, or an add-on on the schedule gives it back. "
    "Add-ons of this wording that can give it back: EP-1."
)
BAD_EX2 = (
    "- engine_water_covered (clause EX-2): Exclusion EX-2 does not apply: no page shows "
    "water damage to the parts the clause names. Add-ons of this wording that can give it "
    "back: EP-1."
)
PERIOD = "- within_policy_period (clause DF-2): The incident date falls within the period."
SCHEDULE = (
    "Policy schedule (synthetic)\nPeriod of insurance: 1 May 2026 to 30 April 2027, both "
    "days included\nAdd-ons: ZD-1 zero depreciation; EP-1 engine protection."
)
ESTIMATE = "Repair estimate (synthetic)\nengine overhaul after water ingress: INR 145000"


def _prompt(task_lines: list[str], description: str, incident: str = "2026-11-29") -> dict:
    messages = build_messages(
        instructions="Check the conditions.",
        task="Check these conditions for the claim:\n" + "\n".join(task_lines),
        data=[
            ThirdPartyText(
                "claim record",
                f"Claim reference: CL-41001\nIncident type: flood\nIncident date: {incident}\n"
                f"Description: {description}",
            ),
            ThirdPartyText("document doc-s page 1", SCHEDULE),
            ThirdPartyText("document doc-e page 1", ESTIMATE),
        ],
    )
    reply = StandInModel().complete(
        purpose="coverage", model="gpt-6-luna", messages=messages, response_format=None
    )
    return {item["condition_code"]: item for item in json.loads(reply)["conditions"]}


WATER = "Drove into a flooded underpass; water entered the engine and it stopped."


def test_a_buy_back_the_statement_allows_and_the_schedule_lists_is_met_on_the_schedule() -> None:
    result = _prompt([GOOD_EX2], WATER)["engine_water_covered"]
    assert result["result"] == "met"
    assert result["evidence"] == {"document_id": "doc-s", "page": 1}


def test_a_statement_without_the_buy_back_is_not_met_on_the_same_claim() -> None:
    result = _prompt([BAD_EX2], WATER)["engine_water_covered"]
    assert result["result"] == "not_met"
    assert result["evidence"] == {"document_id": "doc-e", "page": 1}


def test_no_water_damage_to_the_engine_is_met_on_the_estimate_either_way() -> None:
    for line in (GOOD_EX2, BAD_EX2):
        result = _prompt([line], "The car stalled during heavy rain.")["engine_water_covered"]
        assert result["result"] == "met"
        assert result["evidence"] == {"document_id": "doc-e", "page": 1}


def test_the_period_is_read_from_the_schedule_page() -> None:
    assert _prompt([PERIOD], WATER)["within_policy_period"]["result"] == "met"
    assert _prompt([PERIOD], WATER, "2027-05-02")["within_policy_period"]["result"] == "not_met"


def test_a_condition_without_a_rule_is_unclear_with_no_evidence() -> None:
    result = _prompt(["- valid_driving_licence (clause EX-3): A valid licence."], WATER)
    assert result["valid_driving_licence"] == {
        "condition_code": "valid_driving_licence",
        "result": "unclear",
        "evidence": None,
        "rationale": "The stand-in model has no rule for this condition.",
    }


def _row(assessment: str, claim: str, code: str, statement: str, minute: int) -> Row:
    return Row(assessment, claim, code, statement, datetime(2026, 12, 15, 0, minute, tzinfo=UTC))


def test_affected_rows_are_found_by_statement_and_by_window_and_both_are_reported() -> None:
    current = {"engine_water_covered": "good", "within_policy_period": "period"}
    rows = [
        _row("a1", "CL-1", "engine_water_covered", "good", 1),  # before the release
        _row("a2", "CL-2", "engine_water_covered", "bad", 12),  # in the window, old text
        _row("a2", "CL-2", "within_policy_period", "period", 12),
        _row("a3", "CL-3", "within_policy_period", "period", 13),  # condition not changed
        _row("a4", "CL-2", "engine_water_covered", "good", 30),  # reprocessed after rollback
    ]
    found = affected(
        rows,
        current,
        changed={"engine_water_covered"},
        since=datetime(2026, 12, 15, 0, 10, tzinfo=UTC),
        until=datetime(2026, 12, 15, 0, 20, tzinfo=UTC),
    )
    assert found.by_statement == {"a2": "CL-2"}
    assert found.by_window == {"a2": "CL-2"}
    assert found.claims == ["CL-2"]


class _Inner:
    def complete(self, **kwargs: object) -> str:
        return '{"conditions": []}'


def test_the_real_model_is_used_only_when_asked_and_its_prompts_are_kept_for_the_scan() -> None:
    from scripts.drill.model import Recording, transport

    assert isinstance(transport(_Inner(), {}), StandInModel)
    chosen = transport(_Inner(), {"DRILL_MODEL": "real"})
    assert isinstance(chosen, Recording)
    reply = chosen.complete(
        purpose="coverage",
        model="gpt-6-luna",
        messages=[{"role": "user", "content": "the prompt"}],
        response_format=None,
    )
    assert reply == '{"conditions": []}'
    assert chosen.prompts == ["the prompt"]
