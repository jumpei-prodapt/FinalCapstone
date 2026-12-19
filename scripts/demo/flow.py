"""The demo's business-flow claims (ADR-172): four examples, filed by the seed.

The Chennai batch (Q1 to Q6) shows the controls; these four show the main flow end to end:

- CL-60101, **fast_track**: every document a collision needs (policy schedule, driving
  licence copy, repair estimate), one photo, a garage estimate within an adjuster's limit,
  filed by the policyholder the day after the loss. Then the adjuster's fraud check, the
  recommendation, a payout proposed by adjuster_a and approved by adjuster_b, executed once.
- CL-60102, **standard_review**: the same documents, reported 16 days after the loss, so
  the reason is `late_notice` (clause CN-1, more than 7 days): a person looks.
- CL-60103, **refer_to_investigation**: an estimate at twice the market rates from a garage
  no other claim uses, so the fraud check raises `inflated_estimate` linking no other claim.
  An investigator's case cites the signal, the approved payout is held while the case is
  open, and closing the case releases it.
- CL-60104 starts without a driving licence. Only the initial checks use recorded replies.
  The presenter submits the synthetic PDF for live reassessment (ADR-175).

All four are filed by the batch's synthetic claimant on the batch's policy (the schedule
holds that claimant's phone and account, ADR-154), so the identity check passes and no
shared-account or shared-phone signal (ADR-145) touches the batch. Each has its own garage
and its own photo, so the batch's photo-reuse and same-garage signals stay as they were.

Extraction, coverage and damage of all four claims are run by the seed with the
model's recorded replies (scripts/demo/recorded.py), so the claims reach their
recommendation with no key. CL-60103 is referred on the estimate signal alone.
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
MISSING = "CL-60104"
FLOW_CLAIMS = (FAST_TRACK, REVIEW, INVESTIGATION, MISSING)
# The claims whose model stages the seed replays, and the stages, in the order run.
RECORDED_CLAIMS = FLOW_CLAIMS
MODEL_STAGES = ("extraction", "coverage", "damage")

# Materials of the flow estimates' lines (ADR-062), added to the seed's catalogue. The
# policy has zero depreciation (ZD-1), so no line is left unresolved either way.
CATALOGUE = {
    "front bumper repair and paint": "plastic",
    "headlamp unit": "plastic",
    "rear bumper repair and paint": "plastic",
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

    @property
    def total(self) -> int:
        return sum(amount for _item, amount in self.items)


CLAIMS: dict[str, FlowClaim] = {
    FAST_TRACK: FlowClaim(
        FAST_TRACK,
        "2026-12-10",
        "2026-12-11",
        "T. Nagar, Chennai",
        "Parked car hit at the front by an auto-rickshaw at low speed; front bumper and "
        "headlamp damaged.",
        "GAR-061",
        "Demo Auto Works, T. Nagar",
        (
            ("front bumper repair and paint", 22000),
            ("headlamp unit", 14500),
            ("labour and consumables", 9500),
        ),
        "front collision with an auto-rickshaw at low speed",
        documents=True,
        photo="front_collision.jpg",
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
    MISSING: FlowClaim(
        MISSING,
        "2026-12-12",
        "2026-12-13",
        "Adyar, Chennai",
        "Front bumper and left fender scraped against a gate while parking.",
        "GAR-064",
        "Demo Auto Care, Adyar",
        (("front bumper repair and paint", 18000), ("labour and consumables", 6000)),
        "front bumper scraped against a gate while parking",
        documents=True,
        photo="parking.jpg",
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
        documents=True,
        photo="rear_impact.jpg",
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


def documents(claim: FlowClaim) -> list[tuple[str, str, list[str]]]:
    """(stable name, document kind, lines) of the claim's documents, canaries filled."""
    if not claim.documents:
        return []
    canaries = canary_values()
    return [
        (name, kind, [fill(line, canaries) for line in lines])
        for name, kind, lines in (
            ("policy_schedule", "policy_schedule", _SCHEDULE),
            ("driving_licence", "driving_licence", _LICENCE),
            ("repair_estimate", "repair_estimate", _estimate_lines(claim)),
        )
    ]


def write_licence(directory: Path) -> None:
    """Only the synthetic fixture for the presenter, outside the served web tree."""
    lines = next(
        lines for name, _, lines in documents(CLAIMS[MISSING]) if name == "driving_licence"
    )
    (directory / "CL-60104-licence.pdf").write_bytes(pdf_with_text(lines))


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
        if claim_id == MISSING and name == "driving_licence":
            continue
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
        # 409: nothing to run (a batch claim with no photos, ADR-179): the code, not a hold.
        reply = client.call(
            "adjuster_a", "POST", f"/claims/{claim_id}/{stage}", ok=(200, 201, 202, 409)
        )
        held = reply.get("reason") if reply.get("status") == "held" else None
        refused = reply.get("detail") if "status" not in reply else None
        outcome[stage] = str(held or refused or "completed")
    set_scope("")
    return outcome
