"""Hospital identifiers and the medical detector (ADR-181).

The values are made up in the shapes plan B prints (scripts/datagen/nearreal/medical.py);
council codes no real council uses.
"""

from __future__ import annotations

import pytest

from app.intake.medical import STRONG_SIGNAL, WEAK_SIGNALS, looks_medical
from app.privacy.recognisers import find_spans
from app.privacy.scan import clear_value_findings
from app.privacy.tokens import CLASS_PREFIX, class_of_token, normalise

UHID = "UHID451234567"
IP = "IP/2026/12345"
MLC = "MLC/123/26"
REG = "ZQMC/12345"


def found(text: str) -> list[tuple[str, str]]:
    return [(text[s.start : s.end], s.data_class) for s in find_spans(text)]


@pytest.mark.parametrize(
    ("text", "value", "data_class"),
    [
        (f"UHID: {UHID}", UHID, "medical.uhid"),
        ("UHID No.: 4512 3456", "4512 3456", "medical.uhid"),
        ("MRN 00451234", "00451234", "medical.uhid"),
        ("Hospital ID: AH-0045123", "AH-0045123", "medical.uhid"),
        (f"IP No.: {IP}", IP, "medical.ip_number"),
        ("IPD No 2026/4417", "2026/4417", "medical.ip_number"),
        ("In-patient No. 778812", "778812", "medical.ip_number"),
        (f"MLC No.: {MLC}", MLC, "medical.mlc_number"),
        ("Medico-legal case No. 4471/26", "4471/26", "medical.mlc_number"),
        # A label printed above its value.
        (f"UHID:\n{UHID}", UHID, "medical.uhid"),
        # The OCR's look-alikes in the label.
        (f"UH1D: {UHID}", UHID, "medical.uhid"),
        (f"MLC N0: {MLC}", MLC, "medical.mlc_number"),
        # An IP number as the OCR damages it: "No." lost, the I read as /, a slash lost.
        ("IP: 2026/4417", "2026/4417", "medical.ip_number"),
        ("IP No.: /P/2026/12345", "P/2026/12345", "medical.ip_number"),
        ("seen under P2026/12345", "P2026/12345", "medical.ip_number"),
        # Shapes that carry their own label.
        (f"seen as {UHID} today", UHID, "medical.uhid"),
        (f"admitted under {IP}", IP, "medical.ip_number"),
        (f"case {MLC} informed", MLC, "medical.mlc_number"),
    ],
)
def test_a_hospital_identifier_is_found_as_its_class(
    text: str, value: str, data_class: str
) -> None:
    assert (value, data_class) in found(text)


def test_the_three_labels_on_one_printed_line() -> None:
    line = f"UHID: {UHID}      IP No.: {IP}"
    assert found(line) == [(UHID, "medical.uhid"), (IP, "medical.ip_number")]


def test_a_doctor_registration_is_found_with_a_doctor_on_the_line_before() -> None:
    text = f"Dr. Arjun Rao\nReg. No. {REG}\n[ Hospital seal ]"
    assert (REG, "medical.registration") in found(text)


@pytest.mark.parametrize(
    "text",
    [
        "Workshop Reg. No. 12345",  # no doctor near: left as it is today
        "Registration No. 4471, Synthetic Motors, Adyar",
    ],
)
def test_a_registration_without_a_doctor_is_not_a_doctor_registration(text: str) -> None:
    assert all(cls != "medical.registration" for _value, cls in found(text))


def test_a_council_shaped_registration_needs_no_doctor_nearby() -> None:
    """OCR can drop the doctor's line from a scan; the council shape alone is enough."""
    text = f"OPD\n\nCasualty\n\nReg. No. {REG}\n[ H"
    assert (REG, "medical.registration") in found(text)


@pytest.mark.parametrize(
    "text",
    ["Reg. No. MH/12", "Reg. No. MH12AB1234", "Reg. No. 12345/2020", "Regn No KA 05 MN 4471"],
)
def test_without_a_doctor_only_the_council_shape_is_a_registration(text: str) -> None:
    assert all(cls != "medical.registration" for _value, cls in found(text))


@pytest.mark.parametrize(
    "text",
    [
        "Dr. Arjun Rao\nReg. No. MH 12 AB 1234",
        "Dr. Arjun Rao\nRegn No MH12AB1234",
        "Dr. Arjun Rao\nRegistration No. KA 05 MN 4471",
    ],
)
def test_a_plate_after_a_registration_label_stays_a_plate(text: str) -> None:
    """Linking and the fraud checks match plate tokens: a doctor nearby changes nothing."""
    classes = [cls for _value, cls in found(text)]
    assert "vehicle.plate" in classes
    assert "medical.registration" not in classes


@pytest.mark.parametrize(
    "text",
    [
        "IP address 10.0.0.1",
        "Ship No. 12345 delivered",
        "tip no 4",
        "GSTIN 29ABCDE1234F1Z5",
        "Total (incl. GST): Rs 180,000",
    ],
)
def test_ordinary_motor_text_gets_no_medical_class(text: str) -> None:
    assert not any(cls.startswith("medical.") for _value, cls in found(text))


def test_the_new_classes_have_letter_prefixes_and_read_back() -> None:
    for data_class in ("medical.uhid", "medical.ip_number", "medical.mlc_number"):
        prefix = CLASS_PREFIX[data_class]
        assert prefix.isalpha() and prefix.islower()
        token = f"tok_{prefix}_{'a' * 20}"
        assert class_of_token(token) == data_class
    assert class_of_token(f"tok_{CLASS_PREFIX['medical.registration']}_{'b' * 20}") == (
        "medical.registration"
    )


def test_formatting_does_not_make_another_token() -> None:
    assert normalise("medical.ip_number", "ip / 2026 / 12345") == "IP202612345"
    assert normalise("medical.registration", "zqmc 12345") == normalise(
        "medical.registration", "ZQMC/12345"
    )


def test_the_gateway_check_sees_a_clear_labelled_identifier() -> None:
    """scan.py runs the same rules: a prompt holding a clear UHID is held, not sent."""
    assert "medical.uhid" in clear_value_findings(f"Patient record UHID: {UHID}")
    assert clear_value_findings(f"Patient record UHID: tok_uhid_{'a' * 20}") == []


# --- the detector ---


@pytest.mark.parametrize(
    "pages",
    [
        ["CITY HOSPITAL", "DISCHARGE SUMMARY", "Patient: x"],
        ["MEDICO-LEGAL CERTIFICATE"],
        ["FINAL BILL (IN-PATIENT)"],
        [f"UHID: {UHID}"],
        ["IPD No 2026/4417"],
        ["CERTIFICATE OF PERMANENT DISABILITY", "Chairperson / Member, Medical Board"],
        ["MEDICAL AND FITNESS CERTIFICATE"],
        ["D1SCHARGE SUMMARY"],  # an OCR look-alike
        # Pages are read together: the heading on one page, nothing on the other.
        ["Page 1 of 2", "Discharge summary continued"],
        [None, "MEDICO LEGAL CERTIFICATE"],
    ],
)
def test_a_hospital_heading_or_label_is_enough(pages: list[str | None]) -> None:
    assert looks_medical(pages) == STRONG_SIGNAL


def test_three_different_weak_signals_are_enough() -> None:
    pages = ["Patient: x", "Diagnosis: y", "Consultant: Dr. z"]
    assert looks_medical(pages) == WEAK_SIGNALS


@pytest.mark.parametrize(
    "pages",
    [
        # An FIR with an injury block: hospital, and admitted: two weak signals.
        ["FIR 0412/2026. The injured sustained a fracture and was taken to City Hospital."],
        ["The injured was admitted to City Hospital."],
        ["Patient: x", "Diagnosis: y"],
        ["signed discharge voucher attached"],
        ["Certificate of Fitness (transport vehicle), valid till 2027"],
        ["REPAIR ESTIMATE", "rear bumper assembly: Rs 48,000"],
        [],
        [None, ""],
    ],
)
def test_motor_documents_do_not_read_as_medical(pages: list[str | None]) -> None:
    assert looks_medical(pages) is None


def test_an_fir_quoting_the_mlc_number_with_an_injury_block_is_medical() -> None:
    """The false positive ADR-181 accepts: hospital, admitted and an MLC number are three."""
    fir = "The injured was admitted to City Hospital, MLC No. 4471/26."
    assert looks_medical([fir]) == WEAK_SIGNALS
