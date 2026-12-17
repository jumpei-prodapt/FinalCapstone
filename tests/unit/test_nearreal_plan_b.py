"""Plan B of the near-real data (ADR-164): 1,000 documents on 320 claims with fixed
per-kind quotas and scan shares, 120 synthetic medical documents on injured collision
claims, consistent with the app's medical handling (ADR-072), and the leak check's
matching. No files are rendered here (the full build takes about a minute)."""

from __future__ import annotations

import random
from collections import Counter
from datetime import date

import pytest

from scripts.datagen.nearreal import build, documents, medical, values
from scripts.datagen.nearreal.medical_leak_check import compact, found


def _planned() -> list[tuple[str, build.Assign]]:
    return build.plan_b(build.PLAN_B_CLAIMS, random.Random(build.PLAN_B_SEED))  # noqa: S311


def test_plan_b_assignment_meets_every_quota() -> None:
    planned = _planned()
    counts = Counter()
    for _incident, a in planned:
        counts["repair_estimate"] += 1
        counts["repair_invoice"] += a.invoice
        counts["police_report"] += a.police
        counts["driving_licence"] += a.licence
        counts["policy_schedule"] += a.schedule
        counts["medical_report"] += len(a.medical)
    assert dict(counts) == build.PLAN_B_QUOTA
    assert sum(counts.values()) == 1000


def test_medical_documents_only_on_injured_collisions_with_a_fir() -> None:
    subtypes: Counter[str] = Counter()
    for incident, a in _planned():
        if not a.medical:
            continue
        assert incident == "collision" and a.police
        assert a.medical[0] == "medico_legal_certificate"
        assert len(set(a.medical)) == len(a.medical)
        if "disability_certificate" in a.medical:
            assert a.severity == "severe"
        if a.severity == "minor":
            assert "discharge_summary" not in a.medical
        subtypes.update(a.medical)
    assert subtypes == Counter(
        medico_legal_certificate=30,
        discharge_summary=28,
        hospital_final_bill=28,
        pharmacy_bill=14,
        medical_fitness_certificate=14,
        disability_certificate=6,
    )


def test_plan_b_refuses_another_claim_count() -> None:
    with pytest.raises(ValueError, match="320"):
        build.plan_b(100, random.Random(1))  # noqa: S311


def test_format_plan_gives_each_kind_its_scan_share_evenly_over_l1_to_l3() -> None:
    plan = build.FormatPlan(build.PLAN_B_SCAN_SHARE)
    taken = {kind: [plan.take(kind) for _ in range(n)] for kind, n in build.PLAN_B_QUOTA.items()}
    for kind, items in taken.items():
        scans = [level for fmt, level in items if fmt == "scan"]
        assert len(scans) == round(len(items) * build.PLAN_B_SCAN_SHARE[kind])
        assert all(level is None for fmt, level in items if fmt == "text_pdf")
        if scans:
            per_level = Counter(scans)
            assert set(per_level) == {1, 2, 3}
            assert max(per_level.values()) - min(per_level.values()) <= 1


def _case(severity: str, seed: int = 4) -> medical.Case:
    rng = random.Random(seed)  # noqa: S311
    return medical.case(
        "Canary Patient", "passenger", "Pune", date(2026, 9, 1), severity, "Kothrud", rng
    )


@pytest.mark.parametrize("severity", ["minor", "moderate", "severe"])
def test_every_medical_document_is_declared_never_extracted_and_lists_its_values(
    severity: str,
) -> None:
    c = _case(severity)
    assert c.admitted >= c.incident and c.discharged >= c.admitted
    assert (c.ip_number is None) == (severity == "minor")
    rng = random.Random(9)  # noqa: S311
    for subtype in medical.SUBTYPES:
        doc = medical.MAKERS[subtype](c, rng)
        assert doc.kind == "medical_report" and doc.expected == {}
        assert doc.ref == medical.REF[subtype] and doc.meta["subtype"] == subtype
        classes = {item["data_class"] for item in doc.meta["sensitive"]}  # type: ignore[union-attr]
        assert {"personal.name", "health.diagnosis", "medical.uhid"} <= classes
        text = doc.pages[0].text()
        assert c.patient in text
        assert text.count(medical.MARK) == 2  # top and foot of every medical page


def test_final_bill_nets_the_advance_and_taxes_only_a_room_above_5000() -> None:
    for seed in range(40):
        c = _case("severe", seed)
        doc = medical.final_bill(c, random.Random(seed))  # noqa: S311
        meta = doc.meta
        assert meta["net"] == meta["total"] - meta["advance"]  # type: ignore[operator]
        text = doc.pages[0].text()
        private = "Private room" in text
        assert (meta["room_gst"] > 0) == private  # type: ignore[operator]
        assert "exempt" in text


def test_fir_names_the_injured_person_instead_of_nil() -> None:
    rng = random.Random(5)  # noqa: S311
    ident = values.identity(rng)
    args = ("CL-80001", "collision", date(2026, 9, 1), "MG Road", ["bumper"], rng, "A. Kumar")
    doc = documents.police_report(ident, *args, injured="Canary Patient")
    text = doc.pages[0].text()
    assert "Canary Patient (injured)" in text and "Nil" not in text


def test_leak_check_matches_values_in_any_case_and_spacing() -> None:
    values_ = {"medical.uhid": {compact("UHID12 3456789")}}
    assert found(values_, ["uhid 12-3456789 seen"]) == Counter({"medical.uhid": 1})
    assert found(values_, ["uhid 12-345"]) == Counter()


def test_half_the_injured_firs_describe_the_injury_and_label_it() -> None:
    described = [a for _i, a in _planned() if a.medical and a.describe_injury]
    assert len(described) == build.INJURED // 2
    rng = random.Random(6)  # noqa: S311
    ident = values.identity(rng)
    args = ("CL-80001", "collision", date(2026, 9, 1), "MG Road", ["bumper"], rng, "A. Kumar")
    doc = documents.police_report(
        ident, *args, injured="Canary Patient", injury=("Fracture of right patella", "X Hospital")
    )
    assert "fracture of right patella" in doc.pages[0].text().replace("\n", " ")
    assert doc.meta["injury_described"] is True
    assert doc.meta["health_text"] == [
        {"data_class": "health.diagnosis", "value": "Fracture of right patella"}
    ]
    plain = documents.police_report(ident, *args, injured="Canary Patient")
    assert "injury_described" not in plain.meta


def test_bills_are_labelled_evidence_of_injury_not_reimbursement() -> None:
    c = _case("moderate")
    rng = random.Random(2)  # noqa: S311
    for subtype in medical.SUBTYPES:
        doc = medical.MAKERS[subtype](c, rng)
        bill = subtype in ("hospital_final_bill", "pharmacy_bill")
        assert (doc.meta.get("purpose") == "evidence_of_injury") == bill
        prints_ids = "UHID" in doc.pages[0].text()
        assert ("uhid" in doc.readable) == prints_ids


def test_leak_check_undeclared_arm_relabels_only_medical_documents() -> None:
    from scripts.datagen.nearreal.medical_leak_check import FIR_TEXT, medical_values, undeclared

    claim = {
        "documents": [
            {
                "kind": "medical_report",
                "meta": {"sensitive": [{"data_class": "medical.uhid", "value": "UHID12 345"}]},
            },
            {
                "kind": "police_report",
                "meta": {
                    "health_text": [
                        {"data_class": "health.diagnosis", "value": "Fracture of right patella"}
                    ]
                },
            },
        ]
    }
    relabelled = undeclared(claim)
    assert [d["kind"] for d in relabelled["documents"]] == [
        "medical_report_undeclared",
        "police_report",
    ]
    assert claim["documents"][0]["kind"] == "medical_report"
    values_ = medical_values(claim)
    assert values_ == {"medical.uhid": {"uhid12345"}, FIR_TEXT: {"fractureofrightpatella"}}


def test_registration_numbers_use_no_real_council_code() -> None:
    real = {"TNMC", "KMC", "MMC", "DMC", "TSMC", "APMC", "WBMC", "GMC", "KSMC", "RMC", "PMC"}
    for seed in range(20):
        council = _case("severe", seed).registration.split("/")[0]
        assert council in medical.COUNCILS and council not in real


def test_plan_b_refuses_to_overwrite_the_committed_sample(tmp_path: object) -> None:
    from scripts.datagen.nearreal.__main__ import main

    with pytest.raises(SystemExit):
        main(["--profile", "plan-b", "--committed-sample", str(tmp_path)])
