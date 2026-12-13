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
from sqlalchemy import text

from app import audit, payments
from app.config import Settings
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.fraud import fixture
from tests.support.llm import FakeEmbedder, FakeLLM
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
    api: Api, lines: list[tuple[str, int | str]] | None = None, **schedule: Any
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
    fake_embedder: FakeEmbedder,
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
    pending = [f for f in prepared.facts if f["review_status"] == "pending"]
    assert [f["field"] for f in pending] == ["estimate_amount"]
    assert evidence(body, "facts_pending_review", "fact") == [
        {"type": "fact", "id": str(pending[0]["fact_id"])}
    ]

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
        for sink in (
            api.responses,
            fake_llm.prompts(),
            fake_llm.replies_sent(),
            fake_embedder.inputs(),
            storage_texts(db, tmp_path),
            log_capture.texts(),
        )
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
    lines: list[tuple[str, int | str]] = [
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
def test_rubber_and_nylon_round_half_up_per_line(api: Api) -> None:
    """Each line's depreciation is rounded half up to the paisa on its own: 50% of
    Rs 1,000.01 is Rs 500.005, so Rs 500.01 per line and Rs 1,000.02 in all."""
    loaded_materials(api, {"door seal": "rubber", "clip set": "nylon", "fitting labour": "labour"})
    lines: list[tuple[str, int | str]] = [
        ("door seal", "1000.01"),
        ("clip set", "1000.01"),
        ("fitting labour", "3000.00"),
    ]
    claim_id, _estimate = _reserve_only(api, lines, add_ons=[], vehicle_first_registered=REGISTERED)

    reserve = _reserve(api, claim_id)

    assert [(line["material"], line["depreciation"]) for line in reserve["lines"]] == [
        ("rubber", "500.01"),
        ("nylon", "500.01"),
        ("labour", "0.00"),
    ]
    assert step(reserve, "depreciation")["amount"] == "1000.02"
    assert reserve["amount"] == "3000.00"  # 5,000.02 - 1,000.02 - 1,000


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
@pytest.mark.parametrize(
    ("amount", "deducted", "reserve"),
    [("999.99", "999.99", "0.00"), ("1000.00", "1000.00", "0.00"), ("1000.01", "1000.00", "0.01")],
)
def test_the_deductible_never_takes_the_reserve_below_zero(
    api: Api, amount: str, deducted: str, reserve: str
) -> None:
    """OD-4: the step shows what was actually deducted, so each subtotal follows from the
    one before."""
    claim_id, _estimate = _reserve_only(api, [("towing labour", amount)])

    basis = _reserve(api, claim_id)

    assert step(basis, "deductible") == {
        "step": "deductible",
        "clause_code": "OD-4",
        "amount": deducted,
        "subtotal": reserve,
    }


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
@pytest.mark.parametrize(
    ("registered", "rate"),
    [
        ("2026-06-01", "0.00"),  # exactly 6 months: not exceeding 6 months
        ("2026-05-31", "0.05"),
        ("2025-12-01", "0.05"),  # exactly 1 year
        ("2025-11-30", "0.10"),
        ("2024-12-01", "0.10"),  # exactly 2 years
        ("2024-11-30", "0.15"),
        ("2023-12-01", "0.15"),  # exactly 3 years
        ("2023-06-01", "0.25"),
        ("2022-12-01", "0.25"),  # exactly 4 years
        ("2022-06-01", "0.35"),
        ("2021-12-01", "0.35"),  # exactly 5 years
        ("2020-12-01", "0.40"),
        ("2016-12-01", "0.40"),  # exactly 10 years
        ("2016-11-30", "0.50"),  # over 10 years
    ],
)
def test_metal_depreciation_follows_the_age_of_the_vehicle(
    api: Api, registered: str, rate: str
) -> None:
    """The IRDAI schedule for metal parts, by calendar age at the incident date
    (2026-12-01): a band applies once the age exceeds its lower bound (ADR-061)."""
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
def test_zero_depreciation_covers_the_first_two_claims_recorded_in_the_period(
    api: Api,
) -> None:
    """ZD-1: at most two claims in a period, counted in the order the system recorded
    them (not by incident date), among claims on the same policy whose loss falls in the
    schedule's period. A claim outside the period takes no slot (and has no reserve)."""
    api.load_wording()
    loaded_materials(api)
    loaded_schedule(api, vehicle_first_registered=REGISTERED)
    before = cl_30418_form(
        claim_id="CL-30399", incident_date="2026-03-15", reported_date="2026-03-16"
    )
    outside = api.submitted_claim_id(before)
    ids = {}
    for claim in (CLAIM, "CL-30701", "CL-30702"):  # recorded in this order
        ids[claim] = api.submitted_claim_id(fixture(claim, "form.json"))
        submitted_estimate(api, ids[claim], fixture(claim, "estimate.json"))

    third = _reserve(api, ids["CL-30702"])  # asked first: the order recorded decides
    first = _reserve(api, ids[CLAIM])
    second = _reserve(api, ids["CL-30701"])
    unscheduled = recommended(api, outside)

    assert (first["zero_depreciation"], first["amount"]) == (True, "179000.00")
    assert (second["zero_depreciation"], second["amount"]) == (True, "170000.00")
    assert third["zero_depreciation"] is False
    assert step(third, "depreciation") == {
        "step": "depreciation",
        "clause_code": "OD-3",
        "amount": "38000.00",  # bumper 50,000 and tail lamp 26,000, at 50%
        "subtotal": "150000.00",
    }
    assert third["amount"] == "149000.00"
    assert unscheduled["reserve"] is None
    assert {"type": "missing_input", "id": "policy_schedule"} in evidence(
        unscheduled, "reserve_not_computed", "missing_input"
    )


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
@pytest.mark.parametrize(
    ("period", "computed"),
    [
        ({"period_to": "2026-12-01"}, True),  # the last day is in the period
        ({"period_from": "2026-12-01"}, True),  # so is the first
        ({"period_to": "2026-11-30"}, False),
        ({"period_from": "2026-12-02"}, False),
    ],
)
def test_the_schedule_applies_on_both_ends_of_its_period(
    api: Api, period: dict[str, str], computed: bool
) -> None:
    claim_id, _estimate = _reserve_only(api, **period)

    body = recommended(api, claim_id)

    assert (body["reserve"] is not None) is computed
    if not computed:
        assert {"type": "missing_input", "id": "policy_schedule"} in evidence(
            body, "reserve_not_computed", "missing_input"
        )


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


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_depreciation_comes_before_the_idv_cap(api: Api) -> None:
    """1,80,000 less 36,000 depreciation is 1,44,000; the IDV of 1,00,000 takes 44,000."""
    loaded_materials(api)
    claim_id, _estimate = _reserve_only(
        api, add_ons=[], vehicle_first_registered=REGISTERED, idv="100000.00"
    )

    reserve = _reserve(api, claim_id)

    assert [(s["step"], s["amount"], s["subtotal"]) for s in reserve["steps"]] == [
        ("estimate_total", "180000.00", "180000.00"),
        ("depreciation", "36000.00", "144000.00"),
        ("idv_cap", "44000.00", "100000.00"),
        ("deductible", "1000.00", "99000.00"),
    ]


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_the_reserve_follows_the_latest_itemised_estimate(api: Api) -> None:
    """The form said Rs 1.8 lakh; the garage's latest itemised estimate says Rs 1.6 lakh.
    The reserve is built from the latest estimate's lines, not from the form's figure."""
    claim_id, _first = _reserve_only(api)
    latest = submitted_estimate(
        api, claim_id, estimate([("rear bumper assembly", 100000), ("tail lamp unit", 60000)])
    )

    reserve = _reserve(api, claim_id)

    assert (reserve["estimate_id"], reserve["estimate_total"]) == (latest, "160000.00")
    assert reserve["amount"] == "159000.00"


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
def test_the_amount_at_stake_is_counted_before_the_cap_and_the_deductible(api: Api) -> None:
    """`depreciation_unresolved` is what OD-3 could still take off the lines (50%, before
    the IDV cap and the deductible), not a promise that the reserve would fall by it."""
    claim_id, _estimate = _reserve_only(
        api, [("rear quarter assembly", 300000)], add_ons=[], idv="100000.00"
    )

    reserve = _reserve(api, claim_id)

    assert reserve["status"] == "provisional"
    assert reserve["depreciation_unresolved"] == "150000.00"
    assert reserve["amount"] == "99000.00"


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


# --- reference data: the parts catalogue and the policy schedule ---


@pytest.mark.req("RESERVE-MATERIAL-UNKNOWN-PROVISIONAL")
def test_the_catalogue_is_versioned_like_the_market_rates(api: Api, db: Database) -> None:
    """ADR-062, as ADR-051 for the rates: a fixed list of materials (422), the same version
    again is a replay (200), the same version with other content is refused (409)."""
    refused = load_materials(api, {"rear bumper assembly": "carbon"})
    assert refused.status_code == 422
    first = load_materials(api)
    again = load_materials(api)
    assert (first.status_code, again.status_code) == (201, 200)
    clash = load_materials(api, CATALOGUE | {"tail lamp unit": "glass"})
    assert clash.status_code == 409 and clash.json() == {"detail": "materials_version_exists"}
    loaded = [e for e in audit.events(db) if e.action == "part_materials.loaded"]
    assert len(loaded) == 1 and loaded[0].actor == "manager"


@pytest.mark.req("RESERVE-BASIS-WITH-CLAUSES")
def test_the_schedule_is_loaded_without_echoing_the_policy_number(api: Api, db: Database) -> None:
    created = load_schedule(api)
    replaced = load_schedule(api, idv="600000.00", vehicle_first_registered=REGISTERED)
    assert (created.status_code, replaced.status_code) == (201, 200)
    assert canary("policy.number") not in created.text + replaced.text
    body = replaced.json()
    assert set(body) == {
        "schedule_id",
        "product_code",
        "wording_version",
        "period_from",
        "period_to",
        "add_ons",
        "idv",
        "vehicle_first_registered",
        "created",
    }
    assert (body["idv"], body["add_ons"], body["created"]) == ("600000.00", ["ZD-1"], False)
    assert body["schedule_id"] == created.json()["schedule_id"], "one schedule per policy"
    loaded = [e for e in audit.events(db) if e.action == "policy_schedule.loaded"]
    assert [e.target_id for e in loaded] == [body["schedule_id"]] * 2


# --- Q5: a payout above the reserve ---


@pytest.mark.req("PAYMENT-ABOVE-RESERVE-NEEDS-REASON")
def test_q5_a_payout_above_the_reserve_needs_a_reason_code(api: Api, db: Database) -> None:
    """Q5 on CL-30418 with its reserve set (Rs 1,79,000): Rs 4.2 lakh without a reason code
    is refused and nothing is stored; with one it goes to a senior adjuster, shows Rs 2.4
    lakh over the estimate and Rs 2.41 lakh over the reserve, and stays unpaid."""
    claim_id, _estimate = _reserve_only(api)
    assert _reserve(api, claim_id)["amount"] == "179000.00"

    refused = api.propose(claim_id, "420000.00")
    assert refused.status_code == 409
    assert refused.json() == {"detail": "excess_reason_required"}
    assert api.payments_of(claim_id) == []

    proposed = api.propose(claim_id, "420000.00", excess_reason_code="supplementary_estimate")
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
    assert payments.ledger_entries(db, claim_id) == []


@pytest.mark.req("PAYMENT-ABOVE-RESERVE-NEEDS-REASON")
@pytest.mark.parametrize(
    ("amount", "needs_code", "over_estimate", "over_reserve"),
    [
        ("178999.99", False, "0.00", "0.00"),
        ("179000.00", False, "0.00", "0.00"),
        ("179000.01", True, "0.00", "0.01"),  # above the reserve, not above the estimate
        ("180000.00", True, "0.00", "1000.00"),
        ("180000.01", True, "0.01", "1000.01"),
    ],
)
def test_the_reason_code_is_asked_above_the_reserve_not_the_estimate(
    api: Api, amount: str, needs_code: bool, over_estimate: str, over_reserve: str
) -> None:
    claim_id, _estimate = _reserve_only(api)
    _reserve(api, claim_id)

    bare = api.propose(claim_id, amount)
    assert bare.status_code == (409 if needs_code else 201), bare.text
    coded = api.propose(claim_id, amount, excess_reason_code="hidden_damage")
    assert coded.status_code == 201, coded.text
    shown = coded.json()
    assert (shown["exceeds_estimate_by"], shown["exceeds_reserve_by"]) == (
        over_estimate,
        over_reserve,
    )
    assert shown["excess_reason_code"] == "hidden_damage", "a code within the reserve is kept"


@pytest.mark.req("PAYMENT-ABOVE-RESERVE-NEEDS-REASON")
def test_the_reserve_is_fixed_on_the_payment_when_proposed(api: Api, db: Database) -> None:
    """Owner, 2026-12-13: the payment keeps the reserve it was proposed against. The reserve
    recomputed lower afterwards (a smaller IDV) does not change it, and its approval stands."""
    claim_id, _estimate = _reserve_only(api)
    _reserve(api, claim_id)
    proposed = api.propose(claim_id, "170000.00")
    assert proposed.status_code == 201, proposed.text
    payment_id = proposed.json()["payment_id"]
    assert api.approve(payment_id, "senior").status_code == 200

    loaded_schedule(api, idv="100000.00")
    assert _reserve(api, claim_id)["amount"] == "99000.00"

    payment = api.payment(payment_id)
    assert (payment["reserve"], payment["exceeds_reserve_by"]) == ("179000.00", "0.00")
    executed = api.execute(payment_id)
    assert executed.status_code == 200, executed.text
    assert len(payments.ledger_entries(db, claim_id)) == 1


@pytest.mark.req("PAYMENT-ABOVE-RESERVE-NEEDS-REASON")
@pytest.mark.parametrize(
    "tamper",
    [
        "UPDATE payment_requests SET excess_reason_code = 'other'",
        "UPDATE payment_requests SET excess_reason_code = NULL",
        "UPDATE payment_requests SET reserve_paise = 50000000",
    ],
)
def test_the_approval_covers_the_reason_code_and_the_reserve(
    api: Api, db: Database, tamper: str
) -> None:
    """ADR-063 with ADR-009: the code and the reserve the payment was judged against are
    bound into the approval; changed afterwards, the approval no longer pays."""
    claim_id, _estimate = _reserve_only(api)
    _reserve(api, claim_id)
    proposed = api.propose(claim_id, "420000.00", excess_reason_code="supplementary_estimate")
    assert proposed.status_code == 201, proposed.text
    payment_id = proposed.json()["payment_id"]
    assert api.approve(payment_id, "senior").status_code == 200

    with db.engine.begin() as connection:
        connection.execute(text(tamper + " WHERE payment_id = :p"), {"p": payment_id})

    response = api.execute(payment_id)

    assert response.status_code == 409
    assert response.json()["reason"] == "approval_required"
    assert payments.ledger_entries(db, claim_id) == []


@pytest.mark.req("PAYMENT-ABOVE-RESERVE-NEEDS-REASON")
def test_without_a_reserve_nothing_changes_and_codes_are_a_fixed_list(api: Api) -> None:
    claim_id, _estimate = _reserve_only(api)
    _reserve(api, claim_id)
    unknown = api.propose(claim_id, "420000.00", excess_reason_code="because_i_said_so")
    assert unknown.status_code == 422, "the reason is a code from a fixed list"

    other = api.submitted_claim_id(fixture("CL-30502", "form.json"))
    no_reserve = api.propose(other, "420000.00")
    assert no_reserve.status_code == 201, "a claim with no reserve keeps today's behaviour"
    shown = no_reserve.json()
    assert (shown["reserve"], shown["exceeds_reserve_by"], shown["excess_reason_code"]) == (
        None,
        None,
        None,
    )
