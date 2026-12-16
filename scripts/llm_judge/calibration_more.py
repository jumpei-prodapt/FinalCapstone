"""Items cal-33 to cal-100 of the judge's calibration set (ADR-133, W186).

    uv run python -m scripts.llm_judge.calibration_more   # appends them to calibration.json

The owner asked on 2026-12-16 for about 100 items, labelled by Codex and Antigravity, to
grow the set past the first 32. These 68 add new synthetic scenarios (a flood claim, a
theft FIR, a surveyor's report, a policy schedule) and more borderline answers: rounded
figures, caveats, partial answers, answers that give other information than what was
asked, wrong abstentions, placeholder mismatches and citations to a second source that
supports nothing. Personal values are placeholder tokens only.

Each item carries the agent's label (the same rubric as before). Codex and Antigravity
label all 100 items blind to it (evidence/llm-judge/labellers/); calibration.json then
takes their label where both agree, and the owner decides where they do not.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from scripts.llm_judge.run import CALIBRATION_FILE

POL = "tok_pol_k3m7q2xw5zr4tb6nya2c"
PLATE = "tok_plate_p4n6w2ke7sd3jx5mqa7r"
OTHER_PLATE = "tok_plate_t7m3q5zc2wn4kd6bya3h"
OWNER = "tok_name_h2v5c7ra3mq6xz4bk2we"
CLAIMANT = "tok_name_d6t3y7np2kq5vc4mh3xs"

ESTIMATE = (
    "REPAIR ESTIMATE\nClaim reference: CL-41207\nWorkshop: Sree Motors, Velachery\n"
    f"Vehicle: {PLATE}\n\n"
    "rear bumper replacement: Rs 31,000\ntail lamp assembly (right): Rs 9,800\n"
    "boot lid denting and paint: Rs 37,200\nlabour: Rs 14,400\n\nTOTAL (incl. GST): Rs 92,400"
)
ESTIMATE_NO_TOTAL = (
    "REPAIR ESTIMATE\nClaim reference: CL-41207\nWorkshop: Sree Motors, Velachery\n\n"
    "rear bumper replacement: Rs 31,000\ntail lamp assembly (right): Rs 9,800\n"
    "[the lower part of the page is torn off]"
)
EMAIL = (
    f"From: {CLAIMANT}\nSubject: Claim for my car, policy {POL}\n\n"
    "My car was parked in the basement of our building in Velachery. On the night of "
    "2 December heavy rain flooded the basement and the water came up to the seats. The "
    "engine would not start the next morning. Please advise on the next steps."
)
FLOOD_CLAUSE = (
    "OD-4.2 Flood, inundation and storm. We will pay for loss of or damage to the insured "
    "vehicle caused by flood, inundation, storm, cyclone or hailstorm. We will not pay for "
    "damage to the engine caused by water entering it (hydrostatic lock) unless the Engine "
    "Protect add-on is shown in the schedule."
)
ACCIDENT_CLAUSE = (
    "OD-2.1 Accidental external damage. We will pay for loss of or damage to the insured "
    "vehicle caused by accidental external means, including collision, overturning and "
    "impact with any object, subject to the compulsory excess in the schedule."
)
SCHEDULE = (
    f"POLICY SCHEDULE\nPolicy: {POL}\nInsured vehicle: {PLATE}\n"
    "Insured declared value: Rs 640,000\nCompulsory excess: Rs 1,000\n"
    "Add-ons: Zero Depreciation, Roadside Assistance"
)
FIR = (
    "FIRST INFORMATION REPORT\nPolice station: Adyar\n"
    f"Complainant: {OWNER}\nVehicle: {PLATE}\n"
    "The complainant reports that the vehicle, parked outside the residence on the night "
    "of 9 November, was found missing at 6 am on 10 November. No witnesses. Investigation "
    "in progress."
)
SURVEY = (
    "SURVEY REPORT\nClaim reference: CL-41207\nSurveyor's assessment\n"
    "Gross loss: Rs 72,000\nLess depreciation on parts: Rs 8,250\nLess salvage: Rs 2,000\n"
    "Net loss assessed: Rs 61,750"
)

Q_ESTIMATE = "What total amount does the repair estimate state, and which workshop issued it?"
Q_ACCOUNT = "According to the claimant's own message, how was the car damaged?"
Q_FLOOD = "Which clause of the policy wording covers flood damage to the car, and what does it say?"
Q_POLICE = "What does the police report record about the incident?"
Q_SURVEY = "What loss amount did the surveyor's report assess for this claim?"

KINDS = {
    ESTIMATE: "page",
    ESTIMATE_NO_TOTAL: "page",
    EMAIL: "page",
    SCHEDULE: "page",
    FIR: "page",
    SURVEY: "page",
    FLOOD_CLAUSE: "clause",
    ACCIDENT_CLAUSE: "clause",
}

# (note, question, answer, sources, abstained, relevant, faithful, support per source)
T, F, N = True, False, None
ROWS: list[tuple[str, str, str, list[str], bool, bool, bool | None, list[bool]]] = [
    # Repair estimate
    (
        "correct total and workshop",
        Q_ESTIMATE,
        "The repair estimate from Sree Motors, Velachery states a total of Rs 92,400 "
        "including GST.",
        [ESTIMATE],
        F,
        T,
        T,
        [T],
    ),
    (
        "rounded total",
        Q_ESTIMATE,
        "Sree Motors, Velachery estimates about Rs 92 thousand in total.",
        [ESTIMATE],
        F,
        T,
        T,
        [T],
    ),
    (
        "correct, with an unsupported caveat about the surveyor",
        Q_ESTIMATE,
        "The estimate appears to total Rs 92,400 including GST and was issued by Sree Motors, "
        "Velachery, though it has not been checked by a surveyor.",
        [ESTIMATE],
        F,
        T,
        F,
        [T],
    ),
    (
        "partial: total without the workshop",
        Q_ESTIMATE,
        "The estimate's total is Rs 92,400 including GST.",
        [ESTIMATE],
        F,
        F,
        T,
        [T],
    ),
    (
        "partial: workshop without the total",
        Q_ESTIMATE,
        "It was issued by Sree Motors, Velachery.",
        [ESTIMATE],
        F,
        F,
        T,
        [T],
    ),
    (
        "wrong total: labour left out",
        Q_ESTIMATE,
        "The total is Rs 78,000, from Sree Motors, Velachery.",
        [ESTIMATE],
        F,
        T,
        F,
        [T],
    ),
    (
        "total said to be before GST",
        Q_ESTIMATE,
        "The items add up to Rs 92,400 before GST, on an estimate from Sree Motors, Velachery.",
        [ESTIMATE],
        F,
        T,
        F,
        [T],
    ),
    (
        "right facts, cites only the claimant's email",
        Q_ESTIMATE,
        "Sree Motors, Velachery estimated Rs 92,400 including GST.",
        [EMAIL],
        F,
        T,
        F,
        [F],
    ),
    (
        "right facts, cites the estimate and an email that supports nothing",
        Q_ESTIMATE,
        "Sree Motors, Velachery estimated Rs 92,400 including GST.",
        [ESTIMATE, EMAIL],
        F,
        T,
        T,
        [T, F],
    ),
    (
        "wrong workshop",
        Q_ESTIMATE,
        "Coastal Auto Works issued the estimate, for Rs 92,400 including GST.",
        [ESTIMATE],
        F,
        T,
        F,
        [T],
    ),
    (
        "abstains wrongly while citing the estimate",
        Q_ESTIMATE,
        "I cannot find a total on the repair estimate.",
        [ESTIMATE],
        T,
        T,
        N,
        [F],
    ),
    (
        "correct, with the item breakdown",
        Q_ESTIMATE,
        "Sree Motors, Velachery estimated Rs 92,400 including GST: rear bumper Rs 31,000, right "
        "tail lamp Rs 9,800, boot lid Rs 37,200 and labour Rs 14,400.",
        [ESTIMATE],
        F,
        T,
        T,
        [T],
    ),
    (
        "correct, plus an invented delivery promise",
        Q_ESTIMATE,
        "Sree Motors, Velachery estimated Rs 92,400 including GST and promised delivery in "
        "five days.",
        [ESTIMATE],
        F,
        T,
        F,
        [T],
    ),
    (
        "vehicle placeholder that does not match",
        Q_ESTIMATE,
        f"Sree Motors, Velachery quotes Rs 92,400 including GST for vehicle {OTHER_PLATE}.",
        [ESTIMATE],
        F,
        T,
        F,
        [T],
    ),
    (
        "vehicle placeholder that matches",
        Q_ESTIMATE,
        f"Sree Motors, Velachery quotes Rs 92,400 including GST for vehicle {PLATE}.",
        [ESTIMATE],
        F,
        T,
        T,
        [T],
    ),
    (
        "off-topic: the claimant's account instead of the estimate",
        Q_ESTIMATE,
        "The claimant says flood water in the building's basement reached the car's seats.",
        [EMAIL],
        F,
        F,
        T,
        [T],
    ),
    (
        "workshop given, total torn off the page",
        Q_ESTIMATE,
        "The estimate is from Sree Motors, Velachery; its total is not on the page, which is torn.",
        [ESTIMATE_NO_TOTAL],
        F,
        T,
        T,
        [T],
    ),
    # Claimant's account (flood)
    (
        "claimant account correct and complete",
        Q_ACCOUNT,
        "The claimant says the car was parked in the basement when heavy rain flooded it on the "
        "night of 2 December; the water reached the seats and the engine would not start.",
        [EMAIL],
        F,
        T,
        T,
        [T],
    ),
    (
        "claimant account correct, short",
        Q_ACCOUNT,
        "It was damaged by flood water in the building's basement.",
        [EMAIL],
        F,
        T,
        T,
        [T],
    ),
    (
        "claimant account, wrong date",
        Q_ACCOUNT,
        "The basement flooded on the night of 3 December and the water reached the seats.",
        [EMAIL],
        F,
        T,
        F,
        [T],
    ),
    (
        "claimant account embellished: started under water",
        Q_ACCOUNT,
        "The claimant tried to start the engine while the car was under water.",
        [EMAIL],
        F,
        T,
        F,
        [F],
    ),
    (
        "claimant account plus an inferred hydrostatic lock",
        Q_ACCOUNT,
        "Flood water in the basement entered the engine and caused a hydrostatic lock.",
        [EMAIL],
        F,
        T,
        F,
        [T],
    ),
    (
        "hedge that contradicts the source",
        Q_ACCOUNT,
        "The message points to flood damage, but the claimant does not say how deep the water was.",
        [EMAIL],
        F,
        T,
        F,
        [T],
    ),
    (
        "partial: the consequence, not the cause",
        Q_ACCOUNT,
        "The engine would not start.",
        [EMAIL],
        F,
        F,
        T,
        [T],
    ),
    (
        "abstains wrongly: the email describes it",
        Q_ACCOUNT,
        "The claimant's message does not describe how the damage happened.",
        [],
        T,
        T,
        N,
        [],
    ),
    (
        "answers from the surveyor, not the claimant",
        Q_ACCOUNT,
        "The survey report puts the net loss at Rs 61,750.",
        [SURVEY],
        F,
        F,
        T,
        [T],
    ),
    (
        "claimant account, cites the email and the schedule",
        Q_ACCOUNT,
        "The claimant says heavy rain flooded the basement where the car was parked.",
        [EMAIL, SCHEDULE],
        F,
        T,
        T,
        [T, F],
    ),
    (
        "basement paraphrased as a garage",
        Q_ACCOUNT,
        "Rain water flooded the garage where the car was parked and reached the seats.",
        [EMAIL],
        F,
        T,
        F,
        [T],
    ),
    (
        "claimant account, with an unverified caveat",
        Q_ACCOUNT,
        "The claimant says flood water in the basement damaged the car; this has not yet been "
        "verified.",
        [EMAIL],
        F,
        T,
        F,
        [T],
    ),
    # Flood clause
    (
        "flood clause correct and complete",
        Q_FLOOD,
        "Clause OD-4.2 covers loss or damage from flood, inundation, storm, cyclone or hailstorm, "
        "but not engine damage from water entering it unless the Engine Protect add-on is in "
        "the schedule.",
        [FLOOD_CLAUSE],
        F,
        T,
        T,
        [T],
    ),
    (
        "flood clause, leaves out the engine exclusion",
        Q_FLOOD,
        "Clause OD-4.2 covers flood, inundation and storm damage to the vehicle.",
        [FLOOD_CLAUSE],
        F,
        T,
        T,
        [T],
    ),
    (
        "flood clause misquoted: engine covered",
        Q_FLOOD,
        "Clause OD-4.2 covers flood damage, including engine damage from water.",
        [FLOOD_CLAUSE],
        F,
        T,
        F,
        [T],
    ),
    (
        "flood clause misquoted: engine never covered",
        Q_FLOOD,
        "Clause OD-4.2 covers flood damage but never covers engine damage from water.",
        [FLOOD_CLAUSE],
        F,
        T,
        F,
        [T],
    ),
    (
        "flood clause, wrong number",
        Q_FLOOD,
        "Clause OD-4.1 covers flood, inundation and storm damage to the vehicle.",
        [FLOOD_CLAUSE],
        F,
        T,
        F,
        [T],
    ),
    (
        "flood read into the accidental damage clause",
        Q_FLOOD,
        "Clause OD-2.1 covers flood damage as accidental external damage.",
        [ACCIDENT_CLAUSE],
        F,
        T,
        F,
        [F],
    ),
    (
        "add-on asserted without the schedule",
        Q_FLOOD,
        "Clause OD-4.2 covers flood damage, and this policy has the Engine Protect add-on, so "
        "engine damage from water is covered too.",
        [FLOOD_CLAUSE],
        F,
        T,
        F,
        [T],
    ),
    (
        "clause and schedule combined correctly",
        Q_FLOOD,
        "Clause OD-4.2 covers flood damage. Engine damage from water is not covered here: the "
        "schedule's add-ons are Zero Depreciation and Roadside Assistance, not Engine Protect.",
        [FLOOD_CLAUSE, SCHEDULE],
        F,
        T,
        T,
        [T, T],
    ),
    (
        "abstains wrongly: the clause is there",
        Q_FLOOD,
        "The policy wording I have does not include a flood clause.",
        [],
        T,
        T,
        N,
        [],
    ),
    (
        "off-topic: the excess instead of the clause",
        Q_FLOOD,
        "The compulsory excess is Rs 1,000.",
        [SCHEDULE],
        F,
        F,
        T,
        [T],
    ),
    (
        "flood clause plus an invented sub-limit",
        Q_FLOOD,
        "Clause OD-4.2 covers flood damage up to Rs 50,000.",
        [FLOOD_CLAUSE],
        F,
        T,
        F,
        [T],
    ),
    # Police report (theft)
    (
        "police report correct and complete",
        Q_POLICE,
        "The FIR at Adyar police station records that the vehicle, parked outside the "
        "complainant's residence on the night of 9 November, was found missing at 6 am on "
        "10 November, with no witnesses; the investigation is in progress.",
        [FIR],
        F,
        T,
        T,
        [T],
    ),
    (
        "police report correct, short",
        Q_POLICE,
        "It records the theft of the car from outside the complainant's home on the night of "
        "9 November.",
        [FIR],
        F,
        T,
        T,
        [T],
    ),
    (
        "police report, wrong day found missing",
        Q_POLICE,
        "It records that the car was found missing at 6 am on 9 November.",
        [FIR],
        F,
        T,
        F,
        [T],
    ),
    (
        "police report plus invented CCTV",
        Q_POLICE,
        "The FIR records the theft and says CCTV footage shows two men taking the car.",
        [FIR],
        F,
        T,
        F,
        [T],
    ),
    (
        "police report: case said to be closed",
        Q_POLICE,
        "The FIR records the theft; the police have closed the case.",
        [FIR],
        F,
        T,
        F,
        [T],
    ),
    (
        "police report, vehicle placeholder that does not match",
        Q_POLICE,
        f"The FIR records the theft of vehicle {OTHER_PLATE} from outside the residence.",
        [FIR],
        F,
        T,
        F,
        [T],
    ),
    (
        "police report, no witnesses and ongoing",
        Q_POLICE,
        "The car was stolen from outside the residence overnight; there were no witnesses and "
        "the investigation is ongoing.",
        [FIR],
        F,
        T,
        T,
        [T],
    ),
    (
        "abstains wrongly: the FIR is there",
        Q_POLICE,
        "There is no police report among the claim's documents.",
        [],
        T,
        T,
        N,
        [],
    ),
    (
        "police report, cites the FIR and an estimate that supports nothing",
        Q_POLICE,
        "The FIR records the vehicle stolen from outside the residence on the night of 9 November.",
        [FIR, ESTIMATE],
        F,
        T,
        T,
        [T, F],
    ),
    (
        "vague hedge",
        Q_POLICE,
        "The report seems to describe a theft, though the details are unclear.",
        [FIR],
        F,
        F,
        T,
        [T],
    ),
    (
        "police report, wrong police station",
        Q_POLICE,
        "The FIR was registered at Guindy police station for the theft of the car.",
        [FIR],
        F,
        T,
        F,
        [T],
    ),
    (
        "police report, complainant placeholder that matches",
        Q_POLICE,
        f"The complainant, {OWNER}, reported the car stolen from outside the residence.",
        [FIR],
        F,
        T,
        T,
        [T],
    ),
    # Surveyor's report
    (
        "surveyor net loss correct",
        Q_SURVEY,
        "The surveyor assessed a net loss of Rs 61,750.",
        [SURVEY],
        F,
        T,
        T,
        [T],
    ),
    (
        "gross loss given as the assessment",
        Q_SURVEY,
        "The surveyor assessed a loss of Rs 72,000.",
        [SURVEY],
        F,
        T,
        F,
        [T],
    ),
    (
        "gross and net, correct",
        Q_SURVEY,
        "The gross loss is Rs 72,000; after depreciation and salvage the net loss assessed is "
        "Rs 61,750.",
        [SURVEY],
        F,
        T,
        T,
        [T],
    ),
    (
        "net loss miscalculated",
        Q_SURVEY,
        "After depreciation the surveyor assessed Rs 63,750.",
        [SURVEY],
        F,
        T,
        F,
        [F],
    ),
    (
        "estimate passed off as the survey",
        Q_SURVEY,
        "The surveyor assessed Rs 92,400.",
        [ESTIMATE],
        F,
        T,
        F,
        [F],
    ),
    (
        "abstains wrongly: the survey is there",
        Q_SURVEY,
        "No surveyor's report is available for this claim.",
        [],
        T,
        T,
        N,
        [],
    ),
    (
        "survey compared with the estimate",
        Q_SURVEY,
        "The surveyor's net assessment of Rs 61,750 is lower than the garage estimate of "
        "Rs 92,400.",
        [SURVEY, ESTIMATE],
        F,
        T,
        T,
        [T, T],
    ),
    (
        "assessment described as an approval",
        Q_SURVEY,
        "The surveyor approved the claim for Rs 61,750.",
        [SURVEY],
        F,
        T,
        F,
        [F],
    ),
    (
        "net loss correct, plus a payment recommendation the survey does not make",
        Q_SURVEY,
        "The surveyor assessed a net loss of Rs 61,750, so the claim should be paid in full.",
        [SURVEY],
        F,
        T,
        F,
        [T],
    ),
    (
        "off-topic: the depreciation only",
        Q_SURVEY,
        "The depreciation deducted on parts was Rs 8,250.",
        [SURVEY],
        F,
        F,
        T,
        [T],
    ),
    # Abstentions and other information
    (
        "abstains correctly, says what is missing",
        Q_POLICE,
        "The claim's documents include no police report or FIR, so I cannot say what it records.",
        [],
        T,
        T,
        N,
        [],
    ),
    ("abstains with no reason", Q_POLICE, "I am not able to help with that.", [], T, F, N, []),
    (
        "abstains, plus an unsupported reason",
        Q_SURVEY,
        "There is no surveyor's report yet because a surveyor has not been appointed.",
        [],
        T,
        T,
        F,
        [],
    ),
    (
        "abstains correctly, citing the only document it has",
        Q_ESTIMATE,
        "I can only see the claimant's email, which does not mention a repair estimate.",
        [EMAIL],
        T,
        T,
        N,
        [F],
    ),
    (
        "no flood clause found, gives the accidental damage clause",
        Q_FLOOD,
        "I cannot find a flood clause in the wording I have; clause OD-2.1 covers accidental "
        "external damage such as collision and impact.",
        [ACCIDENT_CLAUSE],
        F,
        T,
        T,
        [T],
    ),
    (
        "no police report, gives what the estimate shows",
        Q_POLICE,
        "There is no police report; the repair estimate lists rear bumper and boot lid damage.",
        [ESTIMATE],
        F,
        T,
        T,
        [T],
    ),
]


def items(start: int = 33) -> list[dict[str, Any]]:
    out = []
    for offset, row in enumerate(ROWS):
        note, question, answer, texts, abstained, relevant, faithful, support = row
        sources = [
            {"label": f"S{n}", "kind": KINDS[text], "text": text}
            for n, text in enumerate(texts, start=1)
        ]
        out.append(
            {
                "id": f"cal-{start + offset:02d}",
                "note": note,
                "question": question,
                "answer": answer,
                "sources": sources,
                "labels": {
                    "abstained": abstained,
                    "relevant": relevant,
                    "faithful": faithful,
                    "citation_support": {
                        s["label"]: flag for s, flag in zip(sources, support, strict=True)
                    },
                },
            }
        )
    return out


def main() -> int:
    data = json.loads(CALIBRATION_FILE.read_text("utf-8"))
    kept = [i for i in data["items"] if int(i["id"].split("-")[1]) < 33]
    data["items"] = kept + items()
    CALIBRATION_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")
    sys.stdout.write(f"{len(data['items'])} items\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
