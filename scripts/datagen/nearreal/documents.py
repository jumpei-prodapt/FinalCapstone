"""Page layouts of the claim documents: estimate, invoice, FIR extract, policy schedule
(Form 51 style) and driving licence copy. Each returns the layout, the values a reader
should be able to read off it (for OCR field accuracy) and the facts extraction should
report (for the model run)."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from scripts.datagen.nearreal import estimates as est
from scripts.datagen.nearreal.scans import Cell, Layout, Row
from scripts.datagen.nearreal.values import Identity, written

GARAGES = (
    "Sri Balaji Motors",
    "Ganesh Car Care",
    "Royal Automobiles",
    "Kumar Auto Garage",
    "AutoCraft Body Shop",
    "Sai Ram Motor Works",
    "New India Car Clinic",
    "Annai Auto Service",
    "Speed Wheels Workshop",
    "Modern Denting & Painting",
    "Shree Krishna Auto Point",
    "Lakshmi Motors Service Centre",
)
MODELS = (
    "Maruti Swift VXI",
    "Hyundai i20 Asta",
    "Tata Nexon XZ+",
    "Honda City V",
    "Maruti Baleno Zeta",
    "Mahindra XUV300 W8",
    "Kia Seltos HTX",
    "Toyota Glanza G",
    "Renault Kwid RXT",
)
STATIONS = (
    "J2 Adyar",
    "Kothrud",
    "Indiranagar",
    "Madhapur",
    "Andheri",
    "Laxmi Nagar",
    "Salt Lake",
    "Navrangpura",
    "Edappally",
    "Malviya Nagar",
)
INSURER = "Synthetic General Insurance Co. Ltd."


@dataclass
class Doc:
    kind: str  # document kind as intake declares it
    ref: str
    pages: list[Layout]
    readable: dict[str, str]  # field -> value as printed (OCR field accuracy)
    expected: dict[str, object]  # extraction field -> expected value or {"value_of": class}
    meta: dict[str, object] = field(default_factory=dict)


def _row(*cells: Cell, rule: bool = False, gap: int = 46) -> Row:
    return Row(list(cells), rule_below=rule, gap=gap)


def _gstin(rng: random.Random) -> str:
    """A GST number's shape: state code, a business PAN, entity number, Z, check."""
    state = rng.randint(10, 37)
    letters = "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ", k=5))
    return (
        f"GSTIN: {state}{letters}{rng.randint(1000, 9999)}{rng.choice('ABCDEFGH')}"
        f"1Z{rng.randint(1, 9)}"
    )


def _d(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def estimate(
    ident: Identity,
    claim_id: str,
    peril_list: str,
    issued: date,
    garage: str,
    rng: random.Random,
    invoice: bool = False,
) -> tuple[Doc, est.Estimate]:
    e = est.draw(peril_list, rng, factor=rng.uniform(0.85, 1.25))
    plate, plate_form = written("vehicle.plate", ident.plate, rng)
    phone, _ = written("personal.phone", ident.phone, rng)
    name, _ = written("personal.name", ident.name, rng)
    title = (
        "TAX INVOICE"
        if invoice
        else rng.choice(("ESTIMATE", "REPAIR ESTIMATE", "PROFORMA ESTIMATE"))
    )
    number = f"{'INV' if invoice else 'EST'}/{issued.year}/{rng.randint(100, 9999)}"
    style_total = rng.randrange(3)
    total_text = (
        f"Rs {est.indian_grouping(e.total)}",
        f"{est.indian_grouping(e.total)}.00",
        f"Rs.{e.total}/-",
    )[style_total]
    rows = [
        _row(Cell(garage, 80, bold=True, size=36), gap=52),
        _row(
            Cell(f"Plot {rng.randint(2, 90)}, Industrial Estate, {ident.city}", 80, size=22),
            Cell(
                _gstin(rng),
                760,
                size=22,
            ),
            rule=True,
        ),
        _row(Cell(title, 470, bold=True, size=32), gap=54),
        _row(
            Cell(f"{'Invoice' if invoice else 'Estimate'} No: {number}", 80),
            Cell(f"Date: {_d(issued)}", 820),
        ),
        _row(
            Cell("Customer:", 80),
            Cell(name, 250, value=True),
            Cell("Mobile:", 760),
            Cell(phone, 870, value=True),
        ),
        _row(
            Cell("Vehicle No:", 80),
            Cell(plate, 250, value=True),
            Cell(f"Model: {rng.choice(MODELS)}", 760),
        ),
        _row(
            Cell("Claim Ref:", 80),
            Cell(claim_id, 250, value=True),
            Cell(f"Insurer: {INSURER[:28]}", 600),
            rule=True,
        ),
        _row(
            Cell("S.No", 80, bold=True),
            Cell("Description", 170, bold=True),
            Cell("Qty", 760, bold=True),
            Cell("Amount", 960, bold=True),
            rule=True,
        ),
    ]
    for i, line in enumerate(e.lines, start=1):
        rows.append(
            _row(
                Cell(str(i), 90),
                Cell(line.written[:44], 170),
                Cell(line.quantity, 760),
                Cell(est.rupees(line.amount, rng), 960, value=True),
                gap=42,
            )
        )
    labour, hours = est.labour_line(e, rng)
    rows.append(
        _row(
            Cell(str(len(e.lines) + 1), 90),
            Cell(labour, 170),
            Cell(hours, 760),
            Cell(est.rupees(e.labour_amount, rng), 960, value=True),
            rule=True,
            gap=42,
        )
    )
    rows += [
        _row(Cell("Sub Total", 600), Cell(est.rupees(e.subtotal, rng), 960, value=True)),
        _row(Cell("GST on parts @ 28%", 560), Cell(est.rupees(e.parts_gst, rng), 960, value=True)),
        _row(
            # Fixed format, no draw: the random stream (and so the rest of the set) is unchanged.
            Cell("GST on labour @ 18%", 560),
            Cell(f"Rs {est.indian_grouping(e.labour_gst)}", 960, value=True),
        ),
        _row(
            Cell("Grand Total (incl. GST)", 520, bold=True),
            Cell(total_text, 960, value=True, bold=True),
            rule=True,
        ),
        _row(
            Cell(
                "Subject to survey and approval by the insurer. Valid 15 days."
                if not invoice
                else "Received the vehicle in good condition after repairs.",
                80,
                size=22,
            )
        ),
        _row(Cell(f"For {garage}", 800, size=24), gap=90),
        _row(Cell("Authorised Signatory", 820, size=22)),
    ]
    kind = "repair_invoice" if invoice else "repair_estimate"
    amount_field = "invoice_amount" if invoice else "estimate_amount"
    doc = Doc(
        kind=kind,
        ref="invoice" if invoice else "estimate",
        pages=[Layout(rows)],
        readable={
            "garage": garage,
            "number": number,
            "plate": plate,
            "claim_ref": claim_id,
            "total": total_text,
            **{f"line_{i}": line.written[:44] for i, line in enumerate(e.lines, 1)},
        },
        expected={
            "garage_name": garage,
            amount_field: f"{e.total}.00",
            "vehicle_reg": {"value_of": "vehicle.plate"},
        },
        meta={
            "plate_written_as": plate_form,
            "items": [line.item for line in e.lines],
            "items_written": [line.written for line in e.lines],
            "peril_list": peril_list,
        },
    )
    return doc, e


def police_report(
    ident: Identity,
    claim_id: str,
    incident: str,
    occurred: date,
    place: str,
    items: list[str],
    rng: random.Random,
    other_name: str,
    injured: str | None = None,
    injury: tuple[str, str] | None = None,
) -> Doc:
    """`injured` names the victim in the 2022 form fields; `injury` (description, hospital)
    adds the injury to the brief facts as real FIRs often do (plan B, ADR-164). An FIR is
    never a declared medical report, so this health text has no ADR-072 protection."""
    station = rng.choice(STATIONS)
    fir = f"{rng.randint(1, 1450):04d}/{occurred.year}"
    lodged = occurred + timedelta(days=rng.choice((0, 0, 1, 2)))
    plate, plate_form = written("vehicle.plate", ident.plate, rng)
    name, _ = written("personal.name", ident.name, rng)
    phone, _ = written("personal.phone", ident.phone, rng)
    sections = {
        "theft": "303(2) BNS",
        "vandalism": "324(4) BNS",
        "collision": "281, 125(a) BNS",
        "fire": "Accidental fire, no offence",
        "flood": "General diary entry",
    }[incident]
    facts = {
        "theft": f"The complainant states that his/her car {plate} parked at {place} was "
        f"found with {', '.join(items[:3])} stolen. Unknown accused.",
        "vandalism": f"The complainant states that unknown persons damaged the car {plate} at "
        f"{place} with stones during the night.",
        "collision": f"The complainant states that a lorry, number not noted, hit the car {plate} "
        f"at {place} and drove away.",
    }.get(incident, f"Report of loss to car {plate} at {place}.")
    if injured is not None and injury is not None:
        facts += f" {injured} sustained {injury[0].lower()} and was taken to {injury[1]}."
    rows = [
        _row(Cell("FIRST INFORMATION REPORT", 330, bold=True, size=34), gap=50),
        _row(Cell("(Under Section 173 B.N.S.S.)", 420, size=22), rule=True),
        _row(
            Cell(f"District: {ident.city}", 80),
            Cell(f"P.S.: {station}", 520),
            Cell(f"Year: {occurred.year}", 940),
        ),
        _row(
            Cell("FIR No.:", 80),
            Cell(fir, 220, value=True),
            Cell(f"Date: {_d(lodged)}", 520),
            Cell(f"Sections: {sections}", 800, size=22),
        ),
        _row(
            Cell("Occurrence of offence, date:", 80),
            Cell(_d(occurred), 470, value=True),
            Cell(f"Time: {rng.randint(0, 23):02d}:{rng.choice(('00', '15', '30', '45'))} hrs", 760),
        ),
        _row(Cell("Place of occurrence:", 80), Cell(place[:48], 380, value=True)),
        _row(Cell("Complainant / Informant:", 80), Cell(name, 440, value=True)),
        _row(Cell("Father's / Husband's name:", 80), Cell(other_name, 440, value=True)),
        _row(
            Cell("Mobile:", 80),
            Cell(phone, 220, value=True),
            Cell(f"Ref: {claim_id}", 760),
            rule=True,
        ),
    ]
    if incident == "collision":
        # Fields of the accident report form in the CMV (Fifth Amendment) Rules 2022 (ADR-161):
        # vehicles involved, victims, investigating officer, intimation to the Claims Tribunal.
        rows += [
            _row(
                Cell("Vehicles involved:", 80),
                Cell(f"(1) {plate} (2) Goods carrier, not traced", 380),
            ),
            _row(
                Cell("Injured / deceased:", 80),
                Cell("Nil" if injured is None else f"{injured} (injured)", 380, value=True),
            ),
            _row(Cell("Investigating Officer:", 80), Cell(f"S.I., P.S. {station}", 380)),
            _row(
                Cell("FAR to Claims Tribunal within 48 hrs:", 80),
                Cell("Yes", 620),
                rule=True,
            ),
        ]
    rows += [_row(Cell("Brief facts:", 80, bold=True))]
    words = facts.split()
    line, lines = "", []
    for word in words:
        if len(line) + len(word) > 64:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    lines.append(line)
    rows += [_row(Cell(text, 80), gap=40) for text in lines]
    rows += [_row(Cell(f"Officer in charge, P.S. {station}", 700, size=22), gap=80)]
    return Doc(
        kind="police_report",
        ref="police",
        pages=[Layout(rows)],
        readable={"fir": fir, "date": _d(occurred), "station": station, "plate": plate},
        expected={"police_report_number": fir, "incident_date": occurred.isoformat()},
        meta={
            "plate_written_as": plate_form,
            "lodged": lodged.isoformat(),
            **(
                {}
                if injury is None
                else {
                    "injury_described": True,
                    "health_text": [{"data_class": "health.diagnosis", "value": injury[0]}],
                }
            ),
        },
    )


def schedule(
    ident: Identity,
    period: tuple[date, date],
    add_ons: list[str],
    idv: int,
    first_registered: date,
    rng: random.Random,
) -> Doc:
    """Certificate of insurance cum policy schedule, laid out as a dense table (digital)."""
    names = {
        "ZD-1": "Zero Depreciation (ZD-1)",
        "EP-1": "Engine Protection (EP-1)",
        "CON-1": "Consumables (CON-1)",
        "RSA-1": "Roadside Assistance (RSA-1)",
    }
    cover = ", ".join(names[a] for a in add_ons) if add_ons else "None"
    start, end = period
    rows = [
        _row(Cell(INSURER, 80, bold=True, size=30), gap=46),
        _row(
            Cell(
                "CERTIFICATE OF INSURANCE CUM POLICY SCHEDULE - PRIVATE CAR PACKAGE POLICY",
                80,
                bold=True,
                size=22,
            )
        ),
        _row(Cell("Form 51 of the Central Motor Vehicles Rules, 1989", 80, size=20), rule=True),
        _row(
            Cell("Policy No.", 80, size=22),
            Cell(ident.policy, 330, value=True, size=22),
            Cell("Product", 680, size=22),
            Cell("MOTOR-PKG, wording 2026.1", 820, size=22),
        ),
        _row(
            Cell("Insured", 80, size=22),
            Cell(ident.name, 330, value=True, size=22),
            Cell("Issued at", 680, size=22),
            Cell(ident.city, 820, size=22),
        ),
        _row(Cell("Address", 80, size=22), Cell(ident.address[:70], 330, value=True, size=20)),
        _row(
            Cell("Period of Insurance", 80, size=22),
            Cell(
                f"From 00:00 hrs of {_d(start)} To Midnight of {_d(end)}", 330, value=True, size=22
            ),
            rule=True,
        ),
        _row(
            Cell("Regn. No.", 80, size=22),
            Cell(ident.plate, 330, value=True, size=22),
            Cell("Make / Model", 680, size=22),
            Cell(rng.choice(MODELS), 840, size=22),
        ),
        _row(
            Cell("Engine No.", 80, size=22),
            Cell(ident.engine, 330, value=True, size=22),
            Cell("Chassis No.", 680, size=22),
            Cell(ident.vin, 840, value=True, size=22),
        ),
        _row(
            Cell("Year of Mfg.", 80, size=22),
            Cell(str(first_registered.year), 330, size=22),
            Cell("Cubic Capacity", 680, size=22),
            Cell(f"{rng.choice((1197, 1199, 1462, 1497, 998))} cc", 840, size=22),
        ),
        _row(
            Cell("IDV (Rs)", 80, size=22),
            Cell(est.indian_grouping(idv), 330, value=True, size=22),
            Cell("NCB", 680, size=22),
            Cell(f"{rng.choice((0, 20, 25, 35, 45, 50))}%", 840, size=22),
            rule=True,
        ),
        _row(Cell("Add-on covers", 80, size=22), Cell(cover, 330, value=True, size=20)),
        _row(Cell("Compulsory deductible: as per Table 3 of the wording", 80, size=20)),
        _row(
            Cell(
                "Limitations as to use: any purpose other than hire or reward, carriage of "
                "goods (other than",
                80,
                size=18,
            ),
            gap=32,
        ),
        _row(
            Cell(
                "samples or personal luggage), organised racing, pace making, speed testing, "
                "reliability trials.",
                80,
                size=18,
            )
        ),
        _row(
            Cell(
                "Driver: any person holding an effective driving licence at the time of the "
                "accident (DF-4).",
                80,
                size=18,
            )
        ),
        _row(
            Cell(
                "Geographical area: India. Subject to the terms, exceptions and conditions of "
                "the wording.",
                80,
                size=18,
            )
        ),
    ]
    return Doc(
        kind="policy_schedule",
        ref="schedule",
        pages=[Layout(rows)],
        readable={"policy": ident.policy, "period": f"{_d(start)} {_d(end)}", "plate": ident.plate},
        expected={
            "policy_number": {"value_of": "policy.number"},
            "vehicle_reg": {"value_of": "vehicle.plate"},
        },
        meta={"add_ons": add_ons, "period": [start.isoformat(), end.isoformat()]},
    )


def licence_copy(
    ident: Identity, valid_till: date, issued: date, rng: random.Random, other_name: str
) -> Doc:
    number, form = written("personal.licence", ident.licence, rng)
    rows = [
        _row(Cell("UNION OF INDIA - DRIVING LICENCE", 260, bold=True, size=30), gap=50),
        _row(Cell(f"Issued by: RTO {ident.city}", 80, size=22), rule=True),
        _row(Cell("DL No.:", 80), Cell(number, 280, value=True)),
        _row(Cell("Name:", 80), Cell(ident.name.upper(), 280, value=True)),
        _row(Cell("S/D/W of:", 80), Cell(other_name.upper(), 280, value=True)),
        _row(Cell("Date of Issue:", 80), Cell(_d(issued), 340, value=True)),
        _row(Cell("Valid Till (NT):", 80), Cell(_d(valid_till), 340, value=True)),
        _row(
            Cell("Class of Vehicle:", 80),
            Cell(rng.choice(("LMV", "LMV, MCWG", "MCWG, LMV-NT")), 340),
        ),
        _row(Cell("Address:", 80), Cell(ident.address[:60], 280, value=True, size=22)),
    ]
    return Doc(
        kind="driving_licence",
        ref="licence",
        pages=[Layout(rows)],
        readable={"number": number, "valid_till": _d(valid_till)},
        expected={"driver_licence_number": {"value_of": "personal.licence"}},
        meta={"licence_written_as": form, "valid_till": valid_till.isoformat()},
    )
