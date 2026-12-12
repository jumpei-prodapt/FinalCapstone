"""Synthetic private-car package policy wording: structured clauses and a paged PDF.

The wording is written for this prototype. It is not an insurer's or a regulator's text.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from scripts.datagen.common import write_json

PRODUCT_CODE = "MOTOR-PKG"
VERSION = "2026.1"
TITLE = "Private Car Package Policy (synthetic wording)"

# One inner list per page: (clause_code, kind, title, text).
PAGES: list[list[tuple[str, str, str, str]]] = [
    [
        (
            "DF-1",
            "definition",
            "Insured vehicle and IDV",
            "The insured vehicle is the private car named in the schedule. The insured "
            "declared value (IDV) is the most we pay for a total loss of that vehicle.",
        ),
        (
            "DF-2",
            "definition",
            "Period of insurance",
            "Cover applies only to an accident that happens within the period of insurance "
            "shown in the schedule.",
        ),
    ],
    [
        (
            "OD-1",
            "cover",
            "Own damage: what we pay",
            "We pay the reasonable cost of repairing or replacing parts of the insured "
            "vehicle lost or damaged by a peril listed in clauses OD-2.1 to OD-2.5.",
        ),
        (
            "OD-2.1",
            "cover",
            "Accidental external means",
            "Loss or damage caused by accidental external means, including a collision with "
            "another vehicle such as a rear-end collision, is covered.",
        ),
        (
            "OD-2.2",
            "cover",
            "Fire and explosion",
            "Loss or damage caused by fire, explosion, self-ignition or lightning is covered.",
        ),
        (
            "OD-2.3",
            "cover",
            "Theft",
            "Loss of the vehicle or its parts by burglary or theft "
            "is covered. A police first information report is required.",
        ),
        (
            "OD-2.4",
            "cover",
            "Riot and malicious damage",
            "Damage caused by riot, strike or a malicious act is covered.",
        ),
    ],
    [
        (
            "OD-2.5",
            "cover",
            "Flood and natural perils",
            "Loss or damage caused by flood, inundation, storm, cyclone, hailstorm, landslide "
            "or earthquake is covered. Water damage to the engine that follows from flood is "
            "subject to exclusion EX-2.",
        ),
        (
            "OD-3",
            "condition",
            "Depreciation on replaced parts",
            "Without the zero depreciation add-on, we deduct depreciation from replaced parts: "
            "50 percent for rubber, plastic and nylon parts, 30 percent for fibre parts and a "
            "rate based on vehicle age for metal parts.",
        ),
        (
            "OD-4",
            "condition",
            "Compulsory deductible",
            "The insured bears the first INR 1,000 of each own damage claim.",
        ),
    ],
    [
        (
            "TP-1",
            "cover",
            "Third party liability",
            "We pay compensation the insured is legally liable for after death of or injury to "
            "a third party, or damage to third party property, arising from use of the vehicle.",
        ),
        (
            "PA-1",
            "cover",
            "Personal accident for the owner driver",
            "We pay the sum shown in the schedule for death or permanent disability of the "
            "owner driver in an accident involving the insured vehicle.",
        ),
    ],
    [
        (
            "EX-1",
            "exclusion",
            "Wear, tear and breakdown",
            "We do not pay for wear and tear, mechanical or electrical breakdown, or "
            "consequential loss.",
        ),
        (
            "EX-2",
            "exclusion",
            "Water ingression into the engine",
            "We do not pay for hydrostatic lock or other engine damage caused by water "
            "entering the engine, including when the engine is cranked in water, unless the "
            "engine protection add-on EP-1 applies.",
        ),
        (
            "EX-3",
            "exclusion",
            "Driving without a licence or under the influence",
            "We do not pay for loss while the driver holds no valid driving licence or is "
            "under the influence of alcohol or drugs.",
        ),
    ],
    [
        (
            "CN-1",
            "condition",
            "Notice of loss",
            "The insured must tell us about a loss within 7 days. Late notice needs a written "
            "explanation and is reviewed by a person.",
        ),
        (
            "CN-2",
            "condition",
            "Documents",
            "A claim needs the claim form, the driving licence, the registration certificate, "
            "a repair estimate and photographs of the damage. Theft and third party injury "
            "also need a police report.",
        ),
    ],
    [
        (
            "ZD-1",
            "add_on",
            "Zero depreciation add-on",
            "Where the schedule shows this add-on, the depreciation deduction of clause OD-3 "
            "does not apply, for at most two claims in a period of insurance.",
        ),
        (
            "EP-1",
            "add_on",
            "Engine protection add-on",
            "Where the schedule shows this add-on, engine damage from water ingression or "
            "leakage of lubricant is covered, despite exclusion EX-2.",
        ),
    ],
]


def wording() -> dict[str, object]:
    return {
        "product_code": PRODUCT_CODE,
        "version": VERSION,
        "title": TITLE,
        "effective_from": "2026-04-01",
        "effective_to": None,
        "pages": len(PAGES),
        "clauses": [
            {
                "clause_code": code,
                "kind": kind,
                "title": title,
                "text": text,
                "page_start": page,
                "page_end": page,
            }
            for page, clauses in enumerate(PAGES, start=1)
            for code, kind, title, text in clauses
        ],
    }


def build(out: Path) -> None:
    write_json(out, "policy/motor_package_2026_1.json", wording())
    path = out / "policy/motor_package_2026_1.pdf"
    width, height = A4
    pdf = Canvas(str(path), pagesize=A4, invariant=1)
    pdf.setTitle(TITLE)
    for page, clauses in enumerate(PAGES, start=1):
        pdf.setFont("Helvetica", 9)
        pdf.drawString(56, height - 40, f"{TITLE} - version {VERSION}")
        pdf.drawRightString(width - 56, 32, f"Page {page} of {len(PAGES)}")
        y = height - 80
        for code, _kind, title, text in clauses:
            pdf.setFont("Helvetica-Bold", 12)
            pdf.drawString(56, y, f"{code}  {title}")
            y -= 18
            pdf.setFont("Helvetica", 11)
            for line in simpleSplit(text, "Helvetica", 11, width - 112):
                pdf.drawString(56, y, line)
                y -= 15
            y -= 16
        pdf.showPage()
    pdf.save()
