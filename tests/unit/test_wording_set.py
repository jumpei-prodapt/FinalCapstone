"""The ten synthetic wordings, their policies and the claims that test them (ADR-104, ADR-112,
ADR-113): read from the committed fixtures, which test_datagen keeps equal to the generator."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader

from app import reserve
from app.schemas import POLICY_CLAUSE_PATTERN, ClaimForm, WordingIn
from scripts.datagen.common import PLACEHOLDER, fill
from scripts.datagen.wording_claims import POLICY_NS
from scripts.datagen.wordings import PERIL_NAMES
from tests.support.forms import CANARIES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
INDEX: list[dict[str, Any]] = json.loads((FIXTURES / "reference/wordings.json").read_text())
FIRST = ("MOTOR-PKG", "2026.1")
PERILS = {f"OD-2.{n}" for n in range(1, 8)}
CONTRACTS: list[dict[str, Any]] = json.loads((FIXTURES / "contracts.json").read_text())
CLAIMS = sorted(p for p in (FIXTURES / "wording_claims").iterdir() if p.is_dir())
LABELS: dict[str, dict[str, Any]] = json.loads(
    (FIXTURES / "labels/gt_coverage_wordings.json").read_text()
)
# Indian general insurers whose public wordings were read as sources (ADR-112) and others:
# none of their names may appear in the synthetic text.
INSURERS = re.compile(
    r"raheja|qbe|iffco|tokio|sompo|bajaj|allianz|icici|lombard|new india|oriental|"
    r"united india|national insurance|hdfc|ergo|tata|aig|reliance|royal sundaram|"
    r"cholamandalam|digit|acko|kotak|sbi general|future generali|liberty|magma|shriram|"
    r"navi|zuno|universal",
    re.IGNORECASE,
)


CANARIES_BY_CLASS: dict[str, list[str]] = defaultdict(list)
for _canary in CANARIES:
    CANARIES_BY_CLASS[_canary.data_class].append(_canary.value)


def _wording(entry: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / entry["file"]).read_text())
    return data


WORDINGS = {(e["product_code"], e["version"]): _wording(e) for e in INDEX}


def _codes(key: tuple[str, str]) -> set[str]:
    return {c["clause_code"] for c in WORDINGS[key]["clauses"]}


def test_ten_wordings_each_valid_and_on_their_pages() -> None:
    assert len(WORDINGS) == 10 and len(INDEX) == 10
    assert len({key[0] for key in WORDINGS}) == 9, "nine products, one with a revision"
    for entry in INDEX:
        wording = WordingIn.model_validate(_wording(entry))
        pdf = PdfReader(FIXTURES / entry["file"].replace(".json", ".pdf"))
        pages = [page.extract_text() for page in pdf.pages]
        assert len(pages) == wording.pages, entry["file"]
        for clause in wording.clauses:
            assert re.fullmatch(POLICY_CLAUSE_PATTERN, clause.clause_code)
            page = pages[clause.page_start - 1]
            assert f"{clause.clause_code}  {clause.title}" in page, (entry["file"], clause)


def test_the_first_wording_is_the_one_every_v1_claim_cites() -> None:
    assert INDEX[0] == {
        "file": "policy/motor_package_2026_1.json",
        "product_code": "MOTOR-PKG",
        "version": "2026.1",
        "effective_from": "2026-04-01",
        "effective_to": None,
    }
    assert "DF-3" not in _codes(FIRST)


def test_df3_in_every_new_wording_and_perils_only_where_insured() -> None:
    for key, wording in WORDINGS.items():
        if key == FIRST:
            continue
        codes = _codes(key)
        assert "DF-3" in codes, key
        df3 = next(c["text"] for c in wording["clauses"] if c["clause_code"] == "DF-3")
        perils = codes & PERILS
        for code in perils:  # named in plain words, by code or within a range of codes
            assert code in df3 or "OD-2.1 to OD-2.7" in df3, (key, code)
            assert PERIL_NAMES[code] in df3, (key, code)
        if key[0] == "PC-FT":
            assert perils == {"OD-2.2", "OD-2.3"}
            assert "does not insure" in df3 and "flood" in df3 and "collision" in df3
        elif key[0] == "PC-TL":
            assert perils == set() and "partial" in df3
        else:
            assert perils == PERILS, key


def test_a_code_means_the_same_in_every_new_wording() -> None:
    """Titles of perils, exclusions and add-ons agree across wordings (ADR-104); a section
    prefix (four-section wordings) is the only difference allowed on the others."""
    titles: dict[str, set[str]] = defaultdict(set)
    for key, wording in WORDINGS.items():
        if key == FIRST:
            continue
        for clause in wording["clauses"]:
            titles[clause["clause_code"]].add(clause["title"].split(": ", 1)[-1].casefold())
    for code, seen in titles.items():
        if code == "OD-1":  # what we pay vs total loss only (PC-TL)
            continue
        if code == "TP-2":  # occupants (car) vs pillion riders (two-wheeler)
            assert len(seen) == 2
            continue
        assert len(seen) == 1, (code, seen)


def test_exclusion_ex2_is_bought_back_only_by_an_add_on_the_wording_offers() -> None:
    for key, wording in WORDINGS.items():
        clauses = {c["clause_code"]: c for c in wording["clauses"]}
        buy_back = {code for code in ("EP-1", "EVB-1") if code in clauses["EX-2"]["text"]}
        assert buy_back <= set(clauses), key


def test_no_insurer_is_named_in_any_wording_or_document() -> None:
    texts = [p for p in (FIXTURES / "policy").glob("*.json")]
    # Forms hold the canary payee, whose bank code is a real one: they are not wording text.
    texts += [p for p in (FIXTURES / "wording_claims").rglob("*.json") if p.name != "form.json"]
    texts += [FIXTURES / "claims/CL-30704/schedule.json"]
    for path in texts:
        found = INSURERS.search(path.read_text()) is not None
        assert not found, path.relative_to(FIXTURES).as_posix()


def test_every_wording_has_a_policy_and_every_policy_a_wording() -> None:
    assert CONTRACTS[0]["policy_number"] == CANARIES_BY_CLASS["policy.number"][0]
    assert "vehicle_first_registered" not in CONTRACTS[0], "the v1 entry is unchanged"
    named = {(c["product_code"], c["wording_version"]) for c in CONTRACTS}
    assert named == set(WORDINGS)
    for contract in CONTRACTS:
        key = (contract["product_code"], contract["wording_version"])
        offered = {c["clause_code"] for c in WORDINGS[key]["clauses"] if c["kind"] == "add_on"}
        assert set(contract["add_ons"]) <= offered, contract["policy_number"]
        effective = next(e for e in INDEX if (e["product_code"], e["version"]) == key)
        assert contract["period_from"] >= effective["effective_from"], key


def test_policy_numbers_are_placeholders_two_to_thirteen() -> None:
    numbers = [c["policy_number"] for c in CONTRACTS[1:]]
    assert numbers == [f"{{{{policy.number#{n}}}}}" for n in range(2, 14)]
    assert list(POLICY_NS) == list(range(2, 14))


def test_every_reserve_rule_cites_clauses_its_wording_has() -> None:
    for key, rule in reserve.WORDING_RULES.items():
        assert rule.clauses <= _codes(key), key
        kind = "two_wheeler" if key[0].startswith("TW-") else "car"
        assert rule.deductible_paise == (50_000 if kind == "two_wheeler" else 100_000)
    assert set(WORDINGS) - set(reserve.WORDING_RULES) == {("PC-TL", "2026.1")}


def _meta(claim: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((claim / "claim_meta.json").read_text())
    return data


def test_wording_claims_are_valid_forms_on_their_own_policy() -> None:
    known = {canary.value for canary in CANARIES}
    by_number = {c["policy_number"]: c for c in CONTRACTS}
    assert len(CLAIMS) == 18
    for claim in CLAIMS:
        form = ClaimForm.model_validate_json((claim / "form.json").read_text())
        meta = _meta(claim)
        contract = by_number[form.policy_number]
        assert form.policy_number != CONTRACTS[0]["policy_number"], "v1 policy untouched"
        assert (meta["product_code"], meta["wording_version"]) == (
            contract["product_code"],
            contract["wording_version"],
        )
        values = [form.vehicle_reg, form.vin, *form.claimant.model_dump().values()]
        values += [str(v) for v in form.payee.model_dump().values()]
        assert set(values) <= known, claim.name
        estimate = json.loads((claim / "estimate.json").read_text())
        assert f"{estimate['total']}.00" == str(form.estimate_amount)


def test_documents_carry_placeholders_and_name_the_cover() -> None:
    by_number = {c["policy_number"]: c for c in CONTRACTS}
    for claim in CLAIMS:
        meta = _meta(claim)
        schedule = json.loads((claim / "schedule.json").read_text())
        text = "\n".join(schedule["pages"][0]["lines"])
        contract = by_number[meta["policy_number"]]
        assert meta["policy_number"] in text and meta["product_code"] in text
        for code in contract["add_ons"]:
            assert code in text
        if not contract["add_ons"]:
            assert "Add-ons: none." in text
        assert ("police_report" in meta["documents"]) == (claim / "police_report.json").exists()
        for path in claim.glob("*.json"):
            if path.name != "form.json":
                assert not any(v in path.read_text() for v in CANARIES_BY_CLASS["policy.number"])
    cl_30704 = json.loads((FIXTURES / "claims/CL-30704/schedule.json").read_text())
    text = "\n".join(cl_30704["pages"][0]["lines"])
    assert "Add-ons: ZD-1 zero depreciation." in text and "EP-1" not in text


def test_labels_follow_their_conditions_and_cover_each_peril() -> None:
    assert set(LABELS) == {claim.name for claim in CLAIMS}
    outcomes: dict[str, set[str]] = defaultdict(set)
    for claim in CLAIMS:
        label = LABELS[claim.name]
        conditions = set(label["conditions"].values())
        expected = (
            "not_met"
            if "not_met" in conditions
            else ("unclear" if "unclear" in conditions else "met")
        )
        assert label["gt_coverage"] == expected, claim.name
        form = json.loads((claim / "form.json").read_text())
        outcomes[form["incident_type"]].add(label["gt_coverage"])
        key = (_meta(claim)["product_code"], _meta(claim)["wording_version"])
        assert label["clause_code"] in _codes(key), claim.name
        if "peril_insured" in label["conditions"]:
            assert label["clause_code"] == "DF-3"
    for peril in ("flood", "fire", "theft", "vandalism"):
        assert outcomes[peril] == {"met", "not_met", "unclear"}, peril


def test_adr104_coverage_of_products_and_the_revision_date() -> None:
    products = {_meta(claim)["product_code"] for claim in CLAIMS}
    assert {"PC-FT", "PC-EV", "PC-SAOD", "TW-PKG"} <= products
    late = [
        claim.name
        for claim in CLAIMS
        if (_meta(claim)["product_code"], _meta(claim)["wording_version"]) == ("TW-PKG", "2026.1")
        and json.loads((claim / "form.json").read_text())["incident_date"] >= "2026-12-15"
    ]
    assert late, "a TW-PKG 2026.1 loss after the revision date"


@pytest.mark.parametrize(
    ("text", "filled"),
    [
        ("{{policy.number}}", "A"),
        ("no {{policy.number#2}} here", "no B here"),
        ("{{policy.number#3}}", None),
        ("{{personal.name}} and {{policy.number#2}}", "N and B"),
    ],
)
def test_fill_takes_the_nth_canary_or_none(text: str, filled: str | None) -> None:
    canaries = {"policy.number": ["A", "B"], "personal.name": ["N"]}
    assert fill(text, canaries) == filled
    assert PLACEHOLDER.search(text)
