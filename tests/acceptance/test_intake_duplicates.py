"""Slice 1: the second kind of duplicate (PLAN.md 2.5): a separate submission whose content
matches a claim. Resends with the same idempotency key are the first kind
(INTAKE-RESEND-ONE-CLAIM).

- A further submission about the same incident is linked to its claim, not made a claim.
- The same photo on another incident keeps both claims and raises a warning.
- When the content does not settle which claim it belongs to, a person decides.

Content match (docs/adr/ADR-023-intake-formats-and-linking.md): the same policy number,
registration and incident date. Every refusal to link is paired with the same setup in
which linking succeeds, so "never link" cannot pass, and every link with a case that must
stay apart, so "always link" cannot pass.
"""

import pytest

from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.forms import cl_30418_form

OTHER_INCIDENT = {  # CL-30419: same car and policy as CL-30418, another accident
    "claim_id": "CL-30419",
    "incident_date": "2026-11-20",
    "reported_date": "2026-11-21",
    "description": "Side swipe in a parking lot; left doors scratched.",
}


@pytest.mark.req("INTAKE-CONTENT-DUPLICATE")
def test_a_second_form_for_the_same_incident_is_linked_not_made_a_claim(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    again = cl_30418_form(
        claim_id="CL-30500",
        reported_date="2026-12-03",
        description="Reported again by the owner's son: hit from behind at a signal in Adyar.",
    )

    response = api.submit_claim(again)  # a new idempotency key: not a resend

    assert response.status_code == 200, f"duplicate form -> {response.status_code}, expected 200"
    assert response.json() == {"claim_id": claim_id, "status": "received", "created": False}
    assert api.claim_ids() == [claim_id]
    assert api.call("adj_a", "GET", "/claims/CL-30500").status_code == 404
    kinds = [d["kind"] for d in api.documents_of(claim_id)]
    assert kinds == ["form"], "the second form is kept on the claim, so nothing sent is lost"

    # Control: the same car and policy on another date is another incident.
    other = api.submit_claim(cl_30418_form(**OTHER_INCIDENT))
    assert other.status_code == 201, f"another incident -> {other.status_code}"
    assert api.claim_ids() == [claim_id, "CL-30419"]


@pytest.mark.req("INTAKE-CONTENT-DUPLICATE")
def test_a_further_document_about_the_incident_is_attached_to_its_claim(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    api.submitted_claim_id(cl_30418_form(**OTHER_INCIDENT))

    estimate = api.uploaded(
        "document",
        "supplementary-estimate.pdf",
        free_text.cl_30418_supplementary_estimate(),
        documents.PDF,
    )

    assert (estimate["claim_id"], estimate["link"]) == (claim_id, "attached"), estimate
    assert api.claim_ids() == [claim_id, "CL-30419"]
    assert [d["document_id"] for d in api.documents_of(claim_id)] == [estimate["document_id"]]
    assert api.documents_of("CL-30419") == [], "the date tells the two incidents apart"


@pytest.mark.req("INTAKE-CONTENT-DUPLICATE")
def test_the_same_photo_on_another_incident_keeps_two_claims_and_warns(api: Api) -> None:
    first = api.submitted_claim_id()
    original = api.uploaded("photo", "rear.jpg", documents.damage_photo(1), documents.JPEG, first)
    assert original["warnings"] == [], "a photo seen for the first time raises no warning"
    second = api.submitted_claim_id(cl_30418_form(**OTHER_INCIDENT))

    # Control: a different photo on the other claim raises nothing.
    different = api.uploaded(
        "photo", "left-door.jpg", documents.damage_photo(2), documents.JPEG, second
    )
    assert different["warnings"] == [], "a different picture is not a reused photo"

    # The first photo again, re-saved: other bytes and metadata, the same picture.
    resaved = documents.damage_photo(1, quality_step=16, comment="edited")
    assert resaved != documents.damage_photo(1)
    reused = api.uploaded("photo", "left-door-2.jpg", resaved, documents.JPEG, second)

    assert (reused["claim_id"], reused["link"]) == (second, "attached"), reused
    warning = {"code": "photo_reused", "claim_id": first}
    assert warning in reused["warnings"], reused["warnings"]
    assert warning in api.document(reused["document_id"])["warnings"], "the warning is kept"
    assert api.claim_ids() == [first, second], "both claims stay"


@pytest.mark.req("INTAKE-CONTENT-DUPLICATE")
def test_a_document_that_could_belong_to_either_claim_waits_for_a_person(api: Api) -> None:
    first = api.submitted_claim_id()
    second = api.submitted_claim_id(cl_30418_form(**OTHER_INCIDENT))

    # Policy and registration match both claims; "last week" names no date.
    undated = api.uploaded("email", "accident.eml", free_text.cl_30418_email(None), documents.EML)

    assert (undated["claim_id"], undated["link"]) == (None, "needs_review"), undated
    assert api.document(undated["document_id"])["link"] == "needs_review"
    assert api.documents_of(first) == [] and api.documents_of(second) == []
    assert api.claim_ids() == [first, second], "a document never opens a claim"

    # Control: the same email with the incident date is linked to CL-30418.
    dated = api.uploaded("email", "accident-2.eml", free_text.cl_30418_email(), documents.EML)
    assert (dated["claim_id"], dated["link"]) == (first, "attached"), dated


@pytest.mark.req("INTAKE-CONTENT-DUPLICATE")
def test_a_document_that_matches_no_claim_waits_for_a_person(api: Api) -> None:
    report = api.uploaded("email", "accident.eml", free_text.cl_30418_email(), documents.EML)

    assert (report["claim_id"], report["link"]) == (None, "needs_review"), report
    assert api.claim_ids() == [], "a document never opens a claim"

    # Control: once the claim exists, a report like it is linked to it.
    claim_id = api.submitted_claim_id()
    again = api.uploaded(
        "email", "accident-2.eml", free_text.cl_30418_email("1st of December 2026"), documents.EML
    )
    assert (again["claim_id"], again["link"]) == (claim_id, "attached"), again
