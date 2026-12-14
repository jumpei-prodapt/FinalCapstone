"""Coverage with a wording per policy and a catalogue per peril (ADR-103, ADR-104).

The policy schedule record names the wording a claim is checked against; with none, only
an unambiguous wording in force on the incident date is used. Each incident type with a
catalogue is judged by the model; a cover without the peril's own clause is judged on
DF-3 (perils insured). The claim record in the prompt carries the claim reference and the
declared licence as a token, never in clear.
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from sqlalchemy import select

from app import coverage
from app.db import Database
from app.models import Claim, CoverageResult
from app.recommendation import stage_states
from tests.support import documents, free_text
from tests.support.api import WORDING_FILE, Api
from tests.support.forms import canary, cl_30418_form
from tests.support.llm import FakeLLM, page_one_of
from tests.support.recommendation import loaded_schedule

WORDING = json.loads(WORDING_FILE.read_text("utf-8"))
DF_3 = {
    "clause_code": "DF-3",
    "kind": "definition",
    "title": "Sections and perils insured",
    "text": "This cover insures third party liability and, under own damage, only fire, "
    "explosion, self-ignition, lightning, burglary, housebreaking and theft.",
    "page_start": 1,
    "page_end": 1,
}


def _fire_and_theft_only() -> dict[str, Any]:
    """A cover that leaves out collision and flood: no OD-2.1, OD-2.4 or OD-2.5, and DF-3."""
    wording = copy.deepcopy(WORDING)
    left_out = {"OD-2.1", "OD-2.4", "OD-2.5"}
    wording["product_code"] = "PC-FT"
    wording["title"] = "Fire and theft only (synthetic wording)"
    wording["clauses"] = [c for c in wording["clauses"] if c["clause_code"] not in left_out]
    wording["clauses"].append(DF_3)
    return wording


def _load(api: Api, wording: dict[str, Any]) -> None:
    response = api.call("manager", "POST", "/policy-wordings", json=wording)
    assert response.status_code == 201, response.text


def _claim_with_email(api: Api, **form: Any) -> tuple[str, str]:
    claim_id = api.submitted_claim_id(cl_30418_form(**form))
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    return claim_id, str(email["document_id"])


def _by_code(assessment: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {result["condition_code"]: result for result in assessment["results"]}


def test_the_schedule_record_picks_the_wording_and_a_peril_it_leaves_out_is_judged_on_df_3(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = _claim_with_email(api)
    api.load_wording()  # MOTOR-PKG, in force on the incident date too
    _load(api, _fire_and_theft_only())
    loaded_schedule(api, product_code="PC-FT", wording_version="2026.1", add_ons=[])
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "peril_insured",
                    "result": "not_met",
                    "evidence": page_one_of(email_id),
                    "rationale": "The schedule shows fire and theft cover only.",
                }
            ]
        },
    )

    assessment = api.assessed(claim_id)

    assert assessment["wording"] == {"product_code": "PC-FT", "version": "2026.1"}
    results = _by_code(assessment)
    assert set(results) == {"peril_insured", "within_policy_period"}
    assert results["peril_insured"]["result"] == "not_met"
    assert results["peril_insured"]["policy_citation"]["clause_code"] == "DF-3"
    assert results["within_policy_period"]["result"] == "unclear"
    prompt = fake_llm.of("coverage")[0].content()
    assert "policy clause DF-3" in prompt
    assert "policy clause OD-2.1" not in prompt
    assert api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"] == "received"


def test_two_products_in_force_and_no_schedule_record_are_never_guessed_between(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_email(api)
    api.load_wording()
    _load(api, _fire_and_theft_only())

    response = api.assess_coverage(claim_id)

    assert (response.status_code, response.json()) == (409, {"detail": "no_policy_schedule"})
    assert fake_llm.of("coverage") == []


def test_a_schedule_naming_a_wording_that_is_not_loaded_finds_no_wording(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_email(api)
    api.load_wording()
    loaded_schedule(api, wording_version="2027.1")

    response = api.assess_coverage(claim_id)

    assert (response.status_code, response.json()) == (409, {"detail": "no_wording_in_force"})
    assert fake_llm.of("coverage") == []


def test_the_schedule_version_is_used_even_after_a_revision_came_into_force(
    api: Api, fake_llm: FakeLLM
) -> None:
    """The wording is the one the policy was issued on (ADR-104), not the one in force on
    the incident date (ADR-025 is the fallback only)."""
    first = copy.deepcopy(WORDING) | {"effective_to": "2026-11-01"}
    revision = copy.deepcopy(WORDING) | {"version": "2026.2", "effective_from": "2026-11-01"}
    _load(api, first)
    _load(api, revision)
    claim_id, _ = _claim_with_email(api)  # incident 2026-12-01, under the revision's dates

    assert api.assessed(claim_id)["wording"]["version"] == "2026.2"  # no record: by date
    loaded_schedule(api, wording_version="2026.1")
    assert api.assessed(claim_id)["wording"]["version"] == "2026.1"  # the policy's own


def test_a_flood_claim_is_asked_about_the_peril_the_engine_exclusion_and_its_add_on(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_email(
        api,
        incident_type="flood",
        description="Car stood in flood water; engine would not start.",
    )
    api.load_wording()

    results = _by_code(api.assessed(claim_id))

    assert set(results) == {"flood_peril", "engine_water_covered", "within_policy_period"}
    assert results["flood_peril"]["policy_citation"]["clause_code"] == "OD-2.5"
    assert results["engine_water_covered"]["policy_citation"]["clause_code"] == "EX-2"
    assert results["engine_water_covered"]["missing_documents"] == [
        "policy_schedule",
        "repair_estimate",
    ]
    prompt = fake_llm.of("coverage")[0].content()
    assert "policy clause EP-1" in prompt  # the add-on that gives EX-2's cover back
    assert "Add-ons of this wording that can give it back: EP-1." in prompt
    assert "EVB-1" not in prompt  # not in this wording


def test_a_theft_claim_cites_its_peril_and_misses_a_police_report(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_email(api, incident_type="theft")
    api.load_wording()

    results = _by_code(api.assessed(claim_id))

    assert set(results) == {"theft_peril", "within_policy_period"}
    assert results["theft_peril"]["policy_citation"]["clause_code"] == "OD-2.3"
    assert results["theft_peril"]["missing_documents"] == ["police_report"]
    assert fake_llm.of("coverage"), "theft is judged by the model now"


def test_the_claim_record_gives_the_claim_reference_and_the_declared_licence_as_a_token(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_email(api)
    api.load_wording()

    api.assessed(claim_id)

    prompt = fake_llm.of("coverage")[0].content()
    assert f"Claim reference: {claim_id}" in prompt
    assert "Driving licence declared on the claim form: tok_" in prompt
    assert canary("personal.licence") not in prompt
    assert "another claim reference" in prompt  # never evidence from another claim (CL-40005)


def test_every_condition_statement_fits_the_stored_column() -> None:
    """The checklist shows the short statement; the model's guidance is never stored."""
    limit = CoverageResult.__table__.c.condition.type.length
    statements = [
        condition.statement
        for peril in coverage.CATALOGUE.values()
        for condition in (peril.peril, *peril.others)
    ] + [condition.statement for condition in coverage.GENERAL_CONDITIONS]
    clauses: dict[str, Any] = {"DF-2": None, "DF-3": None}  # no OD-2.1: judged on DF-3
    insured, _ = coverage.conditions_for("collision", clauses)
    statements.append(insured[0].statement)
    assert all(len(text) <= limit for text in statements), max(statements, key=len)


def test_a_page_that_names_another_claim_reference_is_no_evidence(
    api: Api, fake_llm: FakeLLM
) -> None:
    """CL-40005: an estimate for another claim cannot evidence this one, whatever the model
    answers (W108)."""
    claim_id = api.submitted_claim_id(cl_30418_form())
    other = api.uploaded(
        "transcript",
        "estimate.txt",
        documents.transcript("Claim reference: CL-39990\nCause: side impact, right doors."),
        documents.TEXT,
        claim_id,
    )
    api.load_wording()
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": page_one_of(str(other["document_id"])),
                    "rationale": "The estimate states a side impact.",
                }
            ]
        },
    )

    results = _by_code(api.assessed(claim_id))

    damage = results["accidental_external_damage"]
    assert (damage["result"], damage["evidence"]) == ("unclear", None)


def test_with_pages_left_out_a_met_that_rests_on_no_exclusion_page_is_unclear(
    api: Api, fake_llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim_id, email_id = _claim_with_email(api)
    api.load_wording()
    monkeypatch.setattr(coverage, "MAX_PROMPT_TEXT_CHARS", 40)  # the email is cut
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": code,
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": "Shown on the page.",
                }
                for code in ("accidental_external_damage", "valid_driving_licence")
            ]
        },
    )

    results = _by_code(api.assessed(claim_id))

    assert results["valid_driving_licence"]["result"] == "unclear"  # EX-3 could be on a cut page
    assert results["accidental_external_damage"]["result"] == "met"  # a positive finding stays


def test_coverage_made_on_another_wording_is_stale_for_the_recommendation(
    api: Api, fake_llm: FakeLLM, db: Database
) -> None:
    claim_id, _ = _claim_with_email(api)
    api.load_wording()
    api.assessed(claim_id)  # no schedule record: the only wording in force
    with db.session() as session:
        assert stage_states(session, claim_id)["coverage"].state == "completed"

    _load(api, _fire_and_theft_only())
    loaded_schedule(api, product_code="PC-FT", wording_version="2026.1", add_ons=[])

    with db.session() as session:
        assert stage_states(session, claim_id)["coverage"].state == "stale"


def test_an_ev_wording_offers_its_battery_add_on_and_not_engine_protection(
    api: Api, fake_llm: FakeLLM
) -> None:
    ev = copy.deepcopy(WORDING)
    ev["product_code"] = "PC-EV"
    for clause in ev["clauses"]:
        if clause["clause_code"] == "EP-1":
            clause["clause_code"] = "EVB-1"
            clause["title"] = "EV battery protection add-on"
    _load(api, ev)
    loaded_schedule(api, product_code="PC-EV", wording_version="2026.1", add_ons=[])
    claim_id, _ = _claim_with_email(api, incident_type="flood")

    api.assessed(claim_id)

    prompt = fake_llm.of("coverage")[0].content()
    assert "Add-ons of this wording that can give it back: EVB-1." in prompt
    assert "policy clause EP-1" not in prompt


@pytest.mark.parametrize(
    ("incident_type", "code", "clause"),
    [("fire", "fire_peril", "OD-2.2"), ("vandalism", "malicious_damage_peril", "OD-2.4")],
)
def test_fire_and_vandalism_cite_their_peril_clause(
    api: Api, fake_llm: FakeLLM, incident_type: str, code: str, clause: str
) -> None:
    claim_id, _ = _claim_with_email(api, incident_type=incident_type)
    api.load_wording()

    results = _by_code(api.assessed(claim_id))

    assert set(results) == {code, "within_policy_period"}
    assert results[code]["policy_citation"]["clause_code"] == clause


def test_the_wording_lookup_the_copilot_shares_names_why_it_found_none(
    api: Api, db: Database
) -> None:
    from app.claim_wording import wording_for

    claim_id, _ = _claim_with_email(api)
    api.load_wording()
    _load(api, _fire_and_theft_only())
    with db.session() as session:
        claim = session.scalars(select(Claim).where(Claim.claim_id == claim_id)).one()
        assert wording_for(session, claim) == (None, "no_policy_schedule")
