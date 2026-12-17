"""The demo's business-flow claims (ADR-172): one claim per recommendation, filed by the seed.

The Chennai batch (Q1 to Q6) shows the controls; these three show the main flow end to end:

- CL-60101, **fast_track**: the full set of claim documents (signed claim form, policy
  schedule, registration certificate, driving licence copy, PAN card copy, cancelled cheque,
  repair estimate), one photo, a garage estimate whose lines are the damage the photo shows
  (front bumper, bonnet) and are within the market rates and an adjuster's limit, filed by
  the policyholder the day after the loss. Then the adjuster's fraud check, the
  recommendation, a payout proposed by adjuster_a and approved by adjuster_b, executed once.
  No Aadhaar copy (KYC is done when the policy is issued, and the PAN and cheque are the
  least data that identify the payee) and no FIR (own damage, no injury, no third party).
- CL-60102, **standard_review**: schedule, licence and estimate, reported 16 days after the loss, so
  the reason is `late_notice` (clause CN-1, more than 7 days): a person looks.
- CL-60103, **refer_to_investigation**: an estimate at twice the market rates from a garage
  no other claim uses, so the fraud check raises `inflated_estimate` linking no other claim.
  An investigator's case cites the signal, the approved payout is held while the case is
  open, and closing the case releases it.

All three are filed by the batch's synthetic claimant on the batch's policy (the schedule
holds that claimant's phone and account, ADR-154), so the identity check passes and no
shared-account or shared-phone signal (ADR-145) touches the batch. Each has its own garage
and its own photo, so the batch's photo-reuse and same-garage signals stay as they were.

Extraction, coverage and damage of CL-60101 and CL-60102 are run by the seed with the
model's recorded replies (scripts/demo/recorded.py), so the claims reach their
recommendation with no key. CL-60103 needs no model: its fraud signal decides.
The personal values are the test canaries (eval/canaries.json); no value is printed.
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
FLOW_CLAIMS = (FAST_TRACK, REVIEW, INVESTIGATION)
# The claims whose model stages the seed replays, and the stages, in the order run.
RECORDED_CLAIMS = (FAST_TRACK, REVIEW)
MODEL_STAGES = ("extraction", "coverage", "damage")

# Materials of the flow estimates' lines (ADR-062), added to the seed's catalogue. Paint
# and repair work are labour, as the batch's "boot lid repair and paint" (W61).
CATALOGUE = {
    "front bumper assembly": "plastic",
    "bonnet repair and paint": "labour",
    "rear bumper repair and paint": "plastic",
}
# Market rates of CL-60101's parts, added to the seed's rates: the data generator v2's rates
# (evidence/datagen-v2/sample/market_rates.json). With them the fraud check judges the
# estimate (every item priced) instead of leaving it unjudged; no batch claim has these items.
MARKET_RATES = {
    "front bumper assembly": 42000,
    "bonnet repair and paint": 65000,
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
    "Type of loss: collision, own damage; no injury; no third party property damaged",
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
    "Body type: hatchback; fuel: petrol",
    "Month and year of manufacture: 05/2021",
    "Hypothecation: none",
]
_PAN_CARD = [
    "PERMANENT ACCOUNT NUMBER CARD (copy, self-attested, synthetic)",
    "Name: {{personal.name}}",
    "Permanent Account Number (PAN): {{personal.pan}}",
    "Self-attested by the card holder on 2026-12-11",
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
    documents: bool  # the schedule, licence and estimate documents
    photo: str | None  # a file in scripts/demo/flow/
    # The rest of a full claim file: signed claim form, registration certificate, PAN card
    # copy and cancelled cheque (CL-60101 only).
    full_set: bool = False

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
        documents=True,
        photo="front_collision.jpg",
        full_set=True,
    ),
    REVIEW: FlowClaim(
        REVIEW,
        "2026-11-22",
        "2026-12-08",
        "Anna Nagar, Chennai",
        "Rear bumper scraped against a pillar while reversing in a basement car park; "
        "reported on return from travel.",
        "GAR-062",
        "Demo Car Care, Anna Nagar",
        (
            ("rear bumper repair and paint", 18000),
            ("labour and consumables", 6000),
        ),
        "rear bumper scraped against a pillar while reversing",
        documents=True,
        photo="rear_hatchback.jpg",
    ),
    INVESTIGATION: FlowClaim(
        INVESTIGATION,
        "2026-12-05",
        "2026-12-06",
        "Tambaram, Chennai",
        "Rear-ended in slow traffic; rear bumper and tail lamp damaged.",
        "GAR-063",
        "Demo Motor Works, Tambaram",
        # Twice the market rates of these items (Rs 48,000 and Rs 24,000): inflated (ADR-049).
        (("rear bumper assembly", 96000), ("tail lamp unit", 48000)),
        "rear-end collision in slow traffic",
        documents=False,
        photo=None,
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
            "incident_type": "collision",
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
        )
        for line in _CLAIM_FORM
    ]


def documents(claim: FlowClaim) -> list[tuple[str, str, list[str]]]:
    """(stable name, document kind, lines) of the claim's documents, canaries filled, in
    the order they are uploaded. Every canary is the first of its class, the one the web
    form uses (CL-30418's form), so every document names the same person, car and account."""
    if not claim.documents:
        return []
    canaries = canary_values()
    if claim.full_set:
        listed = [
            ("claim_form", "claim_form", _claim_form_lines(claim)),
            ("policy_schedule", "policy_schedule", _SCHEDULE),
            ("registration_certificate", "registration_certificate", _REGISTRATION),
            ("driving_licence", "driving_licence", _LICENCE),
            ("pan_card", "other", _PAN_CARD),
            ("cancelled_cheque", "other", _CANCELLED_CHEQUE),
            ("repair_estimate", "repair_estimate", _estimate_lines(claim)),
        ]
    else:
        listed = [
            ("policy_schedule", "policy_schedule", _SCHEDULE),
            ("driving_licence", "driving_licence", _LICENCE),
            ("repair_estimate", "repair_estimate", _estimate_lines(claim)),
        ]
    return [(name, kind, [fill(line, canaries) for line in lines]) for name, kind, lines in listed]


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
    for name, _kind, lines in documents(claim):
        uploaded = client.upload(
            claim_id, "document", f"{name}.pdf", pdf_with_text(lines), "application/pdf"
        )
        refs.add(str(uploaded["document_id"]), f"eval-doc:{claim.claim_id}:{name}")
    if claim.photo is not None:
        content = (FLOW_DIR / claim.photo).read_bytes()
        uploaded = client.upload(claim_id, "photo", claim.photo, content, "image/jpeg")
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
