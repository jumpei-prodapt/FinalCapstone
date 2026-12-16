"""A densely laid-out policy wording (W147): MOTOR-PKG 2026.1 as an insurer prints it.

The same product, version and clause codes as the sparse fixture wording
(tests/fixtures/synthetic/policy/motor_package_2026_1.json), so a claim's labels do not
change between the two, but written and laid out like a real tariff-style wording: two
columns of 8-point text, many clauses on a page, three tables (IDV by vehicle age,
depreciation by part, deductible by engine size), sub-clauses and cross-references
("subject to Section EX-2", "see General Condition CN-2"), and twelve clauses the sparse
wording does not have. The text is our own, written for this prototype.

Page numbers are not assigned by hand: the layout engine flows the clauses into the
columns and records the page each clause starts and ends on, so the JSON's pages are the
PDF's pages.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

TITLE = "Private Car Package Policy (synthetic wording, insurer layout)"
PRODUCT = "MOTOR-PKG"
VERSION = "2026.1"

IDV_TABLE = [
    ["Age of vehicle", "Depreciation for IDV"],
    ["Not exceeding 6 months", "5%"],
    ["Exceeding 6 months but not 1 year", "15%"],
    ["Exceeding 1 year but not 2 years", "20%"],
    ["Exceeding 2 years but not 3 years", "30%"],
    ["Exceeding 3 years but not 4 years", "40%"],
    ["Exceeding 4 years but not 5 years", "50%"],
]
PARTS_TABLE = [
    ["Part", "Depreciation"],
    ["Rubber, nylon, plastic parts, tyres, tubes, batteries", "50%"],
    ["Fibre glass components", "30%"],
    ["Glass parts", "Nil"],
    ["Metal parts, vehicle not over 6 months", "Nil"],
    ["Metal parts, over 6 months to 1 year", "5%"],
    ["Metal parts, over 1 year to 2 years", "10%"],
    ["Metal parts, over 2 years to 3 years", "15%"],
    ["Metal parts, over 3 years to 4 years", "25%"],
    ["Metal parts, over 4 years to 5 years", "35%"],
    ["Metal parts, over 5 years to 10 years", "40%"],
    ["Metal parts, over 10 years", "50%"],
]
DEDUCTIBLE_TABLE = [
    ["Cubic capacity", "Compulsory deductible"],
    ["Not exceeding 1500 cc", "INR 1,000"],
    ["Exceeding 1500 cc", "INR 2,000"],
]


def _table_text(rows: list[list[str]]) -> str:
    return " ".join(f"{a}: {b}." for a, b in rows[1:])


# (code, kind, title, text, table or None). Order is print order.
CLAUSES: list[tuple[str, str, str, str, list[list[str]] | None]] = [
    (
        "DF-1",
        "definition",
        "Insured vehicle and Insured's Declared Value (IDV)",
        "1.1 The Insured Vehicle means the private car described in the Schedule, including its "
        "accessories fitted by the manufacturer. 1.2 The Insured's Declared Value (IDV) is fixed "
        "at the start of each Period of Insurance as the manufacturer's listed selling price less "
        "the depreciation in Table 1, and is the most the Company pays for a total loss or "
        "constructive total loss of the Insured Vehicle (see also Section OD-1 and General "
        "Condition CN-6). Table 1: " + _table_text(IDV_TABLE),
        IDV_TABLE,
    ),
    (
        "DF-2",
        "definition",
        "Period of insurance",
        "2.1 Cover under every Section applies only to an accident, loss or damage that happens "
        "within the Period of Insurance stated in the Schedule, from 00:00 hours of the start "
        "date to midnight of the expiry date. 2.2 Nothing in this Policy covers an event before "
        "the start date or after the expiry date, whatever the date the loss is notified (see "
        "General Condition CN-1).",
        None,
    ),
    (
        "DF-4",
        "definition",
        "Authorised driver",
        "Any person driving on the Insured's order or with the Insured's permission, provided "
        "that the person holds an effective driving licence to drive the Insured Vehicle at the "
        "time of the accident and is not disqualified from holding one; a learner's licence "
        "holder is an authorised driver only with a licensed instructor beside them as the "
        "Motor Vehicles Act 1988 and its rules require. See Exclusion EX-3.",
        None,
    ),
    (
        "DF-5",
        "definition",
        "Geographical area",
        "India. Cover outside India needs an endorsement and the additional premium shown in it.",
        None,
    ),
    (
        "OD-1",
        "cover",
        "Section I: Loss of or damage to the Insured Vehicle",
        "The Company will indemnify the Insured against loss of or damage to the Insured Vehicle "
        "and its accessories whilst thereon by any of the perils in Sections OD-2.1 to OD-2.5, "
        "subject to the depreciation in Section OD-3, the deductible in Section OD-4, the "
        "exclusions in Sections EX-1 to EX-8 and the General Conditions. The Company may repair, "
        "reinstate or replace the vehicle or any part of it, or pay in cash the amount of the "
        "loss, not exceeding the IDV (Definition DF-1).",
        None,
    ),
    (
        "OD-2.1",
        "cover",
        "Accidental external means",
        "(a) Loss or damage by accidental external means, including collision or overturning, "
        "impact with another vehicle or object, a rear-end collision, or damage in transit by "
        "road, rail, inland waterway, lift, elevator or air. (b) Damage from a cause internal "
        "to the vehicle, such as mechanical or electrical breakdown, is not accidental external "
        "means (Exclusion EX-1).",
        None,
    ),
    (
        "OD-2.2",
        "cover",
        "Fire, explosion, self-ignition and lightning",
        "Loss or damage by fire, explosion, self-ignition or lightning. Fire caused by an "
        "electrical short circuit is covered under this Section; the cost of the circuit that "
        "failed is not (Exclusion EX-1).",
        None,
    ),
    (
        "OD-2.3",
        "cover",
        "Burglary, housebreaking and theft",
        "Loss of the Insured Vehicle or of its parts or accessories by burglary, housebreaking "
        "or theft, and damage done in the attempt. A First Information Report lodged with the "
        "police is required (General Condition CN-2(c)), and a claim for theft of the whole "
        "vehicle also needs the police's non-traceable report.",
        None,
    ),
    (
        "OD-2.4",
        "cover",
        "Riot, strike and malicious act",
        "Loss or damage by riot, strike, malicious act or terrorist activity, and by any other "
        "act of a person or group acting with intent to damage, whether or not during a civil "
        "commotion.",
        None,
    ),
    (
        "OD-2.5",
        "cover",
        "Flood and other natural perils",
        "Loss or damage by earthquake (fire and shock), flood, inundation, typhoon, hurricane, "
        "storm, tempest, cyclone, hailstorm, frost, landslide or rockslide. Damage to the engine "
        "from water that enters it in a flood is subject to Exclusion EX-2 unless add-on EP-1 is "
        "shown in the Schedule.",
        None,
    ),
    (
        "OD-3",
        "condition",
        "Depreciation on parts replaced",
        "In a partial loss the Company deducts depreciation from the cost of parts replaced at "
        "the rates in Table 2, unless add-on ZD-1 is shown in the Schedule. Painting is "
        "depreciated as metal at 50% of the paint material cost. Table 2: "
        + _table_text(PARTS_TABLE),
        PARTS_TABLE,
    ),
    (
        "OD-4",
        "condition",
        "Compulsory deductible",
        "The Insured bears the compulsory deductible in Table 3 for each claim under Section I, "
        "in addition to any voluntary deductible shown in the Schedule. Table 3: "
        + _table_text(DEDUCTIBLE_TABLE),
        DEDUCTIBLE_TABLE,
    ),
    (
        "TP-1",
        "cover",
        "Section II: Liability to third parties",
        "The Company will indemnify the Insured against all sums the Insured becomes legally "
        "liable to pay for death of or bodily injury to any person, and for damage to property "
        "other than property of the Insured, caused by or arising out of the use of the Insured "
        "Vehicle, as the Motor Vehicles Act 1988 requires.",
        None,
    ),
    (
        "PA-1",
        "cover",
        "Section III: Personal accident cover for the owner-driver",
        "The Company pays the capital sum insured shown in the Schedule for death or permanent "
        "total disablement of the registered owner-driver from injury sustained while driving, "
        "mounting into or dismounting from the Insured Vehicle, provided the owner-driver holds "
        "an effective driving licence (Definition DF-4).",
        None,
    ),
    (
        "EX-1",
        "exclusion",
        "Wear and tear, breakdown and consequential loss",
        "The Company is not liable for consequential loss, depreciation, wear and tear, "
        "mechanical or electrical breakdown, failures or breakages, or damage to tyres and tubes "
        "unless the vehicle is damaged at the same time.",
        None,
    ),
    (
        "EX-2",
        "exclusion",
        "Water ingression into the engine",
        "Save as provided under add-on EP-1 where shown in the Schedule, the Company is not "
        "liable under Section I for hydrostatic lock, or for any other damage to the engine or "
        "its parts caused by water entering the engine, whether the engine was cranked or "
        "driven in water or not; damage to the rest of the vehicle by the same flood remains "
        "covered under Section OD-2.5.",
        None,
    ),
    (
        "EX-3",
        "exclusion",
        "Driver not licensed or under the influence",
        "The Company is not liable for any accidental loss, damage or liability while the "
        "Insured Vehicle is driven by a person who is not an authorised driver (Definition DF-4), "
        "including a person whose licence has expired, been suspended or does not cover the "
        "class of vehicle, or by a person under the influence of alcohol or drugs.",
        None,
    ),
    (
        "EX-4",
        "exclusion",
        "Use outside the limitations as to use",
        "Loss while the vehicle is used for hire or reward, carriage of goods other than "
        "samples or personal luggage, organised racing, pace making, speed testing or "
        "reliability trials.",
        None,
    ),
    (
        "EX-5",
        "exclusion",
        "War and nuclear perils",
        "Loss directly or indirectly caused by war, invasion, act of foreign enemy, hostilities, "
        "civil war, rebellion, revolution, mutiny, or by nuclear weapons material or ionising "
        "radiation.",
        None,
    ),
    (
        "EX-6",
        "exclusion",
        "Outside the geographical area",
        "Loss occurring outside the Geographical Area (Definition DF-5).",
        None,
    ),
    (
        "EX-7",
        "exclusion",
        "Contractual liability",
        "Any liability assumed by agreement that "
        "would not attach in the absence of that agreement.",
        None,
    ),
    (
        "EX-8",
        "exclusion",
        "Electrical and mechanical failures of accessories",
        "Failure of electrical or electronic accessories not caused by a peril of Section OD-2, "
        "subject to Section OD-2.2 for fire.",
        None,
    ),
    (
        "CN-1",
        "condition",
        "Notice of loss",
        "Notice shall be given in writing to the Company immediately upon the occurrence of any "
        "accident, loss or damage and in any event within 7 days. Notice given later is "
        "considered with the Insured's written reasons and reviewed by an officer of the "
        "Company; it does not by itself end the cover of Definition DF-2.",
        None,
    ),
    (
        "CN-2",
        "condition",
        "Documents",
        "(a) Claim form, copy of the registration certificate and of the driving licence of the "
        "driver at the time of the loss. (b) Repair estimate from the workshop and photographs "
        "of the damage before repair. (c) For theft, riot, malicious act and third party "
        "injury, a copy of the First Information Report. (d) The final repair invoice and "
        "payment receipt before settlement.",
        None,
    ),
    (
        "CN-3",
        "condition",
        "Duty to prevent further loss",
        "The Insured shall take all reasonable steps to safeguard the vehicle from further loss "
        "or damage. A vehicle that stalls in water shall not be restarted (see Exclusion EX-2).",
        None,
    ),
    (
        "CN-4",
        "condition",
        "Survey and inspection",
        "No repair other than what is necessary to move the vehicle shall be done before the "
        "Company's surveyor has inspected it, unless the Company agrees in writing.",
        None,
    ),
    (
        "CN-5",
        "condition",
        "Arbitration",
        "A difference as to the quantum to be paid, liability being admitted, is referred to "
        "arbitration under the Arbitration and Conciliation Act 1996.",
        None,
    ),
    (
        "CN-6",
        "condition",
        "Total loss",
        "The vehicle is a constructive total loss when the aggregate cost of retrieval and "
        "repair, subject to the terms of this Policy, exceeds 75% of the IDV (Definition DF-1).",
        None,
    ),
    (
        "CN-7",
        "condition",
        "No claim bonus",
        "The no claim bonus earned on Section I is lost in the Period of Insurance in which a "
        "claim is made, except a claim under add-on RSA-1 if shown in the Schedule.",
        None,
    ),
    (
        "ZD-1",
        "add_on",
        "Zero depreciation",
        "Where the Schedule shows this add-on, the depreciation of Section OD-3 and Table 2 does "
        "not apply to parts replaced, for not more than two claims in one Period of Insurance; "
        "the deductible of Section OD-4 still applies.",
        None,
    ),
    (
        "EP-1",
        "add_on",
        "Engine protection",
        "Where the Schedule shows this add-on, the Company indemnifies the Insured for damage to "
        "the engine and gearbox caused by water ingression, hydrostatic lock or leakage of "
        "lubricating oil, notwithstanding Exclusion EX-2; the deductible of Section OD-4 "
        "applies.",
        None,
    ),
]


class _Marker(Flowable):
    """A zero-size flowable that records the page it lands on."""

    def __init__(self, code: str, edge: str, pages: dict[str, list[int]]) -> None:
        super().__init__()
        self.code, self.edge, self.pages = code, edge, pages
        self.width = self.height = 0

    def wrap(self, *_args: Any) -> tuple[int, int]:
        return 0, 0

    def draw(self) -> None:
        self.pages.setdefault(self.code, [0, 0])[0 if self.edge == "start" else 1] = (
            self.canv.getPageNumber()
        )


def build(pdf_path: Path) -> dict[str, Any]:
    """Write the dense PDF and return the wording JSON (WordingIn) with its real pages."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pages: dict[str, list[int]] = {}
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=8.6, leading=10.6, spaceAfter=2)
    head = ParagraphStyle(
        "head", fontName="Helvetica-Bold", fontSize=8.8, leading=10.8, spaceBefore=4
    )
    section = ParagraphStyle(
        "section", fontName="Helvetica-Bold", fontSize=9.5, leading=12, spaceBefore=4
    )
    story: list[Flowable] = [
        Paragraph(TITLE + " - wording version " + VERSION, section),
        Paragraph(
            "Read this wording with the Schedule. Words defined in Section DF "
            "have the same meaning wherever they appear.",
            body,
        ),
    ]
    groups = {
        "DF": "DEFINITIONS",
        "OD": "SECTION I - OWN DAMAGE",
        "TP": "SECTION II - THIRD PARTY",
        "PA": "SECTION III - PERSONAL ACCIDENT",
        "EX": "GENERAL EXCLUSIONS",
        "CN": "GENERAL CONDITIONS",
        "ZD": "ADD-ON COVERS (only where shown in the Schedule)",
    }
    seen: set[str] = set()
    for code, _kind, title, text, table in CLAUSES:
        prefix = code.split("-")[0]
        if prefix in groups and groups[prefix] not in seen:
            seen.add(groups[prefix])
            story.append(Paragraph(groups[prefix], section))
        story.append(_Marker(code, "start", pages))
        story.append(Paragraph(f"{code}  {title}", head))
        printed = text.rsplit(" Table ", 1)[0] if table else text
        story.append(Paragraph(printed, body))
        if table:
            grid = Table(table, colWidths=[54 * mm, 30 * mm])
            grid.setStyle(
                TableStyle(
                    [
                        ("FONT", (0, 0), (-1, -1), "Helvetica", 6.8),
                        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 6.8),
                        ("GRID", (0, 0), (-1, -1), 0.3, "#555555"),
                        ("TOPPADDING", (0, 0), (-1, -1), 1),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                    ]
                )
            )
            story.append(grid)
            story.append(Spacer(1, 2))
        story.append(_Marker(code, "end", pages))
    width, height = A4
    gap = 6 * mm
    column = (width - 2 * 14 * mm - gap) / 2
    frames = [
        Frame(14 * mm, 16 * mm, column, height - 32 * mm, id="left"),
        Frame(14 * mm + column + gap, 16 * mm, column, height - 32 * mm, id="right"),
    ]

    def furniture(canvas: Any, doc: Any) -> None:
        canvas.setFont("Helvetica", 6.5)
        canvas.drawString(14 * mm, height - 10 * mm, f"{TITLE} | UIN SYN-MOT-P-{VERSION}")
        canvas.drawRightString(width - 14 * mm, 9 * mm, f"Page {doc.page}")

    doc = BaseDocTemplate(str(pdf_path), pagesize=A4, invariant=1, title=TITLE)
    doc.addPageTemplates([PageTemplate(id="two", frames=frames, onPage=furniture)])
    doc.build(story)
    total = max(end for _start, end in pages.values())
    clauses = [
        {
            "clause_code": code,
            "kind": kind,
            "title": title,
            "text": text,
            "page_start": pages[code][0],
            "page_end": pages[code][1],
        }
        for code, kind, title, text, _table in CLAUSES
    ]
    return {
        "product_code": PRODUCT,
        "version": VERSION,
        "title": TITLE,
        "effective_from": "2026-04-01",
        "effective_to": None,
        "pages": total,
        "clauses": clauses,
    }


def sparse(root: Path) -> dict[str, Any]:
    """The fixture wording of the same product and version, unchanged."""
    import json

    path = root / "tests" / "fixtures" / "synthetic" / "policy" / "motor_package_2026_1.json"
    return copy.deepcopy(json.loads(path.read_text("utf-8")))


def clauses_per_page(wording: dict[str, Any]) -> dict[int, int]:
    """How many clauses start on each page (the density W147 is about)."""
    out: dict[int, int] = {}
    for clause in wording["clauses"]:
        out[clause["page_start"]] = out.get(clause["page_start"], 0) + 1
    return dict(sorted(out.items()))
