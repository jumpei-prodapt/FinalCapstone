"""Runs the fraud measure (tests/integration/fraud_measure.py) and prints its table with -s:
uv run pytest tests/integration/test_fraud_measure.py -s

All ten synthetic claims are filed through the API with the market rates loaded. CL-30877
gets its story (a payout approved, then the payee changed before execution); the normal
CL-30702 gets a payee change before any payout, the look-alike that must not be flagged.
The asserts check that the measure has something to measure in every scenario (a
denominator of 0 is never a pass, PLAN.md 7.2); the numbers themselves are reported, not
asserted here. tests/acceptance/test_fraud_signals.py asserts the expected codes.
"""

from __future__ import annotations

from tests.integration import fraud_measure
from tests.support import fraud
from tests.support.api import Api


def test_fraud_rules_scored_per_scenario_against_the_generator_labels(api: Api) -> None:
    ids = fraud.file_all(api)

    proposed = api.propose(ids["CL-30877"], "182000.00")
    assert proposed.status_code == 201, proposed.text
    assert api.approve(str(proposed.json()["payment_id"]), "senior").status_code == 200
    changed = api.call(
        "adj_a",
        "POST",
        f"/claims/{ids['CL-30877']}/payee",
        json=fraud.fixture("CL-30877", "payee_change.json"),
    )
    assert changed.status_code == 201, changed.text
    assert api.change_payee(ids["CL-30702"]).status_code == 201

    # CL-30431 is the same form as CL-30418 and lands on its claim: scored once.
    found = {
        claim: fraud.codes(api.fraud_signals(ids[claim]))
        for claim in sorted(set(fraud.CLAIMS) - {"CL-30431"})
    }
    result = fraud_measure.score(found, fraud.GROUND_TRUTH)
    fraud_measure.report(result, found)

    assert result.claims_scored == 9
    assert result.normal_claims == 4
    for scenario in result.scenarios:
        assert scenario.positives > 0, f"{scenario.scenario}: nothing labelled to measure"
