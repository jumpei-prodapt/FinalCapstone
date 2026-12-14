"""The nine further synthetic motor wordings of ADR-104, next to MOTOR-PKG 2026.1 (policy.py).

Modelled on the structure of the standard (erstwhile India Motor Tariff) package form and the
add-on terms in public Indian sources (ADR-112 lists them, with the dates checked). The text
is written for this prototype and paraphrased: it is no insurer's or regulator's wording.
Amounts not verified against a source (deductibles, towing limits) are synthetic.

Clause codes keep one meaning in every wording (ADR-104): DF-3 names the Section I perils a
cover insures, in plain words, and a cover that does not insure a peril has no clause for it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from scripts.datagen.common import write_json

Clause = tuple[str, str, str, str]  # (clause_code, kind, title, text)

# Page geometry shared with policy.py: one clause is 18 + 15 per line + 16 points high.
TOP = A4[1] - 80
BOTTOM = 60
TEXT_WIDTH = A4[0] - 112

CAR = "car"
TWO_WHEELER = "two_wheeler"

# --- the clause library ---

PERIL_NAMES = {
    "OD-2.1": "accidental external means such as a collision, overturning or a skid",
    "OD-2.2": "fire, explosion, self-ignition or lightning",
    "OD-2.3": "burglary, housebreaking or theft",
    "OD-2.4": "riot, strike, a malicious act or terrorist activity",
    "OD-2.5": "flood, inundation, storm, cyclone, hailstorm and other natural perils",
    "OD-2.6": "earthquake, landslide or rockslide",
    "OD-2.7": "transit by road, rail, inland waterway, lift, elevator or air",
}
ALL_PERILS = tuple(PERIL_NAMES)

ADD_ON_NAMES = {
    "ZD-1": "zero depreciation",
    "EP-1": "engine protection",
    "EVB-1": "EV battery protection",
    "RTI-1": "return to invoice",
    "CON-1": "consumables",
    "KEY-1": "key replacement",
    "NCB-1": "no claim bonus protection",
    "RSA-1": "roadside assistance",
}


def _vehicle(kind: str) -> str:
    return "private car" if kind == CAR else "motorised two-wheeler"


def _deductible(kind: str) -> int:
    """Compulsory deductible in rupees: synthetic (the tariff's GR.40 amounts were not read)."""
    return 1000 if kind == CAR else 500


def _towing(kind: str) -> int:
    """Towing to the nearest repairer, in rupees: car as the standard form; two-wheeler
    synthetic."""
    return 1500 if kind == CAR else 500


def _rupees(amount: int) -> str:
    return f"INR {amount:,}"


def df_1(kind: str) -> Clause:
    return (
        "DF-1",
        "definition",
        "Insured vehicle and IDV",
        f"The insured vehicle is the {_vehicle(kind)} named in the schedule. The insured "
        "declared value (IDV) is the manufacturer's listed price adjusted for the age of the "
        "vehicle, and is the most we pay for a total loss. The vehicle is a constructive total "
        "loss when the cost of retrieving and repairing it would exceed 75 percent of the IDV.",
    )


def df_2(bundled: bool = False) -> Clause:
    if bundled:
        text = (
            "Own damage cover runs for the one-year own damage period shown in the schedule; "
            "third party cover runs for the three-year period shown there. Cover applies only "
            "to loss, damage or liability that happens within the period that applies to it."
        )
    else:
        text = (
            "Cover applies only to loss, damage or liability that happens within the period of "
            "insurance shown in the schedule."
        )
    return ("DF-2", "definition", "Period of insurance", text)


def df_3(text: str) -> Clause:
    return ("DF-3", "definition", "Sections and perils insured", text)


def _peril_list(perils: tuple[str, ...]) -> str:
    names = [PERIL_NAMES[code] for code in perils]
    return "; ".join(names[:-1]) + "; and " + names[-1] if len(names) > 1 else names[0]


def od_1(kind: str, perils: tuple[str, ...], section: str = "") -> Clause:
    lead = f"{section}: own damage" if section else "Own damage"
    first, last = perils[0], perils[-1]
    span = f"clauses {first} to {last}" if first != last else f"clause {first}"
    return (
        "OD-1",
        "cover",
        f"{lead}: what we pay",
        "We pay the reasonable cost of repairing or replacing parts of the insured vehicle "
        f"lost or damaged by a peril listed in {span}, and the reasonable cost of moving the "
        f"disabled vehicle to the nearest repairer, up to {_rupees(_towing(kind))} for any one "
        "accident.",
    )


def od_1_total_loss() -> Clause:
    return (
        "OD-1",
        "cover",
        "Own damage: total loss only",
        "We pay the IDV, less the compulsory deductible, when the insured vehicle becomes a "
        "total loss or a constructive total loss through collision or other accidental means, "
        "fire, theft, riot or a malicious act, flood or another natural peril, earthquake, "
        "landslide or transit. We pay nothing for damage that can be repaired.",
    )


def peril(code: str, kind: str, ev: bool = False) -> Clause:
    if code == "OD-2.1":
        return (
            code,
            "cover",
            "Accidental external means",
            "Loss or damage caused by accidental external means, such as a collision with "
            "another vehicle or object, overturning or a skid, is covered.",
        )
    if code == "OD-2.2":
        return (
            code,
            "cover",
            "Fire, explosion, self-ignition and lightning",
            "Loss or damage caused by fire, explosion, self-ignition or lightning is covered.",
        )
    if code == "OD-2.3":
        text = (
            "Loss of the vehicle or its parts by burglary, housebreaking or theft is covered. "
            "A police first information report is required."
        )
        if kind == TWO_WHEELER:
            text += (
                " Theft of accessories is covered only if the vehicle itself is stolen at the "
                "same time."
            )
        return (code, "cover", "Burglary, housebreaking and theft", text)
    if code == "OD-2.4":
        return (
            code,
            "cover",
            "Riot, strike, malicious act and terrorism",
            "Damage caused by riot, strike, a malicious act or terrorist activity is covered.",
        )
    if code == "OD-2.5":
        part = "the traction battery or electric motor" if ev else "the engine"
        return (
            code,
            "cover",
            "Flood and natural perils",
            "Loss or damage caused by flood, inundation, storm, tempest, typhoon, hurricane, "
            f"cyclone, hailstorm or frost is covered. Damage caused by water entering {part} "
            "is subject to exclusion EX-2.",
        )
    if code == "OD-2.6":
        return (
            code,
            "cover",
            "Earthquake, landslide and rockslide",
            "Loss or damage caused by earthquake, by fire or shock, or by landslide or "
            "rockslide is covered.",
        )
    if code == "OD-2.7":
        return (
            code,
            "cover",
            "Transit",
            "Loss or damage while the vehicle is carried by road, rail, inland waterway, lift, "
            "elevator or air is covered.",
        )
    raise ValueError(code)


def od_3() -> Clause:
    return (
        "OD-3",
        "condition",
        "Depreciation on replaced parts",
        "Without the zero depreciation add-on, we deduct depreciation from the cost of "
        "replaced parts: 50 percent for rubber, nylon and plastic parts, tyres, tubes, "
        "batteries and air bags; 30 percent for fibre glass parts; nothing for glass; and for "
        "metal and other parts a rate by the age of the vehicle, from nil up to six months to "
        "50 percent over ten years. On painting, 50 percent is deducted from the material "
        "cost, taken as a quarter of the painting bill when it is not shown apart.",
    )


def od_4(kind: str) -> Clause:
    return (
        "OD-4",
        "condition",
        "Compulsory deductible",
        f"The insured bears the first {_rupees(_deductible(kind))} of each own damage claim, "
        "including a total loss.",
    )


def tp_1(section: str = "") -> Clause:
    lead = f"{section}: third party liability" if section else "Third party liability"
    return (
        "TP-1",
        "cover",
        lead,
        "We pay compensation the insured is legally liable for after death of or injury to a "
        "third party, or damage to third party property, arising from use of the vehicle, as "
        "the motor vehicles law of 1988 requires.",
    )


def tp_2(kind: str, section: str) -> Clause:
    who = "occupants of the car" if kind == CAR else "a pillion rider"
    return (
        "TP-2",
        "cover",
        f"{section}: liability to {'occupants' if kind == CAR else 'pillion riders'}",
        f"Where the schedule shows this section, we pay the insured's legal liability for "
        f"death of or injury to {who}, including employees of the insured.",
    )


def pa_1(section: str = "") -> Clause:
    lead = f"{section}: personal accident" if section else "Personal accident"
    return (
        "PA-1",
        "cover",
        f"{lead} for the owner-driver",
        "We pay the capital sum shown in the schedule for death or permanent total "
        "disablement of the owner-driver in an accident involving the insured vehicle, if the "
        "owner-driver is the registered owner and holds an effective driving licence.",
    )


def ex_1() -> Clause:
    return (
        "EX-1",
        "exclusion",
        "Wear, tear, breakdown and consequential loss",
        "We do not pay for wear and tear, mechanical or electrical breakdown, failure or "
        "breakage, or consequential loss.",
    )


def ex_2(ev: bool, buy_back: str | None) -> Clause:
    part = "the traction battery, its electronics or the electric motor" if ev else "the engine"
    text = (
        f"We do not pay for damage to {part} caused by water entering it, including when "
        "the vehicle is started or cranked in water"
    )
    if buy_back:
        text += f", unless the {ADD_ON_NAMES[buy_back]} add-on {buy_back} applies."
    else:
        text += "."
    return ("EX-2", "exclusion", "Water ingression", text)


def ex_3() -> Clause:
    return (
        "EX-3",
        "exclusion",
        "Driving without a licence or under the influence",
        "We do not pay for loss or damage while the vehicle is driven by a person who does not "
        "hold an effective driving licence for it, or who is under the influence of alcohol "
        "or drugs. A holder of a learner's licence may drive within the conditions of the "
        "central motor vehicle rules of 1989.",
    )


def ex_4() -> Clause:
    return (
        "EX-4",
        "exclusion",
        "Use outside the limitations as to use",
        "We do not pay for loss, damage or liability while the vehicle is used for hire or "
        "reward, to carry goods other than samples or personal luggage, for organised racing, "
        "pace making, speed testing or reliability trials, or for any purpose of the motor "
        "trade.",
    )


def ex_5() -> Clause:
    return (
        "EX-5",
        "exclusion",
        "Outside the geographical area",
        "We do not pay for loss, damage or liability outside the geographical area, India, "
        "unless the schedule extends it.",
    )


def ex_6() -> Clause:
    return (
        "EX-6",
        "exclusion",
        "War, nuclear risks and contractual liability",
        "We do not pay for loss, damage or liability caused by war, invasion, hostilities, "
        "civil war, rebellion or military power, by ionising radiation, radioactive "
        "contamination or nuclear weapons material, or arising only from a contract.",
    )


def ex_7() -> Clause:
    return (
        "EX-7",
        "exclusion",
        "Tyres and tubes",
        "We do not pay for damage to tyres and tubes unless the vehicle is damaged at the "
        "same time; then we pay half the cost of replacing them.",
    )


def cn_1() -> Clause:
    return (
        "CN-1",
        "condition",
        "Notice of loss",
        "The insured must tell us about a loss within 7 days. Late notice needs a written "
        "explanation and is reviewed by a person.",
    )


def cn_2() -> Clause:
    return (
        "CN-2",
        "condition",
        "Documents",
        "A claim needs the claim form, the driving licence, the registration certificate, a "
        "repair estimate and photographs of the damage. Theft, malicious damage and third "
        "party injury also need a police report.",
    )


def cn_3() -> Clause:
    return (
        "CN-3",
        "condition",
        "No claim bonus",
        "A no claim bonus on the own damage premium is earned at renewal after a full year "
        "without a claim: 20, 25, 35, 45 and 50 percent after one to five such years. A claim "
        "in the year ends it, unless the no claim bonus protection add-on NCB-1 applies.",
    )


def cn_4() -> Clause:
    return (
        "CN-4",
        "condition",
        "Third party policy in force",
        "This own damage cover is valid only while a policy covering third party liability "
        "for the same vehicle is in force.",
    )


def cn_5() -> Clause:
    return (
        "CN-5",
        "condition",
        "Option form and sections",
        "The option form the insured completed at purchase forms part of this policy. The "
        "schedule shows the cover and premium of each section separately.",
    )


def add_on(code: str) -> Clause:
    texts = {
        "ZD-1": "Where the schedule shows this add-on, no depreciation is deducted under "
        "clause OD-3 from parts replaced, for at most two claims in a period of insurance. "
        "Tyres and batteries keep their depreciation.",
        "EP-1": "Where the schedule shows this add-on, we pay for damage to the engine and "
        "gear box caused by water entering the engine during flood or inundation, or by "
        "leakage of lubricant after accidental damage to the underside, despite exclusion "
        "EX-2. We do not pay for corrosion caused by delay in reporting the loss or retrieving "
        "the vehicle.",
        "EVB-1": "Where the schedule shows this add-on, we pay for damage to the traction "
        "battery, its management system, the electric motor and the charger caused by water "
        "entering them during flood or inundation, or by an accidental impact on the battery "
        "pack, despite exclusion EX-2.",
        "RTI-1": "Where the schedule shows this add-on and the vehicle is a total loss, a "
        "constructive total loss, or stolen and not recovered, we also pay the difference "
        "between the IDV and the on-road price of a new vehicle of the same make and model, "
        "including registration and road tax.",
        "CON-1": "Where the schedule shows this add-on, we pay for consumable items used up in "
        "repairing damage we cover, such as nuts, bolts, clips, oils, coolant, grease, air "
        "conditioning gas and filters. Fuel is not covered.",
        "KEY-1": "Where the schedule shows this add-on, we pay for replacing keys that are "
        "lost or stolen and the locks they fit, up to the limit shown in the schedule.",
        "NCB-1": "Where the schedule shows this add-on, the no claim bonus of clause CN-3 is "
        "kept at renewal after up to two claims in the period, if the policy is renewed "
        "within 90 days of its expiry.",
        "RSA-1": "Where the schedule shows this add-on, we arrange help when the vehicle "
        "breaks down or is disabled: towing within 50 km to the nearest authorised workshop, "
        "a battery jump-start, flat tyre help, up to 5 litres of fuel and help with lost keys.",
    }
    return (code, "add_on", f"{ADD_ON_NAMES[code].capitalize()} add-on", texts[code])


# --- the wordings ---


@dataclass(frozen=True)
class Wording:
    product_code: str
    version: str
    title: str
    effective_from: str
    effective_to: str | None
    groups: tuple[tuple[Clause, ...], ...]  # each group starts on a new page

    @property
    def file_stem(self) -> str:
        return f"{self.product_code.lower().replace('-', '_')}_{self.version.replace('.', '_')}"


def _exclusions(ev: bool, buy_back: str | None) -> tuple[Clause, ...]:
    return (ex_1(), ex_2(ev, buy_back), ex_3(), ex_4(), ex_5(), ex_6(), ex_7())


def _perils(
    kind: str, perils: tuple[str, ...] = ALL_PERILS, ev: bool = False
) -> tuple[Clause, ...]:
    return tuple(peril(code, kind, ev) for code in perils)


def _all_perils_text(kind: str) -> str:
    return (
        f"For the {_vehicle(kind)} itself, it insures loss or damage by {_peril_list(ALL_PERILS)} "
        "(clauses OD-2.1 to OD-2.7)."
    )


def pc_saod() -> Wording:
    return Wording(
        "PC-SAOD",
        "2026.1",
        "Private Car Stand-alone Own Damage Policy (synthetic wording)",
        "2026-04-01",
        None,
        (
            (
                df_1(CAR),
                df_2(),
                df_3(
                    "This is a stand-alone own damage cover. "
                    + _all_perils_text(CAR)
                    + " It gives no third party liability or personal accident cover: a "
                    "separate third party policy must be in force (condition CN-4)."
                ),
            ),
            (od_1(CAR, ALL_PERILS), *_perils(CAR)),
            (od_3(), od_4(CAR)),
            _exclusions(False, "EP-1"),
            (cn_1(), cn_2(), cn_3(), cn_4()),
            tuple(add_on(c) for c in ("ZD-1", "EP-1", "RTI-1", "CON-1", "KEY-1", "NCB-1", "RSA-1")),
        ),
    )


def pc_bundle() -> Wording:
    return Wording(
        "PC-BUNDLE",
        "2026.1",
        "Private Car Bundled Policy, one-year own damage and three-year third party "
        "(synthetic wording)",
        "2026-04-01",
        None,
        (
            (
                df_1(CAR),
                df_2(bundled=True),
                df_3(
                    "This cover is for a new private car. It insures liability to third "
                    "parties (TP-1) and personal accident to the owner-driver (PA-1). "
                    + _all_perils_text(CAR)
                ),
            ),
            (od_1(CAR, ALL_PERILS), *_perils(CAR)),
            (od_3(), od_4(CAR), tp_1(), pa_1()),
            _exclusions(False, "EP-1"),
            (cn_1(), cn_2(), cn_3()),
            tuple(add_on(c) for c in ("ZD-1", "EP-1", "RTI-1", "CON-1")),
        ),
    )


FT_PERILS = ("OD-2.2", "OD-2.3")


def pc_ft() -> Wording:
    return Wording(
        "PC-FT",
        "2026.1",
        "Private Car Liability, Fire and Theft Policy (synthetic wording)",
        "2026-04-01",
        None,
        (
            (
                df_1(CAR),
                df_2(),
                df_3(
                    "This cover insures liability to third parties (TP-1) and personal "
                    "accident to the owner-driver (PA-1). For the private car itself it insures "
                    "only loss or damage by fire, explosion, self-ignition or lightning "
                    "(OD-2.2) and by burglary, housebreaking or theft (OD-2.3). It does not "
                    "insure damage to the car by collision or other accidental means, by riot, "
                    "strike or a malicious act, by flood, storm or another natural peril, by "
                    "earthquake or landslide, or in transit."
                ),
            ),
            (od_1(CAR, FT_PERILS), *_perils(CAR, FT_PERILS), od_3(), od_4(CAR)),
            (tp_1(), pa_1()),
            _exclusions(False, None),
            (cn_1(), cn_2(), cn_3()),
        ),
    )


def pc_ev() -> Wording:
    return Wording(
        "PC-EV",
        "2026.1",
        "Electric Private Car Package Policy (synthetic wording)",
        "2026-04-01",
        None,
        (
            (
                df_1(CAR),
                df_2(),
                df_3(
                    "This cover is for a battery electric private car. It insures liability "
                    "to third parties (TP-1) and personal accident to the owner-driver (PA-1). "
                    + _all_perils_text(CAR)
                ),
            ),
            (od_1(CAR, ALL_PERILS), *_perils(CAR, ev=True)),
            (od_3(), od_4(CAR), tp_1(), pa_1()),
            _exclusions(True, "EVB-1"),
            (cn_1(), cn_2(), cn_3()),
            tuple(add_on(c) for c in ("ZD-1", "EVB-1", "RSA-1")),
        ),
    )


def _four_layers(kind: str) -> str:
    occupants = "occupants" if kind == CAR else "pillion riders"
    return (
        "This policy has four sections: Section I third party liability (TP-1), Section II "
        f"liability to {occupants} where the schedule shows it (TP-2), Section III personal "
        "accident (PA-1) and Section IV own damage where the schedule shows it. "
        + _all_perils_text(kind)
    )


def pc_pkg4l() -> Wording:
    return Wording(
        "PC-PKG4L",
        "2026.1",
        "Private Car Policy in Four Sections (synthetic wording)",
        "2026-12-15",
        None,
        (
            (df_1(CAR), df_2(), df_3(_four_layers(CAR))),
            (tp_1("Section I"), tp_2(CAR, "Section II"), pa_1("Section III")),
            (od_1(CAR, ALL_PERILS, "Section IV"), *_perils(CAR)),
            (od_3(), od_4(CAR)),
            _exclusions(False, "EP-1"),
            (cn_1(), cn_2(), cn_3(), cn_5()),
            tuple(add_on(c) for c in ("ZD-1", "EP-1", "CON-1", "RSA-1")),
        ),
    )


def tw_pkg_2026_1() -> Wording:
    return Wording(
        "TW-PKG",
        "2026.1",
        "Two-wheeler Package Policy (synthetic wording)",
        "2026-04-01",
        "2026-12-15",
        (
            (
                df_1(TWO_WHEELER),
                df_2(),
                df_3(
                    "This cover insures liability to third parties (TP-1) and personal "
                    "accident to the owner-driver (PA-1). " + _all_perils_text(TWO_WHEELER)
                ),
            ),
            (od_1(TWO_WHEELER, ALL_PERILS), *_perils(TWO_WHEELER)),
            (od_3(), od_4(TWO_WHEELER), tp_1(), pa_1()),
            _exclusions(False, None),
            (cn_1(), cn_2(), cn_3()),
            tuple(add_on(c) for c in ("ZD-1", "CON-1", "RSA-1")),
        ),
    )


def tw_pkg_2026_2() -> Wording:
    """The revision of 15 Dec 2026: four sections, so pages and section titles move; the
    cover of each clause is unchanged (ADR-104)."""
    return Wording(
        "TW-PKG",
        "2026.2",
        "Two-wheeler Policy in Four Sections (synthetic wording)",
        "2026-12-15",
        None,
        (
            (df_1(TWO_WHEELER), df_2(), df_3(_four_layers(TWO_WHEELER))),
            (tp_1("Section I"), tp_2(TWO_WHEELER, "Section II"), pa_1("Section III")),
            (od_1(TWO_WHEELER, ALL_PERILS, "Section IV"), *_perils(TWO_WHEELER)),
            (od_3(), od_4(TWO_WHEELER)),
            _exclusions(False, None),
            (cn_1(), cn_2(), cn_3(), cn_5()),
            tuple(add_on(c) for c in ("ZD-1", "CON-1", "RSA-1")),
        ),
    )


def tw_saod() -> Wording:
    return Wording(
        "TW-SAOD",
        "2026.1",
        "Two-wheeler Stand-alone Own Damage Policy (synthetic wording)",
        "2026-04-01",
        None,
        (
            (
                df_1(TWO_WHEELER),
                df_2(),
                df_3(
                    "This is a stand-alone own damage cover. "
                    + _all_perils_text(TWO_WHEELER)
                    + " It gives no third party liability or personal accident cover: a "
                    "separate third party policy must be in force (condition CN-4)."
                ),
            ),
            (od_1(TWO_WHEELER, ALL_PERILS), *_perils(TWO_WHEELER)),
            (od_3(), od_4(TWO_WHEELER)),
            _exclusions(False, "EP-1"),
            (cn_1(), cn_2(), cn_3(), cn_4()),
            tuple(add_on(c) for c in ("ZD-1", "EP-1", "RTI-1")),
        ),
    )


def pc_tl() -> Wording:
    return Wording(
        "PC-TL",
        "2026.1",
        "Private Car Total Loss and Liability Policy (synthetic wording)",
        "2026-04-01",
        None,
        (
            (
                df_1(CAR),
                df_2(),
                df_3(
                    "This cover insures liability to third parties (TP-1), personal accident "
                    "to the owner-driver (PA-1) and, for the private car itself, only its total "
                    "loss or constructive total loss (OD-1) by collision or other accidental "
                    "means, fire, theft, riot or a malicious act, flood or another natural "
                    "peril, earthquake, landslide or transit. It does not insure partial "
                    "damage: damage that can be repaired for 75 percent of the IDV or less is "
                    "not covered."
                ),
            ),
            (od_1_total_loss(), od_4(CAR), tp_1(), pa_1()),
            _exclusions(False, None),
            (cn_1(), cn_2(), cn_3()),
            (add_on("RTI-1"),),
        ),
    )


WORDINGS: tuple[Wording, ...] = (
    pc_saod(),
    pc_bundle(),
    pc_ft(),
    pc_ev(),
    pc_pkg4l(),
    tw_pkg_2026_1(),
    tw_pkg_2026_2(),
    tw_saod(),
    pc_tl(),
)


# --- pages and files ---


def _height(clause: Clause) -> float:
    _code, _kind, _title, text = clause
    return 18 + 15 * len(simpleSplit(text, "Helvetica", 11, TEXT_WIDTH)) + 16


def paginate(groups: tuple[tuple[Clause, ...], ...]) -> list[list[Clause]]:
    """Each group starts a page; a group that does not fit runs on to the next page."""
    pages: list[list[Clause]] = []
    for group in groups:
        page: list[Clause] = []
        used = 0.0
        for clause in group:
            height = _height(clause)
            if page and TOP - used - height < BOTTOM:
                pages.append(page)
                page, used = [], 0.0
            page.append(clause)
            used += height
        pages.append(page)
    return pages


def document(wording: Wording) -> tuple[dict[str, object], list[list[Clause]]]:
    pages = paginate(wording.groups)
    return (
        {
            "product_code": wording.product_code,
            "version": wording.version,
            "title": wording.title,
            "effective_from": wording.effective_from,
            "effective_to": wording.effective_to,
            "pages": len(pages),
            "clauses": [
                {
                    "clause_code": code,
                    "kind": kind,
                    "title": title,
                    "text": text,
                    "page_start": number,
                    "page_end": number,
                }
                for number, page in enumerate(pages, start=1)
                for code, kind, title, text in page
            ],
        },
        pages,
    )


def render_pdf(path: Path, title: str, version: str, pages: list[list[Clause]]) -> None:
    """One PDF page per page of clauses, the layout of the first wording (policy.py)."""
    width, height = A4
    pdf = Canvas(str(path), pagesize=A4, invariant=1)
    pdf.setTitle(title)
    for page, clauses in enumerate(pages, start=1):
        pdf.setFont("Helvetica", 9)
        pdf.drawString(56, height - 40, f"{title} - version {version}")
        pdf.drawRightString(width - 56, 32, f"Page {page} of {len(pages)}")
        y = height - 80
        for code, _kind, clause_title, text in clauses:
            pdf.setFont("Helvetica-Bold", 12)
            pdf.drawString(56, y, f"{code}  {clause_title}")
            y -= 18
            pdf.setFont("Helvetica", 11)
            for line in simpleSplit(text, "Helvetica", 11, width - 112):
                pdf.drawString(56, y, line)
                y -= 15
            y -= 16
        pdf.showPage()
    pdf.save()


def build(out: Path) -> list[dict[str, object]]:
    """Write policy/<stem>.json and .pdf for each wording; return the index entries."""
    index: list[dict[str, object]] = []
    for wording in WORDINGS:
        data, pages = document(wording)
        write_json(out, f"policy/{wording.file_stem}.json", data)
        render_pdf(out / f"policy/{wording.file_stem}.pdf", wording.title, wording.version, pages)
        index.append(
            {
                "file": f"policy/{wording.file_stem}.json",
                "product_code": wording.product_code,
                "version": wording.version,
                "effective_from": wording.effective_from,
                "effective_to": wording.effective_to,
            }
        )
    return index
