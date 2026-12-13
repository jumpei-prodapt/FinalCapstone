"""NEG-GARAGE-MEDICAL on the routes S7 adds (W74): a garage or claimant linked to the claim
gets nothing of a medical report through the summary, the copilot or search.

ADR-071: a party may only read its own claim's status, listed documents and (claimant)
payments; every other route is 403 `role`, audited, decided before anything is read.
ADR-072 and ADR-076: a medical report's summary is the injury handler's alone. So a
linked party asking for the summary, asking the copilot or searching gets 403
`{"detail": "role"}`, an audit row with reason `role`, no text of the report and no
model call.
"""

from __future__ import annotations

import pytest

from app.db import Database
from tests.support.api import Api
from tests.support.copilot import (
    INJURY_MARKER,
    CopilotScript,
    answer,
    ask,
    denied,
    link_party,
    sign_in_others,
    summarise,
    summary_reply,
    upload_injury_report,
)
from tests.support.llm import FakeLLM

PARTIES = ("garage", "claimant")
ROLE = {"detail": "role"}


@pytest.mark.req("NEG-GARAGE-MEDICAL")
def test_a_linked_party_gets_no_medical_text_through_summary_copilot_or_search(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    sign_in_others(api, db)
    claim_id = api.submitted_claim_id()
    report_id = str(upload_injury_report(api, claim_id)["document_id"])
    for party in PARTIES:
        link_party(api, claim_id, party)
    fake_llm.respond("summary", summary_reply((f"Entry 2 of the {INJURY_MARKER}.", [2])))
    fake_llm.respond("copilot", CopilotScript(answer("Nothing to add.")))
    first = len(api.responses)

    for party in PARTIES:
        summary = summarise(api, report_id, party)
        assert (summary.status_code, summary.json()) == (403, ROLE), (
            f"summary as linked {party} -> {summary.status_code}"
        )
        assert denied(db, "document.summary", party), f"{party}'s summary request is audited"

        copilot = api.call(
            party,
            "POST",
            f"/claims/{claim_id}/copilot",
            json={"question": "What do the clinic records say?"},
        )
        assert (copilot.status_code, copilot.json()) == (403, ROLE), (
            f"copilot as linked {party} -> {copilot.status_code}"
        )
        assert denied(db, "copilot.ask", party, claim_id), f"{party}'s question is audited"

        search = api.search(claim_id, INJURY_MARKER, user=party)
        assert (search.status_code, search.json()) == (403, ROLE), (
            f"search as linked {party} -> {search.status_code}"
        )
        assert denied(db, "search.run", party, claim_id), f"{party}'s search is audited"

    assert fake_llm.of("summary") == [] and fake_llm.of("copilot") == [], (
        "a refused request never reaches the model"
    )
    seen = [w for w, text in api.responses[first:] if INJURY_MARKER in text]
    assert seen == [], f"the report's text reached a party in: {seen}"

    # Controls: the same routes answer the injury handler and staff.
    own = summarise(api, report_id, "injury")
    assert own.status_code == 200, f"control: injury handler summary -> {own.status_code}"
    staff = ask(api, claim_id, "What is the claim's status?")
    assert staff.status_code == 200, f"control: adjuster copilot -> {staff.status_code}"
