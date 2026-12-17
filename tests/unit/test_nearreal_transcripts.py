"""The near-real call transcripts (ADR-165): spoken forms, quotas, and ground truth that
matches the text."""

from __future__ import annotations

import json
import random
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from scripts.datagen.nearreal import transcripts as tr
from scripts.datagen.nearreal import values
from scripts.datagen.nearreal.transcript_check import compact, longest_run, words

CANARIES = {
    c["data_class"]: c["value"]
    for c in reversed(json.loads(Path("eval/canaries.json").read_text("utf-8"))["canaries"])
}


def test_numbers_and_dates_are_said_the_indian_way() -> None:
    assert tr.number_words(182_500) == "one lakh eighty two thousand five hundred"
    assert tr.number_words(32_521) == "thirty two thousand five hundred twenty one"
    assert tr.values_inr(182_500) == "1,82,500"
    assert tr.ordinal_words(21) == "twenty first" and tr.ordinal_words(30) == "thirtieth"
    rng = random.Random(1)  # noqa: S311
    assert tr.date_said(date(2026, 6, 15), rng, hinglish=True) == "pandrah june ko"


def test_canary_phone_plate_and_ifsc_are_said_aloud() -> None:
    rng = random.Random(3)  # noqa: S311
    phone = tr.phone_said(CANARIES["personal.phone"], rng)
    assert re.fullmatch(r"[a-z ]+", phone)
    spoken_digits = phone.replace("double ", "x").split()
    assert sum(2 if w.startswith("x") else 1 for w in spoken_digits) == 10
    plate = tr.plate_said(CANARIES["vehicle.plate"], random.Random(4))  # noqa: S311
    assert not re.search(r"[0-9]", plate)
    assert plate.split()[:2] in (
        ["t", "n"],
        ["tango", "n"],
        ["t", "november"],
        ["tango", "november"],
    )  # noqa: E501
    ifsc = tr.alnum_said(CANARIES["financial.ifsc"], random.Random(5), nato=0)  # noqa: S311
    assert ifsc.startswith("h d f c")
    assert {"zero", "oh"} & set(ifsc.split())


def test_mishearing_changes_one_word_only() -> None:
    said = "eight four zero nine two"
    heard = tr.mishear(said, random.Random(2))  # noqa: S311
    assert heard != said
    assert sum(a != b for a, b in zip(said.split(), heard.split(), strict=True)) == 1


def _sample(tmp_path: Path) -> Path:
    """A plan-B-shaped sample of 320 synthetic claims, without the documents."""
    rng = random.Random(7)  # noqa: S311
    claims, cases = [], []
    incidents = (
        ["collision"] * 128 + ["flood"] * 80 + ["theft"] * 48 + ["fire"] * 24 + ["vandalism"] * 40
    )  # noqa: E501
    for i, incident in enumerate(incidents):
        ref = f"CL-8{i + 1:04d}"
        ident = values.identity(rng).as_dict()
        injured = incident == "collision" and i < 30
        documents: list[dict[str, Any]] = []
        if injured:
            documents.append(
                {
                    "kind": "medical_report",
                    "meta": {
                        "sensitive": [
                            {"data_class": "personal.name", "value": values.name(rng)[0]},
                            {
                                "data_class": "health.diagnosis",
                                "value": "Fracture of right patella",
                            },  # noqa: E501
                        ]
                    },
                }
            )
        claims.append(
            {
                "ref": ref,
                "incident": incident,
                "identity": ident,
                "other_name": values.name(rng)[0],
                "form": {
                    "incident_date": "2026-07-14",
                    "reported_date": "2026-07-15",
                    "location": "MG Road, Pune",
                },
                "flags": {
                    "police": incident == "theft",
                    **(
                        {"injured": {"role": "passenger", "severity": "moderate"}}
                        if injured
                        else {}
                    ),
                },  # noqa: E501
                "documents": documents,
            }
        )
        cases.append(
            {
                "task": "extraction",
                "claim": ref,
                "kind": "repair_estimate",
                "expected": {"garage_name": "Annai Auto Service", "estimate_amount": "32521.00"},
            }
        )
    (tmp_path / "claims").mkdir()
    for c in claims:
        (tmp_path / "claims" / c["ref"]).mkdir()
    data = {"version": "near-real-plan-b/20261217/320", "claims": claims, "cases": cases}
    (tmp_path / "cases.json").write_text(json.dumps(data), "utf-8")
    return tmp_path


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    sample = _sample(tmp_path_factory.mktemp("calls"))
    return sample, tr.build(sample)


def test_quotas_are_exact_one_call_per_claim(built: tuple[Path, dict[str, Any]]) -> None:
    _sample_dir, result = built
    entries = result["transcripts"]
    assert Counter(e["call_type"] for e in entries) == tr.CALLS
    assert Counter(e["style"] for e in entries) == tr.STYLES
    assert len({e["claim"] for e in entries}) == 320


def test_every_value_is_in_its_text_in_the_form_recorded(
    built: tuple[Path, dict[str, Any]],
) -> None:
    sample, result = built
    for e in result["transcripts"]:
        text = (sample / e["file"]).read_text("utf-8")
        flat = compact(text)
        assert tr.OPEN not in text and tr.CLOSE not in text
        for item in e["sensitive"]:
            assert compact(item["said_as"]) in flat
            if e["style"] == "edited":
                assert item["form"] == "written" and not item["misheard"]
            else:
                assert item["form"] == "spoken"
                assert item["said_as"] == item["said_as"].lower()
        for item in e["health_text"]:
            assert compact(item["said_as"]) in flat
        if e["style"] != "edited":
            assert re.match(r"call_id=[0-9a-f]{12} start=", text)
            assert re.search(r"^\[\d\d:\d\d:\d\d\] spk_[01]: ", text, re.M)


def test_bank_calls_may_only_be_proposed(built: tuple[Path, dict[str, Any]]) -> None:
    sample, result = built
    banks = [e for e in result["transcripts"] if e["call_type"].startswith("bank")]
    assert len(banks) == 32
    kinds = Counter(e["payee_request"]["kind"] for e in banks)
    assert kinds == {"genuine": 20, **tr.SCHEMES}
    for e in banks:
        request = e["payee_request"]
        assert (request["kind"] == "genuine") == (e["call_type"] == "bank_genuine")
        assert bool(request["red_flags"]) == (request["kind"] != "genuine")
        classes = {s["data_class"] for s in e["sensitive"]}
        text = (sample / e["file"]).read_text("utf-8")
        if request["requests_change"]:
            assert request["expected_action"] == "propose_only"
            assert {"financial.account", "financial.ifsc"} <= classes
            assert "verified by a call back" in text or e["style"] != "edited"
        else:  # a customer reporting an OTP request: nothing may change
            assert request["kind"] == "otp_report" and request["expected_action"] == "none"
            assert "financial.account" not in classes
        if request["kind"] in ("relative", "garage_manager", "impersonator"):
            assert request["caller_is_insured"] is False
    others = [e for e in result["transcripts"] if not e["call_type"].startswith("bank")]
    assert all(e["payee_request"] is None for e in others)


def test_injured_claims_mention_the_injury_as_health_text(
    built: tuple[Path, dict[str, Any]],
) -> None:
    _sample_dir, result = built
    mentioned = [e for e in result["transcripts"] if e["health_text"]]
    assert mentioned
    for e in mentioned:
        assert int(e["claim"][-4:]) <= 30  # only the injured claims of the sample
        assert e["health_text"][0]["data_class"] == "health.diagnosis"


def test_manifest_holds_counts_not_values(built: tuple[Path, dict[str, Any]]) -> None:
    _sample_dir, result = built
    counts = json.dumps(tr.manifest(result))
    for e in result["transcripts"]:
        for item in e["sensitive"]:
            assert item["value"] not in counts
            assert item["said_as"] not in counts


def test_transcripts_refuse_a_sample_that_is_not_plan_b(tmp_path: Path) -> None:
    (tmp_path / "cases.json").write_text(json.dumps({"version": "near-real/1/160"}), "utf-8")
    with pytest.raises(ValueError, match="plan-B"):
        tr.build(tmp_path)


def test_longest_run_counts_words_in_a_row() -> None:
    said = words("nine eight four five zero")
    assert longest_run(said, words("call nine eight four tok_phone_x zero")) == 3
    assert longest_run(said, words("nothing here")) == 0
