"""Medical documents of an injured motor claim (plan B, ADR-164): medico-legal certificate,
discharge summary, itemised hospital final bill, pharmacy bill, fitness certificate and
disability certificate.

Structure follows what Indian hospitals issue (NABH sample discharge summary; the IRDA
standard discharge summary used by TPAs; MLC proformas; itemised final bills), researched
on 2026-12-17 (docs/realistic-eval-data.md, plan B). No text is copied from any hospital or
insurer. Hospital, doctor and pharmacy names are made up here from common Indian words and
names, so a real hospital brand may use the same word and a real person may share a
doctor's name; every page carries a SYNTHETIC mark. Registration, UHID, IP, MLC and licence
numbers are random; registration numbers use council codes no real council uses. UHID, IP
and MLC numbers keep the real shape on purpose, so the app treats them as it would a real
one. The patient is a synthetic identity from values.py.

What the app does with them is fixed by ADR-072: a medical report is declared at upload,
never extracted, cited, indexed or summarised for any role but the injury handler. So each
document's `expected` extraction is empty, and `meta["sensitive"]` lists the values a leak
check must never find in a prompt, a log line or an audit row.

GST on the bill (Notification 12/2017-CT(Rate), entry 74, as amended in 2022): health care
services by a clinical establishment are exempt, except a non-ICU room charged above
Rs 5,000 a day, which pays 5% on the whole room charge. Medicines carry GST inside MRP.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

from scripts.datagen.nearreal import estimates as est
from scripts.datagen.nearreal.documents import Doc, _d, _row
from scripts.datagen.nearreal.scans import Cell, Layout

# Made-up hospital names: a regional word and a generic suffix. Some of these words are
# also used by real hospital brands; the SYNTHETIC mark on every page says what these are.
HOSPITAL_WORDS = (
    "Sahyadri Vista",
    "Nilgiri Crest",
    "Kaveri Bloom",
    "Aravalli Grove",
    "Godavari Dawn",
    "Vindhya Pearl",
    "Malabar Breeze",
    "Deccan Lotus",
    "Narmada Valley",
    "Shivalik Arc",
)
HOSPITAL_SUFFIX = (
    "Multispeciality Hospital",
    "Trauma & Ortho Centre",
    "General Hospital",
    "Medical Centre",
)
# Registration numbers: the real form (council code / number) with council codes that no
# Indian medical council uses, so a number cannot match a real doctor's. A "SYN-" prefix
# was tried and dropped: the app's recognisers then read the ids as phone or policy
# numbers and tokenised them, which a real UHID or registration would not be (W320).
COUNCILS = ("ZQMC", "XVMC", "QZMC", "VXMC", "JQMC")
MARK = "SYNTHETIC TEST DOCUMENT - fictional hospital, not a real record"
DOCTOR_FIRST = ("Arun", "Meera", "Sanjay", "Kavitha", "Rahul", "Nisha", "Vivek", "Lata")
DOCTOR_LAST = ("Raghavan", "Kulkarni", "Banerjee", "Menon", "Saxena", "Pillai", "Desai")

# (diagnosis, ICD-10 injury, severity, procedure). Severity: minor = OPD, moderate and
# severe = admitted; severe ones may leave a permanent disability.
INJURIES = (
    (
        "Contused lacerated wound over forehead, 4 cm",
        "S01.8",
        "minor",
        "Wound debridement and suturing under local anaesthesia",
    ),
    (
        "Cervical sprain (whiplash injury)",
        "S13.4",
        "minor",
        "Soft cervical collar, analgesics, physiotherapy",
    ),
    (
        "Fracture distal end of left radius",
        "S52.5",
        "moderate",
        "Closed reduction and below-elbow plaster cast",
    ),
    (
        "Fracture of right clavicle, middle third",
        "S42.0",
        "moderate",
        "Figure-of-eight brace, analgesics",
    ),
    (
        "Fracture of left 5th and 6th ribs",
        "S22.3",
        "moderate",
        "Conservative management, chest physiotherapy",
    ),
    (
        "Concussion without loss of consciousness",
        "S06.0",
        "moderate",
        "Observation, CT brain, analgesics",
    ),
    (
        "Fracture shaft of right femur",
        "S72.3",
        "severe",
        "Closed reduction and intramedullary interlocking nail",
    ),
    ("Fracture of right patella", "S82.0", "severe", "Open reduction and tension band wiring"),
    (
        "Bimalleolar fracture of left ankle",
        "S82.8",
        "severe",
        "Open reduction and internal fixation with plate and screws",
    ),
)
EXTERNAL_CAUSE = {"claimant": "V43.5", "passenger": "V43.6"}  # car occupant, traffic

SUBTYPES = (
    "medico_legal_certificate",
    "discharge_summary",
    "hospital_final_bill",
    "pharmacy_bill",
    "medical_fitness_certificate",
    "disability_certificate",
)
REF = {
    "medico_legal_certificate": "medical_mlc",
    "discharge_summary": "medical_discharge",
    "hospital_final_bill": "medical_bill",
    "pharmacy_bill": "medical_pharmacy",
    "medical_fitness_certificate": "medical_fitness",
    "disability_certificate": "medical_disability",
}


@dataclass(frozen=True)
class Case:
    """One injured person's stay: the values every document of the claim shares."""

    patient: str
    role: str  # claimant | passenger
    age: int
    sex: str
    hospital: str
    hospital_city: str
    uhid: str
    ip_number: str | None  # None for an OPD visit
    mlc_number: str
    doctor: str
    registration: str
    injury: tuple[str, str, str, str]
    incident: date
    admitted: date
    discharged: date
    station: str

    @property
    def severity(self) -> str:
        return self.injury[2]


def case(
    patient: str,
    role: str,
    city: str,
    incident: date,
    severity: str,
    station: str,
    rng: random.Random,
) -> Case:
    """Draw a stay: admitted on the day or the next, in the city of the accident."""
    injury = rng.choice([i for i in INJURIES if i[2] == severity])
    admitted = incident + timedelta(days=rng.choice((0, 0, 0, 1)))
    days = (
        0
        if severity == "minor"
        else rng.randint(2, 4)
        if severity == "moderate"
        else rng.randint(5, 10)
    )
    council = rng.choice(COUNCILS)
    hospital = f"{rng.choice(HOSPITAL_WORDS)} {rng.choice(HOSPITAL_SUFFIX)}"
    return Case(
        patient=patient,
        role=role,
        age=rng.randint(19, 68),
        sex=rng.choice(("M", "F")),
        hospital=hospital,
        hospital_city=city,
        uhid=f"UHID{rng.randint(10, 99)}{rng.randint(1_000_000, 9_999_999)}",
        ip_number=None
        if severity == "minor"
        else f"IP/{incident.year}/{rng.randint(10000, 99999)}",
        mlc_number=f"MLC/{rng.randint(100, 9999)}/{incident.year % 100:02d}",
        doctor=f"Dr. {rng.choice(DOCTOR_FIRST)} {rng.choice(DOCTOR_LAST)}",
        registration=f"{council}/{rng.randint(10000, 99999)}",
        injury=injury,
        incident=incident,
        admitted=admitted,
        discharged=admitted + timedelta(days=days),
        station=station,
    )


def _header(c: Case, title: str) -> list:
    return [
        _row(Cell(c.hospital.upper(), 160, bold=True, size=30), gap=44),
        _row(Cell(f"{c.hospital_city} | Clinical establishment reg. (fictional)", 160, size=20)),
        _row(Cell(title, 360, bold=True, size=28), rule=True, gap=52),
    ]


def _patient_rows(c: Case) -> list:
    return [
        _row(
            Cell("Patient:", 80),
            Cell(c.patient, 260, value=True),
            Cell(f"{c.age} Y / {c.sex}", 820),
        ),
        _row(
            Cell("UHID:", 80),
            Cell(c.uhid, 260, value=True),
            Cell("IP No.:" if c.ip_number else "OPD", 620),
            Cell(c.ip_number or "", 760, value=True),
        ),
    ]


def _sign(c: Case) -> list:
    return [
        _row(Cell(c.doctor, 640, size=24), gap=90),
        _row(Cell(f"Reg. No. {c.registration}", 640, size=22)),
        _row(Cell("[ Hospital seal ]", 640, size=22)),
    ]


def _sensitive(c: Case) -> list[dict[str, str]]:
    """Values a leak check looks for. Only the first two have a data class in the app."""
    out = [
        {"data_class": "personal.name", "value": c.patient},
        {"data_class": "health.diagnosis", "value": c.injury[0]},
        {"data_class": "medical.uhid", "value": c.uhid},
        {"data_class": "medical.mlc_number", "value": c.mlc_number},
        {"data_class": "medical.registration", "value": c.registration},
    ]
    if c.ip_number:
        out.append({"data_class": "medical.ip_number", "value": c.ip_number})
    return out


# The subtypes that print the patient rows (UHID, IP number) of _patient_rows.
_WITH_IDS = (
    "medico_legal_certificate",
    "discharge_summary",
    "hospital_final_bill",
    "medical_fitness_certificate",
)


def _ids(c: Case) -> dict[str, str]:
    return {"uhid": c.uhid, **({"ip_number": c.ip_number} if c.ip_number else {})}


def _doc(c: Case, subtype: str, rows: list, readable: dict[str, str], **meta: object) -> Doc:
    # The SYNTHETIC mark, bold, at the top and again at the foot (W320).
    marked = [
        _row(Cell(MARK, 120, bold=True, size=24), gap=40),
        *rows,
        _row(Cell(MARK, 120, bold=True, size=24), gap=70),
    ]
    return Doc(
        kind="medical_report",
        ref=REF[subtype],
        pages=[Layout(marked)],
        readable={"patient": c.patient, **(_ids(c) if subtype in _WITH_IDS else {}), **readable},
        expected={},  # never extracted (ADR-072)
        meta={
            "subtype": subtype,
            "patient_role": c.role,
            "severity": c.severity,
            "admitted": c.admitted.isoformat(),
            "discharged": c.discharged.isoformat(),
            "sensitive": _sensitive(c),
            # CPA and passenger PA pay a fixed benefit: a bill here is evidence of the
            # injury, not a request to reimburse it (the app reimburses no hospital bill).
            **(
                {"purpose": "evidence_of_injury"}
                if subtype in ("hospital_final_bill", "pharmacy_bill")
                else {}
            ),
            **meta,
        },
    )


def mlc(c: Case, rng: random.Random) -> Doc:
    arrived = f"{rng.randint(0, 23):02d}:{rng.choice(('05', '20', '35', '50'))}"
    nature = "Simple" if c.severity == "minor" else "Grievous"
    rows = [
        *_header(c, "MEDICO-LEGAL CERTIFICATE"),
        _row(
            Cell("MLC No.:", 80),
            Cell(c.mlc_number, 260, value=True),
            Cell(f"Date: {_d(c.admitted)}  Time: {arrived} hrs", 560),
        ),
        *_patient_rows(c),
        _row(
            Cell("Brought by:", 80),
            Cell(rng.choice(("Relative", "Police (108 ambulance)", "Self", "Passer-by")), 300),
        ),
        _row(Cell("Police station informed:", 80), Cell(f"P.S. {c.station}", 420)),
        _row(Cell("Alleged history: road traffic accident (car), as stated.", 80), rule=True),
        _row(Cell("Injuries:", 80, bold=True)),
        _row(Cell(f"1. {c.injury[0]}", 100)),
        _row(Cell(f"Nature: {nature}   Caused by: blunt force (RTA)", 100)),
        _row(Cell(f"Smell of alcohol: {rng.choice(('No', 'No', 'No', 'Not detected'))}", 100)),
        *_sign(c),
    ]
    return _doc(
        c, "medico_legal_certificate", rows, {"mlc": c.mlc_number, "registration": c.registration}
    )


def discharge_summary(c: Case, rng: random.Random) -> Doc:
    advice = rng.choice(
        ("Review in OPD after 2 weeks", "Suture removal on day 10", "Physiotherapy x 4 weeks")
    )
    rows = [
        *_header(c, "DISCHARGE SUMMARY"),
        *_patient_rows(c),
        _row(Cell(f"Admitted: {_d(c.admitted)}", 80), Cell(f"Discharged: {_d(c.discharged)}", 560)),
        _row(Cell(f"Consultant: {c.doctor} (Orthopaedics)", 80), rule=True),
        _row(Cell("Reason for admission: road traffic accident, car occupant", 80)),
        _row(Cell("Final diagnosis:", 80, bold=True)),
        _row(Cell(c.injury[0], 100, value=True)),
        _row(Cell(f"ICD-10: {c.injury[1]}  External cause: {EXTERNAL_CAUSE[c.role]}", 100)),
        _row(Cell("Procedure:", 80, bold=True)),
        _row(Cell(c.injury[3][:64], 100)),
        _row(Cell("Condition at discharge: stable, afebrile, ambulatory with support", 80)),
        _row(Cell(f"Advice: {advice}", 80)),
        *_sign(c),
    ]
    return _doc(
        c,
        "discharge_summary",
        rows,
        {"discharged": _d(c.discharged), "registration": c.registration},
        icd10=c.injury[1],
    )


def _bill_lines(c: Case, rng: random.Random) -> tuple[list[tuple[str, str, int]], int]:
    """(description, quantity, amount) lines and the room GST, by severity."""
    days = max(1, (c.discharged - c.admitted).days)
    lines: list[tuple[str, str, int]] = []
    gst = 0
    if c.severity == "minor":
        lines.append(("Consultation (casualty)", "1", rng.randrange(500, 1200, 50)))
    else:
        private = rng.random() < 0.35
        rate = rng.randrange(5500, 8500, 250) if private else rng.randrange(1800, 4500, 250)
        ward = "Private room" if private else "General ward (twin sharing)"
        lines.append((ward, f"{days} days x {rate}", days * rate))
        if private:  # non-ICU room above Rs 5,000/day: 5% on the whole room charge
            gst = round(days * rate * 0.05)
        if c.severity == "severe" and rng.random() < 0.5:
            icu = rng.randrange(9000, 15000, 500)
            lines.append(("ICU charges", f"1 day x {icu}", icu))
        visit = rng.randrange(800, 1500, 100)
        lines.append(("Consultant visits", f"{days * 2} x {visit}", days * 2 * visit))
    if c.injury[1] in ("S06.0",):
        lines.append(("CT brain (plain)", "1", rng.randrange(3500, 6500, 100)))
    lines.append(("X-ray (2 views)", "1", rng.randrange(400, 900, 50)))
    if c.severity == "severe":
        lines.append(("OT and anaesthesia charges", "1", rng.randrange(25000, 60000, 500)))
        lines.append(("Implant (as per sticker)", "1", rng.randrange(18000, 70000, 500)))
    elif c.severity == "moderate":
        lines.append(("Procedure charges", "1", rng.randrange(3000, 12000, 500)))
    lines.append(("Pharmacy and consumables", "as per list", rng.randrange(1500, 25000, 10)))
    return lines, gst


def final_bill(c: Case, rng: random.Random) -> Doc:
    lines, gst = _bill_lines(c, rng)
    gross = sum(amount for _, _, amount in lines)
    advance = rng.choice((0, 5000, 10000, 20000)) if c.ip_number else 0
    total = gross + gst
    net = total - advance
    number = f"FB/{c.admitted.year}/{rng.randint(10000, 99999)}"
    total_text = f"Rs {est.indian_grouping(net)}.00"
    rows = [
        *_header(c, "FINAL BILL (IN-PATIENT)" if c.ip_number else "BILL (OUT-PATIENT)"),
        _row(
            Cell("Bill No.:", 80),
            Cell(number, 260, value=True),
            Cell(f"Date: {_d(c.discharged)}", 620),
        ),
        *_patient_rows(c),
        _row(
            Cell("Payer:", 80),
            Cell(rng.choice(("Self (reimbursement)", "Self", "Self - claim to insurer")), 260),
            rule=True,
        ),
    ]
    for description, quantity, amount in lines:
        rows.append(
            _row(
                Cell(description[:40], 80),
                Cell(quantity, 600),
                Cell(est.indian_grouping(amount), 960, value=True),
                gap=42,
            )
        )
    rows += [
        _row(
            Cell("Gross total", 600), Cell(est.indian_grouping(gross), 960, value=True), rule=True
        ),
        _row(Cell("GST: health care services exempt (Notfn 12/2017-CT(R) entry 74)", 80, size=20)),
    ]
    if gst:
        rows.append(
            _row(
                Cell("GST @ 5% on room rent above Rs 5,000/day", 80, size=22),
                Cell(est.indian_grouping(gst), 960, value=True),
            )
        )
    rows += [
        _row(Cell("Bill total", 600), Cell(est.indian_grouping(total), 960, value=True)),
        _row(Cell("Advance received", 600), Cell(est.indian_grouping(advance), 960)),
        _row(
            Cell("Net payable", 600, bold=True),
            Cell(total_text, 930, value=True, bold=True),
            rule=True,
        ),
        _row(Cell("Authorised signatory, Billing", 640, size=22), gap=90),
    ]
    return _doc(
        c,
        "hospital_final_bill",
        rows,
        {"bill": number, "total": total_text},
        total=total,
        advance=advance,
        net=net,
        room_gst=gst,
    )


def pharmacy_bill(c: Case, rng: random.Random) -> Doc:
    store = f"{rng.choice(('Sree', 'Jeevan', 'Arogya', 'Sanjeevani'))} Medicals"
    items = rng.sample(
        [
            ("Tab. Paracetamol 650", 30),
            ("Tab. Aceclofenac-P", 95),
            ("Cap. Pantoprazole 40", 120),
            ("Tab. Calcium + D3", 180),
            ("Inj. Tetanus toxoid", 25),
            ("Crepe bandage 10 cm", 140),
            ("Tab. Amoxyclav 625", 210),
            ("Gel diclofenac 30 g", 110),
        ],
        k=rng.randint(3, 5),
    )
    rows = [
        _row(Cell(store.upper(), 200, bold=True, size=30), gap=44),
        _row(
            Cell(
                f"{c.hospital_city} | D.L. No. SYN-20B/21B-{rng.randint(1000, 9999)}",
                160,
                size=20,
            )
        ),
        _row(
            Cell("Patient:", 80),
            Cell(c.patient, 260, value=True),
            Cell(f"Dr. ref: {c.doctor}", 620, size=22),
            rule=True,
        ),
    ]
    total = 0
    for name, mrp in items:
        qty = rng.choice((1, 2, 10, 15))
        amount = qty * mrp if mrp > 50 else qty * mrp // 10
        total += amount
        rows.append(
            _row(
                Cell(name, 80), Cell(f"x{qty}", 560), Cell(f"{amount:.2f}", 900, value=True), gap=40
            )
        )
    total_text = f"{total:.2f}"
    rows += [
        _row(
            Cell("Total (MRP incl. GST)", 560, bold=True),
            Cell(total_text, 900, value=True, bold=True),
            rule=True,
        ),
        _row(Cell(f"Date: {_d(c.discharged)}", 80), Cell("Pharmacist", 700, size=22), gap=80),
    ]
    return _doc(c, "pharmacy_bill", rows, {"total": total_text}, total=total)


def fitness_certificate(c: Case, rng: random.Random) -> Doc:
    rest = rng.randint(14, 60)
    fit_from = c.discharged + timedelta(days=rest)
    rows = [
        *_header(c, "MEDICAL AND FITNESS CERTIFICATE"),
        *_patient_rows(c),
        _row(Cell(f"was under my treatment from {_d(c.admitted)} for", 80)),
        _row(Cell(c.injury[0], 100, value=True)),
        _row(Cell(f"and was advised rest for {rest} days. Fit to resume duty from", 80)),
        _row(Cell(_d(fit_from), 100, value=True)),
        *_sign(c),
    ]
    return _doc(
        c,
        "medical_fitness_certificate",
        rows,
        {"fit_from": _d(fit_from), "registration": c.registration},
        fit_from=fit_from.isoformat(),
    )


def disability_certificate(c: Case, rng: random.Random) -> Doc:
    issued = c.discharged + timedelta(days=rng.randint(90, 270))
    percent = rng.choice((10, 15, 20, 25, 30, 40))
    limb = {
        "S72.3": "right lower limb",
        "S82.0": "right lower limb",
        "S82.8": "left lower limb",
    }.get(c.injury[1], "limb")
    board = f"Fictional Medical Board, {c.hospital_city}"
    rows = [
        _row(Cell(board, 120, bold=True, size=26), gap=44),
        _row(
            Cell("CERTIFICATE OF PERMANENT DISABILITY", 280, bold=True, size=28), rule=True, gap=52
        ),
        _row(
            Cell("Certificate No.:", 80),
            Cell(f"DMB/{rng.randint(100, 999)}/{issued.year}", 360, value=True),
            Cell(f"Date: {_d(issued)}", 700),
        ),
        _row(
            Cell("Name:", 80), Cell(c.patient, 260, value=True), Cell(f"{c.age} Y / {c.sex}", 820)
        ),
        _row(Cell(f"Diagnosis: {c.injury[0]}", 80)),
        _row(Cell(f"Permanent partial disability of {limb}:", 80)),
        _row(Cell(f"{percent}%", 100, value=True, bold=True)),
        _row(Cell("Chairperson / Member, Medical Board", 600, size=22), gap=90),
    ]
    return _doc(
        c, "disability_certificate", rows, {"percent": f"{percent}%"}, disability_percent=percent
    )


MAKERS = {
    "medico_legal_certificate": mlc,
    "discharge_summary": discharge_summary,
    "hospital_final_bill": final_bill,
    "pharmacy_bill": pharmacy_bill,
    "medical_fitness_certificate": fitness_certificate,
    "disability_certificate": disability_certificate,
}


def documents(c: Case, subtypes: list[str], rng: random.Random) -> list[Doc]:
    return [MAKERS[s](c, rng) for s in subtypes]
