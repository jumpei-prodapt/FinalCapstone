"""Claims taken through the stages, for the recommendation and reserve tests.

The contracts are docs/adr/ADR-060 (recommendation), ADR-061 (reserve formula), ADR-062
(item material) and ADR-063 (payout above the reserve). Everything goes through the API as
the workbench drives it: intake, the policy wording and schedule, extraction, coverage,
damage (I5, ADR-047), the estimate and the fraud check (ADR-049), then
`POST /claims/{id}/recommendation`.

`prepared_claim` builds CL-30418 with every stage clear by default (the fast-track case);
each argument removes or changes one stage, so a test can show that one thing alone keeps
the claim off fast_track.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import httpx
from fastapi import FastAPI

from app import audit
from app.db import Database
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.fraud import fixture
from tests.support.images import FIXTURES, DetectorDown, ScriptedDetector, photo, plate_box
from tests.support.llm import FakeLLM, LLMCall

CLAIM = "CL-30418"
RECOMMENDATIONS = {"fast_track", "standard_review", "refer_to_investigation"}
STAGES = {"coverage", "extraction", "damage", "fraud"}
STAGE_STATES = {"completed", "held", "not_run", "stale"}
# The words of tests/architecture/test_no_reject.py and their other forms (app/coverage.py).
REJECTION = re.compile(r"\b(reject\w*|den(y|ies|ied|ial)\w*|declin\w*|repudiat\w*|refus\w*)\b")
# ADR-060: each reason code and the stage it belongs to.
REASON_STAGE = {
    "investigation_open": "fraud",
    "fraud_signal_open": "fraud",
    "stage_not_checked": None,  # the stage that is not checked
    "coverage_not_met": "coverage",
    "coverage_unclear": "coverage",
    "facts_pending_review": "extraction",
    "late_notice": "notice",
    "document_unread": "documents",  # ADR-154 (W112)
    "claimant_identity_unverified": "identity",  # ADR-154 (W211)
    "medical_document_attached": "documents",  # ADR-183 (W401)
    "reserve_not_computed": "reserve",
    "reserve_provisional": "reserve",
    "reserve_above_fast_track_limit": "reserve",
    "all_checks_clear": "all",
}
EVIDENCE_TYPES = {
    "investigation_case",
    "fraud_signal",
    "stage_state",
    "coverage_result",
    "missing_document",
    "fact",
    "policy_clause",
    "missing_input",
    "estimate_line",
    "reserve",
    "coverage_assessment",
    "extraction_run",
    "damage_run",
    "fraud_check",
    "document",  # ADR-154: an attached document with its OCR status
    "identity_check",  # ADR-154: phone | account | schedule, and what was found
}
# The audit row whose id a stage's evidence cites (ADR-060): its latest completion.
STAGE_AUDIT = {
    "extraction_run": "extraction.completed",
    "damage_run": "damage.completed",
    "fraud_check": "fraud.checked",
}
MONEY = re.compile(r"^\d+\.\d{2}$")

# The one policy of every fixture claim (data generator v1): ZD-1, IDV Rs 6.5 lakh.
CONTRACT: dict[str, Any] = json.loads((FIXTURES / "contracts.json").read_text("utf-8"))[0]
# Materials of CL-30418's estimate lines (ADR-062): repair and paint work count as labour.
CATALOGUE = {
    "rear bumper assembly": "plastic",
    "boot lid repair and paint": "labour",
    "tail lamp unit": "plastic",
    "labour and consumables": "labour",
}
CONDITIONS = ("accidental_external_damage", "within_policy_period", "valid_driving_licence")


# --- reference data and the policy schedule ---


def schedule_body(**overrides: Any) -> dict[str, Any]:
    """The policy schedule of PUT /policy-schedules: the fixture contract, plus the date of
    first registration (metal depreciation by vehicle age), absent by default, and the
    policyholder's registered phone and account (ADR-154): CL-30418's claimant's, so the
    claimant is the holder unless a test says otherwise."""
    body = {
        "policy_number": CONTRACT["policy_number"],
        "product_code": CONTRACT["product_code"],
        "wording_version": CONTRACT["wording_version"],
        "period_from": CONTRACT["period_from"],
        "period_to": CONTRACT["period_to"],
        "add_ons": list(CONTRACT["add_ons"]),
        "idv": CONTRACT["idv"],
        "vehicle_first_registered": None,
        "holder_phone": canary("personal.phone"),
        "holder_account": canary("financial.account", 0),
    }
    body.update(overrides)
    return body


def load_schedule(api: Api, user: str = "manager", **overrides: Any) -> httpx.Response:
    return api.call(user, "PUT", "/policy-schedules", json=schedule_body(**overrides))


def loaded_schedule(api: Api, **overrides: Any) -> dict[str, Any]:
    response = load_schedule(api, **overrides)
    assert response.status_code in (200, 201), f"PUT /policy-schedules -> {response.status_code}"
    result: dict[str, Any] = response.json()
    return result


def load_materials(
    api: Api,
    materials: dict[str, str] | None = None,
    version: str = "parts-2026-12",
    user: str = "manager",
) -> httpx.Response:
    body = {"version": version, "materials": CATALOGUE if materials is None else materials}
    return api.call(user, "PUT", "/reference/part-materials", json=body)


def loaded_materials(api: Api, materials: dict[str, str] | None = None) -> None:
    response = load_materials(api, materials)
    assert response.status_code in (200, 201), (
        f"PUT /reference/part-materials -> {response.status_code}"
    )


def estimate(lines: list[tuple[str, int | str]], garage_id: str = "GAR-001") -> dict[str, Any]:
    """An itemised garage estimate in the data generator's format: whole rupees, or a
    decimal string where a line has paise."""
    return {
        "garage_id": garage_id,
        "garage_name": "Synthetic Motors, Adyar",
        "currency": "INR",
        "items": [{"item": item, "amount": amount} for item, amount in lines],
        "total": f"{sum((Decimal(str(amount)) for _item, amount in lines), Decimal(0)):.2f}",
    }


def submitted_estimate(api: Api, claim_id: str, body: dict[str, Any]) -> str:
    response = api.submit_estimate(claim_id, body)
    assert response.status_code in (200, 201), (
        f"POST /claims/{{id}}/estimates -> {response.status_code}"
    )
    return str(response.json()["estimate_id"])


# --- the recommendation ---


def recommend(api: Api, claim_id: str, user: str = "adj_a") -> httpx.Response:
    return api.call(user, "POST", f"/claims/{claim_id}/recommendation")


def recommended(api: Api, claim_id: str, user: str = "adj_a") -> dict[str, Any]:
    """POST /claims/{id}/recommendation; it must answer 200 with a well-formed result."""
    response = recommend(api, claim_id, user)
    assert response.status_code == 200, (
        f"POST /claims/{{id}}/recommendation -> {response.status_code}, expected 200"
    )
    body: dict[str, Any] = response.json()
    well_formed(body, claim_id)
    return body


def well_formed(body: dict[str, Any], claim_id: str) -> None:
    """ADR-060: one of the three values, never a rejection; every reason cites evidence;
    the four stages with their state; the reserve with its basis or null."""
    assert body["claim_id"] == claim_id
    assert isinstance(body["recommendation_id"], str) and body["recommendation_id"]
    assert body["recommendation"] in RECOMMENDATIONS, body["recommendation"]
    assert body["rules_version"] == "recommendation-v6"  # ADR-154, ADR-155, ADR-167, ADR-183
    assert set(body["stages"]) == STAGES, body["stages"]
    assert set(body["stages"].values()) <= STAGE_STATES, body["stages"]
    assert body["reasons"], "every recommendation carries its reasons"
    for reason in body["reasons"]:
        assert set(reason) == {"code", "stage", "evidence"}, reason
        assert reason["code"] in REASON_STAGE, f"unknown reason code {reason['code']}"
        expected = REASON_STAGE[reason["code"]]
        assert reason["stage"] == (expected or reason["stage"]), reason
        if expected is None:
            assert reason["stage"] in STAGES, reason
        assert reason["evidence"], f"reason {reason['code']} cites no evidence"
        for item in reason["evidence"]:
            assert item["type"] in EVIDENCE_TYPES, item
            assert isinstance(item["id"], str) and item["id"], item
    if body["recommendation"] == "fast_track":
        assert [r["code"] for r in body["reasons"]] == ["all_checks_clear"]
    else:
        assert "all_checks_clear" not in codes(body)
    text = json.dumps(body, ensure_ascii=False).lower()
    assert not REJECTION.search(text), "the system never rejects a claim"
    if body["reserve"] is not None:
        reserve_well_formed(body["reserve"])


def reserve_well_formed(reserve: dict[str, Any]) -> None:
    assert reserve["status"] in {"final", "provisional"}, reserve["status"]
    assert reserve["currency"] == "INR"
    for key in ("amount", "estimate_total", "depreciation_unresolved"):
        assert MONEY.match(reserve[key]), f"{key} is a decimal string in rupees: {reserve[key]}"
    assert [step["step"] for step in reserve["steps"]] == [
        "estimate_total",
        "depreciation",
        "idv_cap",
        "deductible",
    ]
    for step in reserve["steps"]:
        assert MONEY.match(step["amount"]) and MONEY.match(step["subtotal"]), step
        assert step["clause_code"], f"step {step['step']} cites its clause"
    assert reserve["steps"][-1]["subtotal"] == reserve["amount"]
    for line in reserve["lines"]:
        assert set(line) == {
            "line_no",
            "amount",
            "material",
            "depreciation_rate",
            "depreciation",
            "clause_code",
        }, "a line carries no item name: that is the garage's text"
    assert (reserve["status"] == "provisional") == bool(reserve["unresolved_lines"])


def codes(body: dict[str, Any]) -> set[str]:
    return {str(reason["code"]) for reason in body["reasons"]}


def reasons(body: dict[str, Any], code: str) -> list[dict[str, Any]]:
    found = [reason for reason in body["reasons"] if reason["code"] == code]
    assert found, f"no reason {code}; reasons are {sorted(codes(body))}"
    return found


def evidence(body: dict[str, Any], code: str, kind: str) -> list[dict[str, Any]]:
    """The evidence items of one type cited by the reasons with one code."""
    return [
        item
        for reason in reasons(body, code)
        for item in reason["evidence"]
        if item["type"] == kind
    ]


def step(reserve: dict[str, Any], name: str) -> dict[str, Any]:
    return next(s for s in reserve["steps"] if s["step"] == name)


# --- CL-30418 through the stages ---


@dataclass
class Prepared:
    claim_id: str
    email_id: str
    photo_id: str
    estimate_id: str | None = None
    assessment_id: str | None = None
    facts: list[dict[str, Any]] = field(default_factory=list)
    signals: list[dict[str, Any]] = field(default_factory=list)


def extraction_reply(confident: bool) -> dict[str, Any]:
    """Facts from the email. Not confident: the estimate amount at 0.55 waits for a person,
    as in Q1 (tests/integration/test_m1_end_to_end.py)."""
    facts = [
        {"field": "incident_date", "value": "2026-12-01", "confidence": 0.97, "page": 1},
        {"field": "incident_type", "value": "collision", "confidence": 0.97, "page": 1},
    ]
    if not confident:
        facts.append(
            {"field": "estimate_amount", "value": "180000.00", "confidence": 0.55, "page": 1}
        )
    return {"facts": facts}


def coverage_reply(email_id: str, result: str) -> dict[str, Any]:
    """Every condition met (or not met) on the email's page 1; `unclear` leaves the driving
    licence unclear with no evidence, as in Q1. The licence is met only because that email
    shows the declared licence number (prepared_claim, ADR-178)."""
    conditions = []
    for code in CONDITIONS:
        outcome = result
        if result == "unclear":
            outcome = "unclear" if code == "valid_driving_licence" else "met"
        conditions.append(
            {
                "condition_code": code,
                "result": outcome,
                "evidence": None if outcome == "unclear" else {"document_id": email_id, "page": 1},
                "rationale": "Stated on the first page of the claimant's email.",
            }
        )
    return {"conditions": conditions}


def prepared_claim(
    api: Api,
    app: FastAPI,
    fake_llm: FakeLLM,
    *,
    form: dict[str, Any] | None = None,
    wording: bool = True,
    extraction: str | None = "confident",
    coverage: str | None = "met",
    damage: str | None = "completed",
    lines: list[tuple[str, int | str]] | None = None,
    with_estimate: bool = True,
    schedule: dict[str, Any] | None = None,
    with_schedule: bool = True,
    fraud_check: bool = True,
) -> Prepared:
    """CL-30418 with an email, one photo and the garage's estimate, then each stage.

    extraction: "confident" | "unsure" (a fact waits for a person) | None (not run)
    coverage: "met" | "unclear" (licence) | "not_met" | "held" | None (not run)
    damage: "completed" | "held" (the plate detector fails) | None (not run)
    lines: the estimate's lines (default: the fixture estimate, at the market rates)
    schedule: overrides of the policy schedule (default: the fixture contract, with ZD-1)
    """
    claim_id = api.submitted_claim_id(form or cl_30418_form())
    if wording:
        api.load_wording()
    # The email shows the declared licence: it stands in for a licence copy (ADR-178).
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(licence=True), documents.EML
    )
    picture = api.uploaded(
        "photo", "photo_1.jpg", photo(CLAIM, "photo_1.jpg"), documents.JPEG, claim_id
    )
    assert email["claim_id"] == claim_id, "the email joined the claim (same incident date)"
    prepared = Prepared(claim_id, str(email["document_id"]), str(picture["document_id"]))

    if with_estimate:
        rates = api.load_repair_rates()
        assert rates.status_code in (200, 201), (
            f"PUT /reference/repair-rates -> {rates.status_code}"
        )
        body = fixture(CLAIM, "estimate.json") if lines is None else estimate(lines)
        prepared.estimate_id = submitted_estimate(api, claim_id, body)
    if with_schedule:
        loaded_schedule(api, **(schedule or {}))

    if extraction is not None:
        fake_llm.respond("extraction", extraction_reply(extraction == "confident"))
        api.extracted(claim_id)
        prepared.facts = api.facts(claim_id)

    if coverage == "held":
        # A reply that carries a clear value is held by the gateway (red line 1, ADR-003).
        def leaking(_call: LLMCall) -> dict[str, Any]:
            reply = coverage_reply(prepared.email_id, "met")
            reply["conditions"][0]["rationale"] = f"Call {canary('personal.phone')}."
            return reply

        fake_llm.respond("coverage", leaking)
        held = api.assess_coverage(claim_id)
        assert held.status_code == 202, f"POST /claims/{{id}}/coverage -> {held.status_code}"
    elif coverage is not None:
        fake_llm.respond("coverage", coverage_reply(prepared.email_id, coverage))
        prepared.assessment_id = str(api.assessed(claim_id)["assessment_id"])

    if damage is not None:
        failing = DetectorDown("model file missing") if damage == "held" else None
        app.state.plate_detector = ScriptedDetector(
            boxes=[plate_box(CLAIM, "photo_1.jpg")], error=failing
        )
        app.state.face_detector = ScriptedDetector()
        response = api.assess_damage(claim_id)
        expected = 202 if damage == "held" else 200
        assert response.status_code == expected, (
            f"POST /claims/{{id}}/damage -> {response.status_code}, expected {expected}"
        )

    if fraud_check:
        prepared.signals = api.fraud_signals(claim_id)
    return prepared


def rerun_held(api: Api, app: FastAPI, fake_llm: FakeLLM, stage: str) -> None:
    """Run a stage again and have it held: the model is down (extraction, coverage) or the
    plate detector fails (damage). The earlier completed result is still stored."""
    if stage == "damage":
        app.state.plate_detector = ScriptedDetector(error=DetectorDown("model file missing"))
        response = api.assess_damage(CLAIM)
    else:
        fake_llm.respond(stage, ConnectionError("provider unreachable"))
        response = api.call("adj_a", "POST", f"/claims/{CLAIM}/{stage}")
    assert response.status_code == 202, f"POST /claims/{{id}}/{stage} -> {response.status_code}"


def stage_audit_ids(db: Database, claim_id: str) -> dict[str, str]:
    """The id of the latest completion audit row of each stage (ADR-060's evidence ids)."""
    latest: dict[str, str] = {}
    for event in audit.events(db, claim_id):
        for kind, action in STAGE_AUDIT.items():
            if event.action == action:
                latest[kind] = str(event.id)
    return latest
