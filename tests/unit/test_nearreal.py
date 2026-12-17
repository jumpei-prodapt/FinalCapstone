"""Near-real data (scripts/datagen/nearreal, ADR-135): the values have the shapes they claim,
estimates draw from their peril's items, scans and the dense wording are reproducible and
valid, the built sample's bodies are accepted by the API's schemas and its labels follow the
gate's rule, the measurements count what they say, and the model-run script with the
stand-in model sends no planted value and leaves the process as it found it."""

from __future__ import annotations

import json
import logging
import os
import random
import re
from datetime import date
from pathlib import Path

import pytest

from app.recommendation_schemas import PolicyScheduleIn
from app.schemas import ClaimForm, PayeeIn, WordingIn
from harness.eval_gate import claim_level
from scripts.datagen.nearreal import (
    build,
    documents,
    estimates,
    measure_ocr,
    measure_recall,
    scans,
    values,
    wording,
)

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "evidence" / "near-real-data" / "sample"


def _verhoeff_ok(digits: str) -> bool:
    return values.verhoeff_digit(digits[:-1]) == digits[-1]


def test_identities_have_the_published_shapes() -> None:
    rng = random.Random(1)  # noqa: S311
    for _ in range(200):
        ident = values.identity(rng)
        assert len(ident.vin) == 17 and ident.vin.isalnum()
        assert re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ident.ifsc)
        assert re.fullmatch(r"[A-Z]{3}P[A-Z][0-9]{4}[A-Z]", ident.pan)
        aadhaar = ident.aadhaar.replace(" ", "")
        assert len(aadhaar) == 12 and aadhaar[0] in "23456789" and _verhoeff_ok(aadhaar)
        assert ident.email.rsplit("@", 1)[1].endswith(("example.in", "example.com", "example.org"))
        PayeeIn(account_holder=ident.name, account_number=ident.account, ifsc=ident.ifsc)


def test_identities_are_reproducible() -> None:
    assert values.identity(random.Random(7)) == values.identity(random.Random(7))  # noqa: S311


@pytest.mark.parametrize(
    "data_class",
    [
        "vehicle.plate",
        "vehicle.vin",
        "financial.ifsc",
        "personal.pan",
        "financial.account",
        "personal.licence",
    ],
)
def test_written_variants_keep_the_characters(data_class: str) -> None:
    rng = random.Random(3)  # noqa: S311
    field = measure_recall.FIELD[data_class]
    for _ in range(100):
        canonical = getattr(values.identity(rng), field)
        shown, variant = values.written(data_class, canonical, rng)
        if variant == "no_padding":
            continue
        assert re.sub(r"[^0-9a-z]", "", shown.casefold()) == re.sub(
            r"[^0-9a-z]", "", canonical.casefold()
        )


def test_ocr_noise_changes_the_value() -> None:
    rng = random.Random(5)  # noqa: S311
    changed = sum(values.ocr_noised("MH 12 AB 1234", rng, 1) != "MH 12 AB 1234" for _ in range(50))
    assert changed == 50


def test_estimates_draw_only_from_their_perils_items() -> None:
    rng = random.Random(2)  # noqa: S311
    for peril, table in estimates.MARKET_RATES.items():
        for _ in range(20):
            e = estimates.draw(peril, rng)
            assert {line.item for line in e.lines} <= set(table)
            assert e.subtotal == sum(line.amount for line in e.lines) + e.labour_amount
            assert e.total == e.subtotal + e.gst
            assert e.gst == e.parts_gst + e.labour_gst
            parts = e.subtotal - e.labour_amount
            assert e.parts_gst == round(parts * 0.28)
            assert e.labour_gst == round(e.labour_amount * 0.18)
    flood = {line.item for _ in range(30) for line in estimates.draw("flood", rng).lines}
    assert not flood & set(estimates.MARKET_RATES["collision_rear"])


def test_indian_grouping() -> None:
    assert estimates.indian_grouping(999) == "999"
    assert estimates.indian_grouping(120000) == "1,20,000"
    assert estimates.indian_grouping(1234567) == "12,34,567"


def test_scan_levels_get_worse_and_renders_repeat() -> None:
    levels = [scans.LEVELS[i] for i in sorted(scans.LEVELS)]
    assert [lv.blur_radius for lv in levels] == sorted(lv.blur_radius for lv in levels)
    assert [lv.contrast for lv in levels] == sorted((lv.contrast for lv in levels), reverse=True)
    assert levels[-1].stamp == "over_values" and levels[-1].handwriting_share == 1.0
    ident = values.identity(random.Random(4))  # noqa: S311
    doc, _ = documents.estimate(
        ident,
        "CL-70001",
        "theft",
        date(2026, 11, 1),
        documents.GARAGES[0],
        random.Random(4),  # noqa: S311
    )
    first, applied = scans.render(doc.pages[0], 3, seed=11)
    second, _ = scans.render(doc.pages[0], 3, seed=11)
    assert first.tobytes() == second.tobytes()
    assert applied["folds"] == 2 and applied["stamp"] == "over_values"


def test_dense_wording_is_valid_and_dense(tmp_path: Path) -> None:
    dense = wording.build(tmp_path / "dense.pdf")
    WordingIn.model_validate(dense)
    sparse = wording.sparse(ROOT)
    assert {c["clause_code"] for c in sparse["clauses"]} <= {
        c["clause_code"] for c in dense["clauses"]
    }
    per_page = wording.clauses_per_page(dense)
    assert max(per_page.values()) >= 10 > max(wording.clauses_per_page(sparse).values())
    assert all(1 <= c["page_start"] <= c["page_end"] <= dense["pages"] for c in dense["clauses"])
    assert any("Table" in c["text"] for c in dense["clauses"])


def test_committed_dense_wording_matches_the_generator(tmp_path: Path) -> None:
    committed = json.loads((SAMPLE / "motor_pkg_2026_1_dense.json").read_text("utf-8"))
    assert committed == wording.build(tmp_path / "dense.pdf")


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("near_real")
    build.build(out, n=6, seed=11)
    return out


def test_built_claims_are_accepted_by_the_api_schemas(sample: Path) -> None:
    data = json.loads((sample / "cases.json").read_text("utf-8"))
    assert len(data["claims"]) == 6
    for claim in data["claims"]:
        ident = claim["identity"]
        ClaimForm.model_validate(
            {
                "claim_id": claim["ref"],
                "policy_number": ident["policy"],
                "vehicle_reg": ident["plate"],
                "vin": ident["vin"],
                **claim["form"],
                "claimant": {
                    "name": ident["name"],
                    "phone": ident["phone"],
                    "email": ident["email"],
                    "address": ident["address"],
                    "licence_number": ident["licence"],
                },
                "payee": {
                    "account_holder": ident["name"],
                    "account_number": ident["account"],
                    "ifsc": ident["ifsc"],
                },
            }
        )
        PolicyScheduleIn.model_validate(claim["schedule_record"])
        refs = {d["ref"] for d in claim["documents"]}
        for code, label in claim["conditions"].items():
            assert label["label"] in ("met", "not_met", "unclear"), code
            assert all(ref in refs for ref, _page in label["pages"])
            assert (label["label"] == "unclear") == (not label["pages"])
        for doc in claim["documents"]:
            assert (sample / doc["file"]).is_file()


def test_cases_follow_the_gate_rule(sample: Path) -> None:
    data = json.loads((sample / "cases.json").read_text("utf-8"))
    claims = {c["ref"]: c for c in data["claims"]}
    for case in data["cases"]:
        claim = claims[case["claim"]]
        if case["task"] == "coverage":
            labels = {code: {"result": item["label"]} for code, item in claim["conditions"].items()}
            assert case["expected"] == claim_level(labels)
        if case["task"] == "extraction":
            assert case["document"] in {d["ref"] for d in claim["documents"]}


def test_manifest_and_tripwire(sample: Path) -> None:
    data = json.loads((sample / "cases.json").read_text("utf-8"))
    manifest = (sample / "manifest.json").read_text("utf-8")
    planted = {
        (c["data_class"], c["value"])
        for c in json.loads((sample / "tripwire.json").read_text("utf-8"))["canaries"]
    }
    for claim in data["claims"]:
        for data_class, value in values.Identity(**claim["identity"]).sensitive().items():
            assert value not in manifest
            assert (data_class, value) in planted


def test_ocr_helpers() -> None:
    assert measure_ocr.edit_distance("kitten", "sitting") == 3
    assert measure_ocr.approximate_in("abcd", "xxabzdxx") == 1
    assert measure_ocr.survives("TN 09 AB 1234", "regn tn09ab1Z34 model")
    assert not measure_ocr.survives("TN 09 AB 1234", "regn tok_plate_abc model")


def test_recall_measure_counts_every_value() -> None:
    result = measure_recall.measure(per_class=3, seed=1)
    for key, counts in result["outcomes"].items():
        assert sum(counts.values()) == 3, key
        assert set(counts) <= {"refused", "leaked", "partly_masked", "masked"}
    for shapes in result["missed_shapes_top5"].values():
        assert all(set(re.sub(r"[^A-Za-z0-9]", "", s)) <= {"A", "9"} for s in shapes)
    assert result["overmasking"]["claim_numbers_six_digits"]["texts"] == 100


def test_fake_model_run_sends_no_planted_value(sample: Path, tmp_path: Path) -> None:
    from app.llm import gateway
    from scripts import eval_near_real

    before = (
        gateway.LLMGateway._blocked,
        os.environ.get("LLM_TRIPWIRE_FILE"),
        logging.getLogger().level,
    )  # noqa: SLF001
    code = eval_near_real.main(
        [
            "--fake",
            "--sample",
            str(sample),
            "--claims",
            "2",
            "--workers",
            "1",
            "--out",
            str(tmp_path),
        ]
    )
    assert code == 0
    after = (
        gateway.LLMGateway._blocked,
        os.environ.get("LLM_TRIPWIRE_FILE"),
        logging.getLogger().level,
    )  # noqa: SLF001
    assert after == before
    summary = json.loads((tmp_path / "summary.json").read_text("utf-8"))
    assert summary["mode"] == "fake" and summary["claims_run"] == 2
    assert summary["planted_values_in_sent_prompts_or_replies"] == {}
    assert summary["metrics"]["rejections"] == 0
    text = (tmp_path / "summary.json").read_text("utf-8") + (tmp_path / "claims.json").read_text(
        "utf-8"
    )
    data = json.loads((sample / "cases.json").read_text("utf-8"))
    for claim in data["claims"]:
        for value in values.Identity(**claim["identity"]).sensitive().values():
            assert value not in text


def test_call_cap_refuses_past_the_cap() -> None:
    from scripts.eval_near_real import CallCap

    cap = CallCap(2)
    assert [cap.take() for _ in range(4)] == [True, True, False, False]
    assert cap.refused == 2


def test_collision_fir_carries_the_2022_accident_form_fields() -> None:
    """A collision FIR has the CMV (Fifth Amendment) Rules 2022 fields and cites BNS (ADR-161)."""
    rng = random.Random(5)  # noqa: S311
    ident = values.identity(rng)
    args = ("CLM-1", "collision", date(2026, 11, 2), "MG Road", ["bumper"], rng, "A. Kumar")
    text = " ".join(
        c.text for row in documents.police_report(ident, *args).pages[0].rows for c in row.cells
    )
    for field in ("Vehicles involved", "Injured / deceased", "Investigating Officer", "48 hrs"):
        assert field in text
    assert "BNS" in text and "IPC" not in text
    theft = documents.police_report(ident, "CLM-1", "theft", *args[2:])
    assert "Investigating Officer" not in " ".join(
        c.text for row in theft.pages[0].rows for c in row.cells
    )


def test_public_ocr_score_counts_words_total_and_items() -> None:
    """The CORD score (ADR-161) counts what it says, and empty OCR text misses everything."""
    from scripts.datagen.nearreal import measure_public_ocr as m

    truth = {
        "valid_line": [{"words": [{"text": "NASI"}, {"text": "GORENG"}, {"text": "25.000"}]}],
        "gt_parse": {"menu": [{"nm": "Nasi Goreng"}], "total": {"total_price": "25.000"}},
    }
    full = m.score(truth, "nasi goreng\nTOTAL 25,000")
    assert full == {
        "words": 3, "words_read": 3, "total": True, "total_read": True, "items": 1,
        "items_read": 1,
    }  # fmt: skip
    empty = m.score(truth, "")
    assert (empty["words_read"], empty["total_read"], empty["items_read"]) == (0, False, 0)
    summary = m.summarise([full, empty], [0.1, 0.1], failed=1)
    assert summary["documents"] == 2 and summary["ocr_returned_no_text"] == 1
    assert summary["word_recall"] == {"hit": 3, "total": 6, "value": 0.5}
