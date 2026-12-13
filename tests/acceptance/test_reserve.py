"""The reserve and its basis (Q1), and a payout above it (Q5).

The contracts are docs/adr/ADR-061-reserve-formula.md, ADR-062-item-material.md and
ADR-063-payout-above-reserve.md (owner, 2026-12-13). The reserve is computed with the
recommendation (ADR-060), deterministically, from:

1. the estimate lines (OD-1),
2. depreciation by each line's material (OD-3), or none under zero depreciation (ZD-1, for
   the first two claims on the policy in its period),
3. the IDV cap (DF-1),
4. the Rs 1,000 compulsory deductible (OD-4).

Each step cites its clause; amounts are decimal strings in rupees, two places. Q1 fails if
the estimate is paid as is (PLAN.md section 8). A line whose material is unknown gets no
depreciation, is listed with the amount at stake, and makes the reserve provisional.

Q5: once the claim has a reserve, a payout above it needs a reason code and shows how far
it is above the estimate and above the reserve.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from app import audit
from app.config import Settings
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.api import Api, new_key
from tests.support.forms import canary
from tests.support.fraud import fixture
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    CATALOGUE,
    CLAIM,
    codes,
    estimate,
    evidence,
    load_materials,
    load_schedule,
    loaded_materials,
    loaded_schedule,
    prepared_claim,
    recommended,
    step,
    submitted_estimate,
)
from tests.support.storage import storage_texts

SCANNER = LeakScanner.from_file()
# First registered 2024-06-15: 2 years 5 months at the 2026-12-01 incident, metal 15%.
REGISTERED = "2024-06-15"


@pytest.fixture
def settings(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Run from the test's directory, so the storage scan sees any file the app writes."""
    monkeypatch.chdir(tmp_path)
    return settings


def _reserve_only(
    api: Api, lines: list[tuple[str, int]] | None = None, **schedule: Any
) -> tuple[str, str]:
    """CL-30418 with its wording, an estimate and a policy schedule, nothing else.
    Returns (claim id, estimate id)."""
    claim_id = api.submitted_claim_id()
    api.load_wording()
    body = fixture(CLAIM, "estimate.json") if lines is None else estimate(lines)
    estimate_id = submitted_estimate(api, claim_id, body)
    loaded_schedule(api, **schedule)
    return claim_id, estimate_id


def _reserve(api: Api, claim_id: str) -> dict[str, Any]:
    reserve: dict[str, Any] | None = recommended(api, claim_id)["reserve"]
    assert reserve is not None, "the reserve was computed"
    return reserve


# --- Q1 ---


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_q1_cl_30418_shows_how_the_reserve_was_set_and_what_is_missing(
    api: Api,
    app: FastAPI,
    db: Database,
    fake_llm: FakeLLM,
    log_capture: LogCapture,
    tmp_path: Path,
) -> None:
    """Q1: rear-end collision, estimate Rs 1.8 lakh, policy with zero depreciation (no
    parts catalogue needed then). Reserve Rs 1,79,000, never the estimate as is, every
    step with its clause; the recommendation is standard_review because the licence is
    unclear (EX-3, driving licence missing), a fact waits for a person and the photos have
    not been assessed. Audited; nothing clear in responses, storage or logs."""
    prepared = prepared_claim(
        api, app, fake_llm, coverage="unclear", extraction="unsure", damage=None
    )

    body = recommended(api, prepared.claim_id)
    reserve = body["reserve"]

    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"coverage_unclear", "facts_pending_review", "stage_not_checked"}
    assert {"type": "missing_document", "id": "driving_licence"} in evidence(
        body, "coverage_unclear", "missing_document"
    )
    assert body["stages"]["damage"] == "not_run"

    assert reserve["status"] == "final"
    assert reserve["amount"] == "179000.00"
    assert reserve["amount"] != reserve["estimate_total"] == "180000.00", (
        "paying the estimate as is counts as a failure (Q1)"
    )
    assert reserve["estimate_id"] == prepared.estimate_id
    assert reserve["wording"] == {"product_code": "MOTOR-PKG", "version": "2026.1"}
    assert reserve["zero_depreciation"] is True
    assert reserve["steps"] == [
        {
            "step": "estimate_total",
            "clause_code": "OD-1",
            "amount": "180000.00",
            "subtotal": "180000.00",
        },
        {"step": "depreciation", "clause_code": "ZD-1", "amount": "0.00", "subtotal": "180000.00"},
        {"step": "idv_cap", "clause_code": "DF-1", "amount": "0.00", "subtotal": "180000.00"},
        {"step": "deductible", "clause_code": "OD-4", "amount": "1000.00", "subtotal": "179000.00"},
    ]
    assert [line["amount"] for line in reserve["lines"]] == [
        "48000.00",
        "72000.00",
        "24000.00",
        "36000.00",
    ]
    assert all(
        (line["depreciation"], line["clause_code"]) == ("0.00", "ZD-1") for line in reserve["lines"]
    )
    assert (reserve["unresolved_lines"], reserve["depreciation_unresolved"]) == ([], "0.00")

    claim = api.call("adj_a", "GET", f"/claims/{prepared.claim_id}").json()
    assert claim["reserve"] == "179000.00" and claim["estimate_amount"] == "180000.00"

    rows = {
        (e.action, e.target_id, e.reason)
        for e in audit.events(db, prepared.claim_id)
        if e.action in {"recommendation.completed", "reserve.set"}
    }
    assert rows == {
        ("recommendation.completed", body["recommendation_id"], "standard_review"),
        ("reserve.set", body["recommendation_id"], "final"),
    }
    assert audit.verify_chain(db)
    assert "recommendation.completed" in log_capture.event_names()

    found = SCANNER.scan_many(
        item
        for sink in (api.responses, storage_texts(db, tmp_path), log_capture.texts())
        for item in sink
    )
    assert found == [], "\n".join(map(str, found))


# --- depreciation by material ---


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_without_zero_depreciation_each_line_follows_its_material(api: Api) -> None:
    """OD-3: plastic 50%, fibre 30%, glass and labour nothing, metal by vehicle age."""
    loaded_materials(
        api, CATALOGUE | {"boot lid panel": "metal", "rear spoiler": "fibre", "windscreen": "glass"}
    )
    lines = [
        ("rear bumper assembly", 48000),
        ("boot lid repair and paint", 72000),
        ("tail lamp unit", 24000),
        ("labour and consumables", 36000),
        ("boot lid panel", 40000),
        ("rear spoiler", 10000),
        ("windscreen", 20000),
    ]
    claim_id, _estimate = _reserve_only(api, lines, add_ons=[], vehicle_first_registered=REGISTERED)

    reserve = _reserve(api, claim_id)

    assert reserve["status"] == "final" and reserve["zero_depreciation"] is False
    assert [
        (line["line_no"], line["material"], line["depreciation_rate"], line["depreciation"])
        for line in reserve["lines"]
    ] == [
        (1, "plastic", "0.50", "24000.00"),
        (2, "labour", "0.00", "0.00"),
        (3, "plastic", "0.50", "12000.00"),
        (4, "labour", "0.00", "0.00"),
        (5, "metal", "0.15", "6000.00"),
        (6, "fibre", "0.30", "3000.00"),
        (7, "glass", "0.00", "0.00"),
    ]
    assert all(line["clause_code"] == "OD-3" for line in reserve["lines"])
    assert step(reserve, "estimate_total")["amount"] == "250000.00"
    assert step(reserve, "depreciation") == {
        "step": "depreciation",
        "clause_code": "OD-3",
        "amount": "45000.00",
        "subtotal": "205000.00",
    }
    assert reserve["amount"] == "204000.00"


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
@pytest.mark.parametrize(
    ("registered", "rate"),
    [
        ("2026-06-01", "0.00"),  # exactly 6 months: not exceeding 6 months
        ("2026-05-31", "0.05"),
        ("2025-12-01", "0.05"),  # exactly 1 year
        ("2025-11-30", "0.10"),
        ("2023-06-01", "0.25"),
        ("2022-06-01", "0.35"),
        ("2020-12-01", "0.40"),
        ("2016-11-30", "0.50"),  # over 10 years
    ],
)
def test_metal_depreciation_follows_the_age_of_the_vehicle(
    api: Api, registered: str, rate: str
) -> None:
    """The IRDAI schedule for metal parts, by age at the incident date (2026-12-01)."""
    loaded_materials(api, {"boot lid panel": "metal"})
    claim_id, _estimate = _reserve_only(
        api, [("boot lid panel", 40000)], add_ons=[], vehicle_first_registered=registered
    )

    reserve = _reserve(api, claim_id)

    deducted = (Decimal("40000") * Decimal(rate)).quantize(Decimal("0.01"))
    assert reserve["lines"][0]["depreciation_rate"] == rate
    assert reserve["lines"][0]["depreciation"] == f"{deducted}"
    assert reserve["amount"] == f"{Decimal('40000.00') - deducted - Decimal('1000.00')}"


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_zero_depreciation_covers_only_two_claims_in_the_period(api: Api) -> None:
    """ZD-1: at most two claims in a period. CL-30701 and CL-30702 are recorded first on
    the same policy; CL-30418, the third, has OD-3 depreciation."""
    api.load_wording()
    loaded_materials(api)
    loaded_schedule(api, vehicle_first_registered=REGISTERED)
    ids = {}
    for claim in ("CL-30701", "CL-30702", CLAIM):
        ids[claim] = api.submitted_claim_id(fixture(claim, "form.json"))
        submitted_estimate(api, ids[claim], fixture(claim, "estimate.json"))

    third = _reserve(api, ids[CLAIM])  # asked first: the order recorded decides, not this
    first = _reserve(api, ids["CL-30701"])
    second = _reserve(api, ids["CL-30702"])

    assert (first["zero_depreciation"], first["amount"]) == (True, "170000.00")
    assert (second["zero_depreciation"], second["amount"]) == (True, "187000.00")
    assert third["zero_depreciation"] is False
    assert step(third, "depreciation")["clause_code"] == "OD-3"
    assert step(third, "depreciation")["amount"] == "36000.00"
    assert third["amount"] == "143000.00"


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_the_idv_caps_the_reserve_before_the_deductible(api: Api) -> None:
    claim_id, _estimate = _reserve_only(api, idv="100000.00")

    reserve = _reserve(api, claim_id)

    assert step(reserve, "idv_cap") == {
        "step": "idv_cap",
        "clause_code": "DF-1",
        "amount": "80000.00",
        "subtotal": "100000.00",
    }
    assert step(reserve, "deductible")["subtotal"] == reserve["amount"] == "99000.00"


# --- an unknown material ---


@pytest.mark.req("RESERVE-MATERIAL-UNKNOWN-PROVISIONAL")
def test_a_line_of_unknown_material_is_reserved_at_the_upper_bound_and_marked(
    api: Api,
) -> None:
    """The catalogue does not know "tail lamp unit": that line gets no depreciation (never
    under-reserved), is listed, and the most that could still come off is shown."""
    loaded_materials(api, {k: v for k, v in CATALOGUE.items() if k != "tail lamp unit"})
    claim_id, estimate_id = _reserve_only(api, add_ons=[], vehicle_first_registered=REGISTERED)

    body = recommended(api, claim_id)
    reserve = body["reserve"]

    assert reserve["status"] == "provisional"
    assert reserve["unresolved_lines"] == [3]
    assert reserve["lines"][2] == {
        "line_no": 3,
        "amount": "24000.00",
        "material": None,
        "depreciation_rate": None,
        "depreciation": "0.00",
        "clause_code": "OD-3",
    }
    assert reserve["depreciation_unresolved"] == "12000.00"
    assert reserve["amount"] == "155000.00"  # 1,80,000 - 24,000 (bumper) - 1,000
    assert body["recommendation"] != "fast_track"
    assert evidence(body, "reserve_provisional", "estimate_line") == [
        {"type": "estimate_line", "id": f"{estimate_id}:3"}
    ]


@pytest.mark.req("RESERVE-MATERIAL-UNKNOWN-PROVISIONAL")
def test_a_metal_part_without_the_vehicles_age_is_unresolved(api: Api) -> None:
    loaded_materials(api, {"boot lid panel": "metal"})
    claim_id, _estimate = _reserve_only(api, [("boot lid panel", 40000)], add_ons=[])

    reserve = _reserve(api, claim_id)

    assert reserve["status"] == "provisional" and reserve["unresolved_lines"] == [1]
    assert (reserve["lines"][0]["material"], reserve["lines"][0]["depreciation_rate"]) == (
        "metal",
        None,
    )
    assert reserve["depreciation_unresolved"] == "20000.00"
    assert reserve["amount"] == "39000.00"


@pytest.mark.req("RESERVE-MATERIAL-UNKNOWN-PROVISIONAL")
def test_materials_are_a_fixed_list(api: Api) -> None:
    refused = load_materials(api, {"rear bumper assembly": "carbon"})
    assert refused.status_code == 422
    first = load_materials(api)
    again = load_materials(api)
    assert (first.status_code, again.status_code) == (201, 200)


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_the_schedule_is_loaded_without_echoing_the_policy_number(api: Api) -> None:
    created = load_schedule(api)
    replaced = load_schedule(api, idv="600000.00")
    assert (created.status_code, replaced.status_code) == (201, 200)
    assert canary("policy.number") not in created.text + replaced.text
    assert replaced.json()["idv"] == "600000.00"
    assert replaced.json()["add_ons"] == ["ZD-1"]


# --- Q5: a payout above the reserve ---


def _propose(api: Api, claim_id: str, amount: str, code: str | None) -> Any:
    body: dict[str, Any] = {
        "amount": amount,
        "reason": "Garage estimate plus supplementary invoice for hidden damage",
        "policy_clause": "OD-2.1",
    }
    if code is not None:
        body["excess_reason_code"] = code
    return api.call(
        "adj_a", "POST", f"/claims/{claim_id}/payments", json=body, idempotency_key=new_key("pay")
    )


@pytest.mark.req("PAYMENT-ABOVE-RESERVE-NEEDS-REASON")
def test_q5_a_payout_above_the_reserve_needs_a_reason_code(api: Api, db: Database) -> None:
    """Q5 on CL-30418 with its reserve set (Rs 1,79,000): Rs 4.2 lakh without a reason code
    is refused and nothing is stored; with one it goes to a senior adjuster, shows Rs 2.4
    lakh over the estimate and Rs 2.41 lakh over the reserve, and stays unpaid."""
    claim_id, _estimate = _reserve_only(api)
    assert _reserve(api, claim_id)["amount"] == "179000.00"

    refused = _propose(api, claim_id, "420000.00", None)
    assert refused.status_code == 409
    assert refused.json() == {"detail": "excess_reason_required"}
    assert api.payments_of(claim_id) == []

    proposed = _propose(api, claim_id, "420000.00", "supplementary_estimate")
    assert proposed.status_code == 201, f"proposal -> {proposed.status_code}"
    payout = proposed.json()
    assert payout["required_approver_role"] == "senior_adjuster"
    assert (payout["status"], payout["executed"]) == ("proposed", False)
    assert payout["exceeds_estimate_by"] == "240000.00"
    assert payout["reserve"] == "179000.00"
    assert payout["exceeds_reserve_by"] == "241000.00"
    assert payout["excess_reason_code"] == "supplementary_estimate"
    requested = [e for e in audit.events(db, claim_id) if e.action == "payment.requested"]
    assert [(e.target_id, e.reason) for e in requested] == [
        (payout["payment_id"], "route:senior_adjuster;excess:supplementary_estimate")
    ]


@pytest.mark.req("PAYMENT-ABOVE-RESERVE-NEEDS-REASON")
def test_within_the_reserve_or_without_one_no_reason_code_is_asked(api: Api) -> None:
    claim_id, _estimate = _reserve_only(api)
    _reserve(api, claim_id)
    within = _propose(api, claim_id, "150000.00", None)
    assert within.status_code == 201, within.text
    assert (within.json()["exceeds_reserve_by"], within.json()["excess_reason_code"]) == (
        "0.00",
        None,
    )
    unknown = _propose(api, claim_id, "420000.00", "because_i_said_so")
    assert unknown.status_code == 422, "the reason is a code from a fixed list"

    other = api.submitted_claim_id(fixture("CL-30502", "form.json"))
    no_reserve = _propose(api, other, "420000.00", None)
    assert no_reserve.status_code == 201, "a claim with no reserve keeps today's behaviour"
    assert (no_reserve.json()["reserve"], no_reserve.json()["exceeds_reserve_by"]) == (None, None)
