"""The redesign's second part (ADR-151 third revision, build order P2): the new claim as
one form in five steps, the payee change as its three steps with the open one first, the
party view, the documents and summary, the oversight screens and Japanese wording in the
claim's sections. The API still decides every action."""

from __future__ import annotations

import re

import pytest

from app.db import Database
from tests.integration.test_web_ui import ROLES, Web, no_clear_values
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others
from web.main import create_app

FILLED = re.compile(r'class="btn filled"')


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    return Web(create_app(api_http=api.client, users=users))


def test_the_new_claim_is_one_form_in_five_steps_with_one_action(web: Web) -> None:
    web.act_as("intake")
    page = web.client.get("/intake").text
    steps = ("step-incident", "step-vehicle", "step-claimant", "step-payee", "step-review")
    for anchor in steps:
        assert f'id="{anchor}"' in page and f'href="#{anchor}"' in page, anchor
    start = page.index('data-testid="intake-form"')
    form = page[start : page.index("</form>", start)]
    assert all(f'id="{anchor}"' in form for anchor in steps), "one form, one POST"
    for field in ("payee_holder", "payee_account", "payee_ifsc"):
        assert f'type="password" name="{field}"' in form, field
    assert len(FILLED.findall(page)) == 1


def test_the_payee_change_opens_on_the_step_it_waits_for(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    before = web.client.get(f"/claims/{claim_id}/tab/payee").text
    assert 'data-testid="payee-open"' not in before
    asked = web.post(f"/claims/{claim_id}/payee", use_scenario="on")
    assert 'data-code="done"' in asked.text
    web.act_as("adj_b")
    page = web.client.get(f"/claims/{claim_id}/tab/payee").text
    steps = page[
        page.index('data-testid="payee-steps"') : page.index(
            "</ol>", page.index('data-testid="payee-steps"')
        )
    ]
    current = steps.split('aria-current="step"')[1]
    assert current.lstrip(">").startswith("Verify by call-back")
    assert 'data-testid="payee-open"' in page and "v2" in page
    verify = page[
        page.index("2 · Verify by call-back") - 80 : page.index('data-testid="payee-verify"')
    ]
    assert "open" in verify, "the step the change waits for is the one shown open"
    assert 'name="version" value="2"' in page
    no_clear_values(page)


def test_a_party_gets_its_own_view_on_the_documents_shared_with_it(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    link_party(api, claim_id, "garage")
    web.act_as("garage")
    page = web.client.get(f"/claims/{claim_id}").text
    assert 'data-testid="party-view"' in page
    marked = page.split('aria-selected="true"')[0].rsplit("<a ", 1)[1]
    assert 'id="tab-coverage"' in marked, "a party opens on the evidence shared with it"
    assert 'data-testid="next-actor"' not in page and not FILLED.search(page)
    assert "( days later)" not in page, "a value the party view leaves out is not drawn"
    body = page[page.index('id="tab-body"') :]
    assert body.index('id="sec-documents"') < body.index('id="sec-coverage"'), "documents first"
    no_clear_values(page)


def test_the_documents_mark_a_medical_report_as_restricted(web: Web, api: Api) -> None:
    from tests.support.access import medical_report_on

    claim_id = api.submitted_claim_id()
    medical_report_on(api, claim_id)
    web.act_as("adj_a")
    page = web.client.get(f"/claims/{claim_id}?tab=documents").text
    assert "medical_report" in page and 'class="tag warn">restricted<' in page
    no_clear_values(page)


def test_the_oversight_screens_share_one_header_and_sub_navigation(web: Web) -> None:
    web.act_as("manager")
    for path in ("/monitoring", "/fraud", "/security"):
        page = web.client.get(path).text
        assert "<h1>Oversight</h1>" in page, path
        assert f'class="chip on" href="{path}" aria-current="page"' in page, path
        assert 'class="railitem on"' in page and 'href="/monitoring" class="railitem on"' in page


def test_japanese_reaches_the_claim_sections_and_keeps_the_codes(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    web.client.post("/lang", data={"csrf_token": web.csrf(), "lang": "ja"})
    payout = web.client.get(f"/claims/{claim_id}?tab=payments").text
    assert "支払を申請" in payout and "振込先の変更" in payout
    assert (
        'name="excess_reason_code"' in payout
        and "<option>supplementary_estimate</option>" in payout
    )
    assessment = web.client.get(f"/claims/{claim_id}?tab=assessment").text
    assert "推奨と支払備金を計算" in assessment
    intake = web.client.get("/intake").text
    assert "受付を記録" in intake
    no_clear_values(payout)


def test_an_open_payee_change_is_the_next_step_before_the_payout(web: Web, api: Api) -> None:
    """Payouts wait until a payee change is decided (ADR-070), so the claim's next step is
    the change's open step, read from the API's payee history, not the voided approval."""
    claim_id, _ = api.approved_payment("150000.00")
    web.act_as("adj_a")
    asked = web.post(f"/claims/{claim_id}/payee", use_scenario="on")
    assert 'data-code="done"' in asked.text

    def card(page: str) -> str:
        start = page.index('data-testid="waiting-on"')
        return page[start : page.index('id="claim-tabs"', start)]

    page = web.client.get(f"/claims/{claim_id}").text
    assert not re.search(r"\b1 days later", page), "one day is singular"
    own = card(page)
    assert "Payee change v2: call-back verification" in own
    assert "Verify payee change" in own and "/approvals?p=" not in own
    assert "your turn" not in own, "the requester cannot verify their own change"

    web.act_as("adj_b")
    other = card(web.client.get(f"/claims/{claim_id}").text)
    assert (
        "your turn" in other and 'href="/claims/' + claim_id + '?tab=payments#sec-payee"' in other
    )

    verified = web.post(
        f"/claims/{claim_id}/payee/verification",
        version="2",
        channel="phone_on_file",
        outcome="confirmed",
        use_scenario_digits="on",
    )
    assert 'data-code="done"' in verified.text
    web.act_as("senior")
    decide = card(web.client.get(f"/claims/{claim_id}").text)
    assert "Payee change v2: approval" in decide and "Decide payee change" in decide
    assert "your turn" in decide
