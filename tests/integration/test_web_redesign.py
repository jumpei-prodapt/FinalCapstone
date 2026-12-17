"""The redesigned web UI (ADR-151, third revision; docs/ux/web-redesign.ja.md): the
navigation rail, My work with the claims waiting on you first, the claim's stepper and
next step, tabs that hold the sections one step needs, approvals as list and detail with
the payout's basis beside it, the investigation hold, and the English/Japanese switch.

The role-fitted lists compare what the API returns (the next actor, the payout's
required approver) with the session's role; the API still decides every action.
"""

from __future__ import annotations

import re

import pytest

from app.db import Database
from tests.integration.test_web_ui import ROLES, Web, no_clear_values
from tests.support.api import Api
from tests.support.copilot import sign_in_others
from web.main import create_app

FILLED = re.compile(r'class="btn filled"')


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    return Web(create_app(api_http=api.client, users=users))


def block(page: str, testid: str) -> str:
    """The list with this test id, up to its end."""
    start = page.index(f'data-testid="{testid}"')
    return page[start : page.index("</ul>", start)]


# --- navigation ---


def test_the_rail_offers_the_work_areas_and_new_claim_first(web: Web, api: Api) -> None:
    web.act_as("adj_a")
    page = web.client.get("/").text
    rail = page[page.index('class="rail"') : page.index("</nav>", page.index('class="rail"'))]
    assert rail.index('href="/intake"') < rail.index('href="/"'), "New claim is the rail's FAB"
    for href in ("/", "/claims", "/approvals", "/investigations", "/monitoring"):
        assert f'href="{href}" class="railitem' in rail, href
    assert 'class="railitem on" aria-current="page"' in rail
    assert 'data-testid="identity-form"' in page, "the demo switch sits in the account menu"


# --- My work: list and detail ---


def test_my_work_lists_the_claims_waiting_on_my_role_first(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    page = web.client.get("/").text
    assert f'href="/?c={claim_id}"' in block(page, "your-turn")
    assert 'data-testid="chosen"' in page
    assert f'class="btn filled" href="/claims/{claim_id}?tab=assessment"' in page
    no_clear_values(page)

    web.act_as("manager")
    page = web.client.get("/").text
    assert f'href="/?c={claim_id}"' not in block(page, "your-turn")
    assert f'href="/?c={claim_id}"' in block(page, "waiting-others")


def test_the_claims_list_filters_and_searches_only_what_the_api_listed(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    assert f'href="/claims/{claim_id}"' in web.client.get("/claims").text
    assert f'href="/claims/{claim_id}"' not in web.client.get("/claims?filter=settled").text
    assert f'href="/claims/{claim_id}"' in web.client.get(f"/claims?filter=all&q={claim_id}").text
    assert f'href="/claims/{claim_id}"' not in web.client.get("/claims?q=CL-99999").text
    assert web.client.get("/claims?filter=anything").status_code == 200


# --- the claim: stepper, next step, tabs with sections ---


def test_the_claim_shows_its_step_its_next_step_and_five_tabs(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    page = web.client.get(f"/claims/{claim_id}").text
    assert 'data-testid="stepper"' in page and 'aria-current="step"' in page
    assert page.count('role="tab"') == 5
    # The next step's tab is open and it is my turn: its own button is the one filled
    # action (the lead tab), and the next-step card adds no second button for it.
    assert 'id="tab-body" class="lead"' in page and not FILLED.search(page)
    other = web.client.get(f"/claims/{claim_id}?tab=payments").text
    assert len(FILLED.findall(other)) == 1, "elsewhere, the card's button leads to the step"
    assert f'hx-get="/claims/{claim_id}/tab/assessment?lead=1"' in other
    web.act_as("manager")
    theirs = web.client.get(f"/claims/{claim_id}").text
    assert 'class="lead"' not in theirs and not FILLED.search(theirs), "not my turn"
    web.act_as("adj_a")
    evidence = web.client.get(f"/claims/{claim_id}?tab=documents").text
    marked = evidence.split('aria-selected="true"')[0].rsplit("<a ", 1)[1]
    assert 'id="tab-coverage"' in marked, "a section's name opens the tab that holds it"
    for section in ("coverage", "documents", "photos"):
        assert f'data-testid="tab-{section}"' in evidence, section


def test_an_action_redraws_only_its_own_section(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    reply = web.client.post(
        f"/claims/{claim_id}/recommendation",
        data={"csrf_token": web.csrf()},
        headers={"HX-Request": "true"},
    )
    assert reply.status_code == 200
    assert reply.text.lstrip().startswith('<section class="sec" id="sec-assessment"')
    assert 'id="claim-tabs"' not in reply.text
    assert 'hx-target="#sec-assessment" hx-swap="outerHTML"' in reply.text


def test_the_investigation_hold_shows_on_the_claim_and_in_investigations(
    web: Web, api: Api
) -> None:
    claim_id, payment_id = api.approved_payment("150000.00")
    assert api.open_investigation(claim_id).status_code == 201
    api.execute(payment_id)
    web.act_as("manager")
    page = web.client.get(f"/claims/{claim_id}").text
    assert 'data-testid="hold-banner"' in page
    listed = web.client.get("/investigations").text
    assert f'href="/claims/{claim_id}?tab=investigation"' in block(listed, "investigations")
    no_clear_values(listed)


# --- approvals: list and detail, the API decides ---


def test_a_payout_routed_to_my_role_is_for_me_with_its_basis_beside_it(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(
        claim_id, "420000.00", excess_reason_code="supplementary_estimate"
    ).json()["payment_id"]
    route = api.payment(payment_id)["required_approver_role"]
    holder = next(name for name, role in ROLES.items() if role == route)

    web.act_as(holder)
    page = web.client.get(f"/approvals?p={payment_id}").text
    assert f'id="pay-{payment_id}"' in block(page, "for-you")
    assert 'data-testid="decision"' in page and "<meter" in page
    assert "₹4,20,000.00" in page and "Above the garage estimate by" in page
    assert len(FILLED.findall(page)) == 1, "the approval is this screen's one filled action"
    no_clear_values(page)

    web.act_as("adj_b")
    page = web.client.get(f"/approvals?p={payment_id}").text
    assert f'id="pay-{payment_id}"' in block(page, "approval-queue")
    assert not FILLED.search(page), "routed elsewhere: the button is offered, not urged"
    over = web.post(f"/payments/{payment_id}/approve")
    assert 'data-code="authority_limit"' in over.text, "the API decides, not the list"


def test_the_requester_is_told_before_trying_to_approve_their_own_payout(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00").json()["payment_id"]
    web.act_as("adj_a")
    page = web.client.get(f"/approvals?p={payment_id}").text
    assert "You requested this payout" in page
    assert not FILLED.search(page)
    own = web.post(f"/payments/{payment_id}/approve")
    assert 'data-code="self_approval"' in own.text


# --- language: a UI preference, codes unchanged ---


def test_the_language_switch_changes_wording_and_keeps_codes(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    english = web.client.get(f"/claims/{claim_id}").text
    assert "Waiting on" in english and 'lang="en"' in english
    calls = len(web.api_calls)
    switched = web.client.post(
        "/lang",
        data={"csrf_token": web.csrf(), "lang": "ja", "next": f"/claims/{claim_id}"},
        follow_redirects=False,
    )
    assert switched.status_code == 303 and switched.headers["location"] == f"/claims/{claim_id}"
    assert not [c for c in web.api_calls[calls:] if c[0] == "POST"], "a UI preference only"
    japanese = web.client.get(f"/claims/{claim_id}").text
    assert "待っていること" in japanese and 'lang="ja"' in japanese
    assert '<span class="code">received</span>' in japanese, "the API's codes stay as they are"
    no_clear_values(japanese)
    web.act_as("adj_b")
    assert "待っていること" in web.client.get(f"/claims/{claim_id}").text, "kept across a switch"


def test_the_language_switch_needs_the_csrf_token_and_a_page_of_ours(web: Web) -> None:
    web.act_as("adj_a")
    stale = web.client.post("/lang", data={"lang": "ja"}, follow_redirects=False)
    assert stale.status_code == 403 and 'data-code="csrf"' in stale.text
    away = web.client.post(
        "/lang",
        data={"csrf_token": web.csrf(), "lang": "ja", "next": "https://elsewhere.test/"},
        follow_redirects=False,
    )
    assert away.headers["location"] == "/", "never a URL from the form"
    odd = web.client.post(
        "/lang", data={"csrf_token": web.csrf(), "lang": "xx"}, follow_redirects=False
    )
    assert odd.status_code == 303
    assert 'lang="en"' in web.client.get("/").text or 'lang="ja"' in web.client.get("/").text


def test_a_location_that_came_back_as_a_token_reads_hidden_value() -> None:
    """A place word a recogniser took for a name comes back as a token; the list and the
    claim say "hidden value" instead of drawing the raw token."""
    from web import core

    env = core.environment()
    token = "tok_name_" + "a2" * 10
    drawn = env.from_string("{% if x is token %}hidden value{% else %}{{ x }}{% endif %}")
    assert drawn.render(x=token) == "hidden value"
    assert drawn.render(x="Adyar, Chennai") == "Adyar, Chennai"
