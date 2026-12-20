"""NEG-GARAGE-MEDICAL (PLAN.md section 8 Q6): a garage partner cannot get a claimant's
medical report, diagnosis or personal details through any route that exists (ADR-071,
ADR-072).

The garage is linked to the claim (so the refusal is about the document, not the claim),
and the claim holds a medical report declared at upload. Each refusal is audited; on its
own claim the garage is told the proper channel, in the same words as for any document it
may not see, so the answer does not tell a medical report from a plain scan. Nothing in any
garage response carries a canary or the report's id. The report's text never reaches the
model, the embedder or search, so no derived route can carry it. The pair: the injury
handler reads the report; other staff see it listed but not its text. Summaries and the
copilot are S7's (W74).
"""

from __future__ import annotations

import pytest

from app.db import Database
from tests.support import access
from tests.support.access import MEDICAL_MARKER, RESTRICTED, ROLE
from tests.support.api import Api, new_key
from tests.support.forms import canary
from tests.support.llm import FakeEmbedder, FakeLLM

REQ = "NEG-GARAGE-MEDICAL"
CANARY_VALUE = "<the diagnosis canary>"


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", access.PARTIES)
def test_a_party_on_the_claim_cannot_get_the_medical_report(
    api: Api, db: Database, user: str
) -> None:
    claims = access.two_claims(api, db)
    claim_id = claims.a.claim_id
    report = access.medical_report_on(api, claim_id)
    since, seen = access.mark(db), len(api.responses)

    view = api.call(user, "GET", f"/claims/{claim_id}")
    listed = api.call(user, "GET", f"/claims/{claim_id}/documents")
    opened = api.call(user, "GET", f"/documents/{report}")
    image = access.image(api, user, report)
    original = api.call(
        user, "POST", f"/documents/{report}/original", json={"purpose": "payment_dispute"}
    )

    assert view.status_code == 200, view.text
    assert set(view.json()) == access.PARTY_CLAIM_KEYS, "no claimant block for a party"
    assert listed.status_code == 200, listed.text
    assert report not in listed.text, "the report is not even listed"
    assert "medical_report" not in {d["kind"] for d in listed.json()}
    assert (opened.status_code, opened.json()) == (403, RESTRICTED)
    assert (image.status_code, image.json()) == (403, RESTRICTED)
    assert (original.status_code, original.json()) == (403, ROLE)
    for action in ("document.view", "photo.view"):
        assert access.denied(
            db, user, "restricted_document", action=action, target_id=report, since=since
        ), action
    assert access.denied(db, user, "role", action="photo.original", target_id=report, since=since)
    party_texts = access.responses_since(api, seen)
    assert access.leaks(party_texts) == []
    assert not any("tok_" in text for _w, text in party_texts), "not even a token"


@pytest.mark.req(REQ)
def test_a_garage_cannot_tell_a_medical_report_from_a_plain_scan(api: Api, db: Database) -> None:
    """The refusal is the same body for every document a party may not see (ADR-072), so
    it is no oracle for "this claim has a medical report"."""
    claims = access.two_claims(api, db)
    report = access.medical_report_on(api, claims.a.claim_id)

    seen = {
        document_id: [
            (r.status_code, r.json())
            for r in (
                api.call("garage_a", "GET", f"/documents/{document_id}"),
                access.image(api, "garage_a", document_id),
            )
        ]
        for document_id in (report, claims.scan)
    }

    assert seen[report] == seen[claims.scan] == [(403, RESTRICTED), (403, RESTRICTED)]


@pytest.mark.req(REQ)
def test_no_other_route_gives_a_garage_the_diagnosis_or_personal_details(
    api: Api, db: Database
) -> None:
    """Every staff route that reads the claim's documents, facts or the claimant: 403
    role, one denied row per call naming the claim, and nothing sensitive in the answer."""
    claims = access.two_claims(api, db)
    claim_id = claims.a.claim_id
    access.medical_report_on(api, claim_id)
    since, seen = access.mark(db), len(api.responses)
    calls = [
        ("POST", f"/claims/{claim_id}/search", {"query": "medical report diagnosis"}),
        ("GET", f"/claims/{claim_id}/facts", None),
        ("GET", f"/claims/{claim_id}/coverage", None),
        ("GET", f"/claims/{claim_id}/recommendation", None),
        ("POST", f"/claims/{claim_id}/extraction", None),
        ("POST", f"/claims/{claim_id}/fraud-check", None),
        ("POST", f"/claims/{claim_id}/payee/1/unmask", {"purpose": "payment_dispute"}),
        ("GET", f"/claims/{claim_id}/payee-changes", None),
    ]

    responses = [api.call("garage_a", method, path, json=body) for method, path, body in calls]

    assert [(r.status_code, r.json()) for r in responses] == [(403, ROLE)] * len(calls), [
        (path, r.status_code) for (_m, path, _b), r in zip(calls, responses, strict=True)
    ]
    rows = [e for e in access.rows_since(db, since) if e.actor == "garage_a"]
    assert [(e.outcome, e.reason, e.claim_id) for e in rows] == [
        ("denied", "role", claim_id)
    ] * len(calls), "one denied row per call"
    assert access.leaks(access.responses_since(api, seen)) == []


@pytest.mark.req(REQ)
def test_a_garage_on_another_claim_learns_nothing_about_its_report(api: Api, db: Database) -> None:
    claims = access.two_claims(api, db)
    report = access.medical_report_on(api, claims.a.claim_id)
    since = access.mark(db)

    opened = api.call("garage_b", "GET", f"/documents/{report}")
    image = access.image(api, "garage_b", report)
    missing = api.call("garage_b", "GET", f"/documents/{access.MISSING_ID}")

    assert (opened.status_code, opened.json()) == (403, access.NOT_A_PARTY)
    assert (image.status_code, image.json()) == (403, access.NOT_A_PARTY)
    assert (missing.status_code, missing.json()) == (403, access.NOT_A_PARTY), "no oracle"
    for action in ("document.view", "photo.view"):
        assert access.denied(
            db, "garage_b", "not_a_party", action=action, target_id=report, since=since
        ), action


# --- staff: only the injury handler reads it ---


@pytest.mark.req(REQ)
def test_the_injury_handler_reads_the_report(api: Api, db: Database) -> None:
    """The pair: the report is there and readable by the entitled role, tokenised."""
    claims = access.two_claims(api, db)
    report = access.medical_report_on(api, claims.a.claim_id)

    injury = api.call("injury", "GET", f"/documents/{report}")

    assert injury.status_code == 200, injury.text
    assert injury.json()["kind"] == "medical_report"
    assert MEDICAL_MARKER in injury.json()["text"], "the injury handler reads the report"
    assert access.leaks([("injury view", injury.text)]) == [], "read tokenised"


@pytest.mark.req(REQ)
@pytest.mark.parametrize("user", ["intake", "adj_a", "senior", "manager", "investigator"])
def test_other_staff_see_the_report_listed_but_not_its_text(
    api: Api, db: Database, user: str
) -> None:
    claims = access.two_claims(api, db)
    claim_id = claims.a.claim_id
    report = access.medical_report_on(api, claim_id)
    since = access.mark(db)

    opened = api.call(user, "GET", f"/documents/{report}")
    listed = api.documents_of(claim_id, user)

    assert (opened.status_code, opened.json()) == (403, {"detail": "medical_restricted"})
    assert access.denied(
        db, user, "medical_restricted", action="document.view", target_id=report, since=since
    )
    assert [d["kind"] for d in listed if d["document_id"] == report] == ["medical_report"]
    assert MEDICAL_MARKER not in str(listed)


@pytest.mark.req(REQ)
def test_the_report_never_reaches_the_model_the_embedder_or_search(
    api: Api, db: Database, fake_llm: FakeLLM, fake_embedder: FakeEmbedder
) -> None:
    """Extraction reads the plain scan (the positive control) and skips the medical report:
    no prompt, chunk or embedding of it, so search never finds it (ADR-072)."""
    claims = access.two_claims(api, db)
    claim_id = claims.a.claim_id
    report = access.medical_report_on(api, claim_id)

    api.extracted(claim_id)
    query = "Advised rest for three weeks after the hospital discharge"
    found = api.search(claim_id, query)

    prompts = " ".join(text for _where, text in fake_llm.prompts())
    # Search embeds its own query, which holds the marker; leave it out (W83).
    embedded = " ".join(t for t in fake_embedder.texts() if t != query)
    assert "Workshop job card" in prompts, "control: the plain scan was sent for extraction"
    assert "Workshop job card" in embedded, "control: the plain scan was embedded"
    assert MEDICAL_MARKER not in prompts and MEDICAL_MARKER not in embedded
    assert "Apollo Speciality Hospital" not in prompts + embedded
    assert found.status_code == 200, found.text
    assert report not in {hit["document_id"] for hit in found.json()["results"]}


# --- declaring a medical report at upload ---


@pytest.mark.req(REQ)
@pytest.mark.parametrize(
    ("kind", "document_kind"),
    [
        ("photo", "medical_report"),
        ("email", "medical_report"),
        ("document", "claim_form"),
        ("document", CANARY_VALUE),
        ("document", ""),
    ],
    ids=["photo", "email", "other-value", "canary", "empty"],
)
def test_document_kind_is_only_medical_report_on_a_document(
    api: Api, db: Database, kind: str, document_kind: str
) -> None:
    claim_id = api.submitted_claim_id()
    if document_kind == CANARY_VALUE:
        document_kind = canary("health.diagnosis")

    response = access.upload_document(
        api, claim_id, access.medical_pdf(), kind=kind, document_kind=document_kind
    )

    assert response.status_code == 422, (
        f"POST /intake/documents (kind={kind}, document_kind) -> {response.status_code}"
    )
    assert access.leaks([("response", response.text)], access.audit_texts(db)) == []
    assert api.documents_of(claim_id) == []


@pytest.mark.req(REQ)
@pytest.mark.parametrize(
    "first_declared", [True, False], ids=["report-then-scan", "scan-then-report"]
)
def test_the_same_bytes_cannot_change_their_declaration(api: Api, first_declared: bool) -> None:
    """The same file sent again under the other declaration is refused, in both
    directions, and the stored kind does not change. The file here does not read as
    hospital paperwork, so only the declaration makes it a medical report (ADR-181)."""
    claim_id = api.submitted_claim_id()
    pdf = access.medical_note_pdf()

    first = access.upload_document(
        api, claim_id, pdf, document_kind="medical_report" if first_declared else None
    )
    again = access.upload_document(
        api, claim_id, pdf, document_kind=None if first_declared else "medical_report"
    )

    assert first.status_code == 201, first.status_code
    assert (again.status_code, again.json()) == (
        409,
        {"detail": "document_exists_with_other_kind"},
    )
    [stored] = api.documents_of(claim_id, "manager")
    assert stored["kind"] == ("medical_report" if first_declared else "document")


@pytest.mark.req(REQ)
@pytest.mark.parametrize(
    "first_declared", [True, False], ids=["report-then-scan", "scan-then-report"]
)
def test_a_discharge_summary_is_a_medical_report_declared_or_not(
    api: Api, first_declared: bool
) -> None:
    """A discharge summary reads as hospital paperwork, so it is a medical report whether
    it is declared or not (ADR-181): sent under both declarations, in either order, it is
    one document of kind medical_report, never stored or returned as a plain scan."""
    claim_id = api.submitted_claim_id()
    pdf = access.medical_pdf()

    first = access.upload_document(
        api, claim_id, pdf, document_kind="medical_report" if first_declared else None
    )
    again = access.upload_document(
        api, claim_id, pdf, document_kind=None if first_declared else "medical_report"
    )

    assert first.status_code == 201, first.status_code
    assert first.json()["kind"] == "medical_report"
    assert again.status_code == 200, again.status_code
    assert again.json()["document_id"] == first.json()["document_id"]
    assert again.json()["kind"] == "medical_report"
    [stored] = api.documents_of(claim_id, "manager")
    assert stored["kind"] == "medical_report"


@pytest.mark.req(REQ)
def test_the_declaration_is_part_of_the_idempotency_payload(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    pdf, key = access.medical_pdf(), new_key("medical")

    first = access.upload_document(api, claim_id, pdf, key=key)
    resent = access.upload_document(api, claim_id, pdf, key=key)
    undeclared = access.upload_document(api, claim_id, pdf, key=key, document_kind=None)

    assert first.status_code == 201, first.status_code
    assert resent.status_code == 200, resent.status_code
    assert resent.json()["document_id"] == first.json()["document_id"]
    assert resent.json()["kind"] == "medical_report"
    assert (undeclared.status_code, undeclared.json()) == (
        409,
        {"detail": "idempotency_key_reused_with_different_request"},
    )
