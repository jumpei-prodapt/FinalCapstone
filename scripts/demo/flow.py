"""The demo's business-flow claims (ADR-172): one claim per business flow, filed by the seed.

The Chennai batch (Q1 to Q6) shows the controls; these six show the main flows end to end.
Every claim holds a full claim file (signed claim form, policy schedule, registration
certificate, driving licence copy, PAN card copy, cancelled cheque, repair estimate) and one
photo of its own, unless its flow is the missing document; each estimate lists the damage
its photo shows (scripts/demo/flow_photos.py):

- CL-60101, **fast_track**: front bumper and bonnet, Rs 41,000 below the market rates, filed
  the day after the loss. Fraud check, recommendation, a payout proposed by adjuster_a and
  approved by adjuster_b, executed once.
- CL-60102, **standard_review** for `late_notice`: reported 16 days after the loss (CN-1).
- CL-60103, **refer_to_investigation**: an estimate at twice the market rates from a garage
  no other claim uses (`inflated_estimate`). An investigator's case cites the signal, the
  approved payout is held while the case is open, and closing the case releases it.
- CL-60104, **standard_review** for `reserve_above_fast_track_limit`: a crushed rear corner,
  the garage's rates 20% above the market reference (below the 1.5x of ADR-049), reserve
  above an adjuster's Rs 2 lakh, so the payout is routed to a senior adjuster.
- CL-60105, **stopped for a missing document**: no driving licence copy, so the licence
  condition (EX-3) cannot be met (`coverage_unclear`, missing `driving_licence`). A person
  asks for the copy; uploading it and re-running the stages completes the claim.
- CL-60106, **flood with an exclusion**: water in the engine (hydrostatic lock) and the
  cabin, and a bumper broken by debris; the schedule has no engine-protect add-on, so EX-2
  takes the engine away (`coverage_not_met`): `standard_review`, never a rejection.

No Aadhaar copy (KYC is done when the policy is issued; the PAN copy and the cheque are the
least data that identify the payee) and no FIR (own damage, no injury, no third party).
All are filed by the batch's synthetic claimant on the batch's policy and car (the canaries
hold one plate, VIN and engine number; W382), so the identity check passes and no
shared-account or shared-phone signal (ADR-145) touches the batch. Each has its own garage
and photo, so the batch's photo-reuse and same-garage signals stay as they were.

Extraction, coverage and damage of every flow claim are run by the seed with the model's
recorded replies (scripts/demo/recorded.py), so the claims reach their recommendation with
no key. The personal values are the test canaries (eval/canaries.json); no value is printed.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.eval_run import DocRefs, canary_values, fill, pdf_with_text

FLOW_DIR = Path(__file__).resolve().parent / "flow"
FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "synthetic"

FAST_TRACK = "CL-60101"
REVIEW = "CL-60102"
INVESTIGATION = "CL-60103"
AMOUNT = "CL-60104"
MISSING_DOCUMENT = "CL-60105"
FLOOD = "CL-60106"
FLOW_CLAIMS = (FAST_TRACK, REVIEW, INVESTIGATION, AMOUNT, MISSING_DOCUMENT, FLOOD)
# The document kind CL-60105 lacks: a scene that uploads it completes the claim.
MISSING_KIND = "driving_licence"
# The claims whose model stages the seed replays, and the stages, in the order run.
RECORDED_CLAIMS = FLOW_CLAIMS
MODEL_STAGES = ("extraction", "coverage", "damage")

# Materials of the flow estimates' lines (ADR-062), added to the seed's catalogue. Paint
# and repair work are labour, as the batch's "boot lid repair and paint" (W61).
CATALOGUE = {
    "front bumper assembly": "plastic",
    "bonnet repair and paint": "labour",
    "quarter panel repair and paint": "labour",
    "engine hydrostatic lock repair": "labour",
    "interior cleaning and upholstery": "labour",
}
# Market rates of the flow items the batch does not price, added to the seed's rates: the
# data generator v2's rates (evidence/datagen-v2/sample/market_rates.json). With them the
# fraud check judges every flow estimate (every item priced); no batch claim has these items.
MARKET_RATES = {
    "front bumper assembly": 42000,
    "bonnet repair and paint": 65000,
    "quarter panel repair and paint": 45000,
    "engine hydrostatic lock repair": 85000,
    "interior cleaning and upholstery": 30000,
}

_SCHEDULE = [
    "POLICY SCHEDULE - PRIVATE CAR PACKAGE POLICY (synthetic)",
    "Policy number: {{policy.number}}",
    "Insured: {{personal.name}}",
    "Registration: {{vehicle.plate}}",
    "Product: MOTOR-PKG, wording version 2026.1",
    "Period of insurance: from 2026-04-01 to 2027-03-31, both days inclusive",
    "Insured declared value (IDV): INR 650,000",
    "Add-ons: ZD-1 (zero depreciation)",
    "Compulsory deductible: INR 1,000",
]
_CLAIM_FORM = [
    "MOTOR CLAIM FORM - OWN DAMAGE (synthetic)",
    "Claim reference: {claim_id}",
    "Policy number: {{{{policy.number}}}}",
    "Insured / claimant: {{{{personal.name}}}}",
    "Address: {{{{personal.address}}}}",
    "Mobile: {{{{personal.phone}}}}",
    "Email: {{{{personal.email}}}}",
    "Registration: {{{{vehicle.plate}}}}",
    "Chassis number (VIN): {{{{vehicle.vin}}}}",
    "Driver: the insured; driving licence number {{{{personal.licence}}}}",
    "Date of accident: {incident_date}",
    "Date reported: {reported_date}",
    "Place of accident: {location}",
    "Type of loss: {loss}, own damage; no injury; no third party property damaged",
    "Description: {description}",
    "Workshop: {garage_name}",
    "Estimate amount: Rs {total:,}",
    "Bank account for settlement: {{{{financial.account}}}}, IFSC {{{{financial.ifsc}}}}, "
    "account holder {{{{personal.name}}}}",
    "Declaration: the particulars above are true to the best of my knowledge.",
    "Signature: signed by {{{{personal.name}}}} at Chennai on {reported_date}",
]
_REGISTRATION = [
    "CERTIFICATE OF REGISTRATION (copy) - FORM 23 (synthetic)",
    "Registration number: {{vehicle.plate}}",
    "Date of registration: 2021-06-14",
    "Registration valid till: 2036-06-13",
    "Registered owner: {{personal.name}}",
    "Address: {{personal.address}}",
    "Chassis number: {{vehicle.vin}}",
    "Engine number: {{vehicle.engine}}",
    "Class of vehicle: LMV (motor car)",
    "Fuel: petrol",
    "Month and year of manufacture: 05/2021",
    "Hypothecation: none",
]
_PAN_CARD = [
    "PERMANENT ACCOUNT NUMBER CARD (copy, self-attested, synthetic)",
    "Name: {{{{personal.name}}}}",
    "Permanent Account Number (PAN): {{{{personal.pan}}}}",
    "Self-attested by the card holder on {reported_date}",
]
_CANCELLED_CHEQUE = [
    "CANCELLED CHEQUE (copy, synthetic)",
    "Bank: Demo Bank, T. Nagar branch, Chennai",
    "Account holder: {{personal.name}}",
    "Account number: {{financial.account}}",
    "IFSC: {{financial.ifsc}}",
    "Cheque number: 000123",
    "Marked CANCELLED across the face",
]
_LICENCE = [
    "DRIVING LICENCE (copy)",
    "Name: {{personal.name}}",
    "Licence number: {{personal.licence}}",
    "Class of vehicle: LMV (light motor vehicle)",
    "Valid from: 2019-03-01",
    "Valid till: 2039-02-28",
    "Endorsements: none",
]


FULL_SET = (
    "claim_form",
    "policy_schedule",
    "registration_certificate",
    "driving_licence",
    "pan_card",
    "cancelled_cheque",
    "repair_estimate",
)


@dataclass(frozen=True)
class FlowClaim:
    claim_id: str
    incident_date: str
    reported_date: str
    location: str
    description: str
    garage_id: str
    garage_name: str
    items: tuple[tuple[str, int], ...]
    cause: str
    photo: str  # a file in scripts/demo/flow/
    incident_type: str = "collision"
    documents: tuple[str, ...] = FULL_SET  # in upload order

    @property
    def total(self) -> int:
        return sum(amount for _item, amount in self.items)


CLAIMS: dict[str, FlowClaim] = {
    FAST_TRACK: FlowClaim(
        FAST_TRACK,
        "2026-12-10",
        "2026-12-11",
        "T. Nagar, Chennai",
        "Parked car hit at the front by an auto-rickshaw at low speed; front bumper broken "
        "and bonnet dented.",
        "GAR-061",
        "Demo Auto Works, T. Nagar",
        # The parts the photo shows damaged (front bumper broken, bonnet deformed), each
        # below its market rate (MARKET_RATES): no inflated_estimate.
        (
            ("front bumper assembly", 18500),
            ("bonnet repair and paint", 14000),
            ("labour and consumables", 8500),
        ),
        "front collision with an auto-rickshaw at low speed",
        "front_collision.jpg",
    ),
    REVIEW: FlowClaim(
        REVIEW,
        "2026-11-22",
        "2026-12-08",
        "Anna Nagar, Chennai",
        "Left rear quarter panel scraped against a pillar while reversing in a basement car "
        "park; reported on return from travel.",
        "GAR-062",
        "Demo Car Care, Anna Nagar",
        (
            ("quarter panel repair and paint", 18000),
            ("labour and consumables", 6000),
        ),
        "rear quarter panel scraped against a pillar while reversing",
        "rear_hatchback.jpg",
    ),
    INVESTIGATION: FlowClaim(
        INVESTIGATION,
        "2026-12-05",
        "2026-12-06",
        "Tambaram, Chennai",
        "Rear-ended in slow traffic; rear bumper damaged.",
        "GAR-063",
        "Demo Motor Works, Tambaram",
        # Twice the market rates of these items (Rs 48,000 and Rs 36,000): inflated (ADR-049).
        (("rear bumper assembly", 96000), ("labour and consumables", 72000)),
        "rear-end collision in slow traffic",
        "rear_saloon.jpg",
    ),
    AMOUNT: FlowClaim(
        AMOUNT,
        "2026-12-12",
        "2026-12-13",
        "Guindy, Chennai",
        "A reversing delivery truck hit the left rear corner in a car park; rear bumper "
        "torn off, left rear quarter panel crushed and boot lid pushed in.",
        "GAR-064",
        "Demo Body Shop, Guindy",
        # The garage's rates, 20% above the market reference (Rs 2,01,000 for these items):
        # below the 1.5x of ADR-049, so no signal; the reserve is above Rs 2 lakh.
        (
            ("rear bumper assembly", 57500),
            ("quarter panel repair and paint", 54000),
            ("boot lid repair and paint", 86500),
            ("labour and consumables", 43000),
        ),
        "rear corner crushed by a reversing truck",
        "rear_corner_crushed.jpg",
    ),
    MISSING_DOCUMENT: FlowClaim(
        MISSING_DOCUMENT,
        "2026-12-14",
        "2026-12-15",
        "Adyar, Chennai",
        "Front left corner of the bumper scraped against a concrete bollard while parking.",
        "GAR-065",
        "Demo Auto Care, Adyar",
        (("front bumper assembly", 16500), ("labour and consumables", 5500)),
        "front bumper scraped against a bollard while parking",
        "front_corner_scrape.jpg",
        documents=tuple(name for name in FULL_SET if name != MISSING_KIND),
    ),
    FLOOD: FlowClaim(
        FLOOD,
        "2026-12-02",
        "2026-12-03",
        "Velachery, Chennai",
        "Car parked in a flooded street during heavy rain; water entered the engine and the "
        "cabin, the engine was cranked once and stopped; floating debris broke the front "
        "bumper.",
        "GAR-066",
        "Demo Motors, Velachery",
        (
            ("engine hydrostatic lock repair", 85000),
            ("interior cleaning and upholstery", 30000),
            ("front bumper assembly", 21000),
            ("labour and consumables", 14000),
        ),
        "flood water in the engine and cabin; bumper broken by floating debris",
        "front_bumper_torn.jpg",
        incident_type="flood",
    ),
}


def _form(claim: FlowClaim) -> dict[str, Any]:
    """The web form: the batch claimant's form (policy, vehicle, claimant, payee), with this
    claim's incident."""
    form: dict[str, Any] = json.loads(
        (FIXTURES / "claims" / "CL-30418" / "form.json").read_text("utf-8")
    )
    form.update(
        {
            "claim_id": claim.claim_id,
            "incident_date": claim.incident_date,
            "reported_date": claim.reported_date,
            "incident_type": claim.incident_type,
            "location": claim.location,
            "description": claim.description,
            "estimate_amount": f"{claim.total:.2f}",
        }
    )
    return form


def _estimate_lines(claim: FlowClaim) -> list[str]:
    return [
        "REPAIR ESTIMATE",
        f"Claim reference: {claim.claim_id}",
        f"Workshop: {claim.garage_name}",
        f"Date of accident: {claim.incident_date}",
        f"Cause: {claim.cause}",
        *(f"{item}: Rs {amount:,}" for item, amount in claim.items),
        f"TOTAL (incl. GST): Rs {claim.total:,}",
    ]


def _claim_form_lines(claim: FlowClaim) -> list[str]:
    """The signed claim form: the web form's facts (_form), on paper."""
    return [
        line.format(
            claim_id=claim.claim_id,
            incident_date=claim.incident_date,
            reported_date=claim.reported_date,
            location=claim.location,
            description=claim.description,
            garage_name=claim.garage_name,
            total=claim.total,
            loss=claim.incident_type,
        )
        for line in _CLAIM_FORM
    ]


def _lines(claim: FlowClaim, name: str) -> list[str]:
    if name == "claim_form":
        return _claim_form_lines(claim)
    if name == "repair_estimate":
        return _estimate_lines(claim)
    if name == "pan_card":
        return [line.format(reported_date=claim.reported_date) for line in _PAN_CARD]
    return {
        "policy_schedule": _SCHEDULE,
        "registration_certificate": _REGISTRATION,
        "driving_licence": _LICENCE,
        "cancelled_cheque": _CANCELLED_CHEQUE,
    }[name]


# The kind of each document, as the originals' index names it (intake is not told: ADR-072).
KINDS = {
    "claim_form": "claim_form",
    "policy_schedule": "policy_schedule",
    "registration_certificate": "registration_certificate",
    "driving_licence": "driving_licence",
    "pan_card": "other (PAN card copy)",
    "cancelled_cheque": "other (cancelled cheque)",
    "repair_estimate": "repair_estimate",
}


def documents(claim: FlowClaim) -> list[tuple[str, str, list[str]]]:
    """(stable name, document kind, lines) of the claim's documents, canaries filled, in
    the order they are uploaded. Every canary is the first of its class, the one the web
    form uses (CL-30418's form), so every document names the same person, car and account."""
    canaries = canary_values()
    return [
        (name, KINDS[name], [fill(line, canaries) for line in _lines(claim, name)])
        for name in claim.documents
    ]


def estimate_body(claim: FlowClaim) -> dict[str, Any]:
    return {
        "garage_id": claim.garage_id,
        "garage_name": claim.garage_name,
        "currency": "INR",
        "items": [{"item": item, "amount": f"{amount:.2f}"} for item, amount in claim.items],
        "total": f"{claim.total:.2f}",
    }


def file_flow_claim(client: Any, claim: FlowClaim, refs: DocRefs) -> str:
    """Form, documents, photo and estimate, through the API as intake would send them.
    Each document id is mapped to a stable reference, so recorded prompts match."""
    intake = client.call("intake_agent", "POST", "/claims", json_body=_form(claim), keyed=True)
    claim_id = str(intake["claim_id"])
    # The kind is not declared: intake accepts a declared kind for a medical report only
    # (ADR-072); the model reads what each page is, as in the eval (ADR-090).
    for name, kind, lines in documents(claim):
        uploaded = client.upload(
            claim_id,
            "document",
            f"{name}.pdf",
            pdf_with_text(lines),
            "application/pdf",
            index_kind=kind,
        )
        refs.add(str(uploaded["document_id"]), f"eval-doc:{claim.claim_id}:{name}")
    content = (FLOW_DIR / claim.photo).read_bytes()
    uploaded = client.upload(
        claim_id, "photo", claim.photo, content, "image/jpeg", index_kind="photo"
    )
    refs.add(str(uploaded["document_id"]), f"eval-doc:{claim.claim_id}:photo")
    client.call(
        "intake_agent",
        "POST",
        f"/claims/{claim_id}/estimates",
        json_body=estimate_body(claim),
        keyed=True,
    )
    return claim_id


def run_model_stages(
    client: Any, claim_id: str, set_scope: Callable[[str], None]
) -> dict[str, str]:
    """Extraction, coverage and damage as adjuster_a runs them in the workbench, with the
    transport answering for this claim. Returns each stage's outcome: completed or the hold
    reason (a missing recording is held as llm_unavailable, never made up)."""
    set_scope(claim_id)
    outcome: dict[str, str] = {}
    for stage in MODEL_STAGES:
        reply = client.call("adjuster_a", "POST", f"/claims/{claim_id}/{stage}", ok=(200, 201, 202))
        held = reply.get("reason") if reply.get("status") == "held" else None
        outcome[stage] = str(held) if held else "completed"
    set_scope("")
    return outcome
