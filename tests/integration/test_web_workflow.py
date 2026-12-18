"""Task guidance uses the API's snapshots. Navigation must never perform work."""

import re

import httpx
import pytest

from app.db import Database
from tests.integration.test_web_redesign import block
from tests.integration.test_web_ui import ROLES, Web, fake_web, no_clear_values
from tests.support.api import Api
from tests.support.copilot import sign_in_others
from tests.support.forms import cl_30418_form
from web.main import create_app


@pytest.fixture
def desk(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    web = Web(create_app(api_http=api.client, users=users))
    web.act_as("adj_a")
    return web


def test_assessment_separates_no_snapshot_from_unfinished_checks(desk: Web, api: Api) -> None:
    claim = api.submitted_claim_id()
    path = f"/claims/{claim}"
    before = desk.client.get(path).text
    assert "No calculation yet" in before
    assert "Not run" not in before
    assert f'href="{path}?tab=coverage#sec-documents"' in before
    assert not desk.api_posts()

    result = desk.client.post(
        f"{path}/recommendation",
        data={"csrf_token": desk.csrf()},
        headers={"HX-Request": "true"},
    ).text
    assert desk.api_posts() == [f"{path}/recommendation"]
    assert 'id="claim-progress" hx-swap-oob="outerHTML"' in result
    assert 'data-testid="completed-checks">0 / 4<' in result
    assert result.count("Not run") >= 4
    assert "standard_review" in result
    assert "HTTP 200" not in result
    assert f'href="{path}?tab=coverage#sec-photos"' in result
    assert f'href="{path}?tab=investigation#fraud-check"' in result
    assert "Review outstanding checks" in desk.client.get("/").text
    assert "Review outstanding checks" in desk.client.get(path).text
    no_clear_values(result)


def test_single_claim_check_and_explicit_recalculation(desk: Web, api: Api) -> None:
    path = f"/claims/{api.submitted_claim_id()}"
    desk.post(f"{path}/recommendation")
    result = desk.post(f"{path}/fraud-check").text
    assert 'data-code="done"' in result and "Recalculate" in result
    assert desk.api_posts() == [f"{path}/recommendation", f"{path}/fraud-check"]
    assert 'data-testid="completed-checks">0 / 4<' in desk.client.get(path).text
    refreshed = desk.post(f"{path}/recommendation").text
    assert 'data-testid="completed-checks">1 / 4<' in refreshed
    assert "Completed" in refreshed
    no_clear_values(refreshed)


def test_payout_has_no_scenario_defaults_and_change_is_secondary(desk: Web, api: Api) -> None:
    path = f"/claims/{api.submitted_claim_id()}"
    page = desk.client.get(f"{path}?tab=payments").text
    form = page.split('data-testid="propose-form">')[1].split("</form>")[0]
    for field in ("amount", "reason", "policy_clause"):
        assert not re.search(rf'name="{field}"[^>]*value=', form)
    assert "420000.00" not in page
    assert 'data-testid="proposal" open' in page
    assert 'data-testid="change-tools" open' not in page
    assert 'name="use_scenario" checked' not in page
    assert not desk.api_posts()
    no_clear_values(page)


def test_queue_and_claim_agree_on_the_handoff(desk: Web, api: Api) -> None:
    claim = api.submitted_claim_id()
    payment = api.propose(claim, "150000.00").json()["payment_id"]
    assert claim not in block(desk.client.get("/").text, "your-turn")
    assert payment not in block(desk.client.get("/approvals").text, "for-you")
    desk.act_as("adj_b")
    assert claim in block(desk.client.get("/").text, "your-turn")
    for path in ("/", f"/claims/{claim}"):
        assert f'href="/approvals?p={payment}"' in desk.client.get(path).text
    desk.act_as("adj_a")
    desk.post(f"/claims/{claim}/payee", use_scenario="on")
    assert claim not in block(desk.client.get("/").text, "your-turn")
    desk.act_as("adj_b")
    page = desk.client.get("/").text
    assert claim in block(page, "your-turn")
    assert f'href="/claims/{claim}?tab=payments#sec-payee"' in page
    assert f'href="/approvals?p={payment}"' not in page
    no_clear_values(page)


def test_queue_sorts_by_report_date_but_keeps_selection(desk: Web, api: Api) -> None:
    recent = api.submitted_claim_id()
    old = api.submitted_claim_id(
        cl_30418_form(claim_id="CL-30419", incident_date="2026-10-01", reported_date="2026-10-02")
    )
    page = desk.client.get(f"/?c={recent}").text
    tasks = block(page, "your-turn")
    assert tasks.index(old) < tasks.index(recent)
    assert f'href="/?c={recent}" aria-current="true"' in tasks
    assert f'href="/claims/{recent}?tab=assessment"' in page
    assert not desk.api_posts()


def test_approval_compares_the_actual_estimate_even_below_it(desk: Web, api: Api) -> None:
    claim = api.submitted_claim_id()
    payment = api.propose(claim, "150000.00").json()["payment_id"]
    desk.act_as("adj_b")
    page = desk.client.get(f"/approvals?p={payment}").text
    comparison = page.split('data-testid="compare">')[1].split("</div>")[0]
    assert "₹1,80,000.00" in comparison and "₹1,50,000.00" in comparison
    result = desk.client.post(
        f"/payments/{payment}/approve",
        data={"csrf_token": desk.csrf()},
        headers={"HX-Request": "true"},
    )
    assert result.headers["HX-Redirect"] == f"/approvals?p={payment}"
    assert desk.api_posts() == [f"/payments/{payment}/approve"]
    assert not api.payment(payment)["executed"]


@pytest.mark.parametrize(
    ("status", "message", "target"),
    [
        ("stale", "Check again", "coverage#coverage-check"),
        ("held", "On hold", "coverage#coverage-check"),
        ("completed", "Review the payout amount", "payments"),
    ],
)
def test_checklist_guidance_matches_the_snapshot(status: str, message: str, target: str) -> None:
    path = "/claims/CL-30418"

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == path:
            return httpx.Response(
                200,
                json={
                    "status": "in_review",
                    "policy_number": "",
                    "claimant": {},
                    "payee": {},
                    "estimate_amount": "180000",
                    "reserve": "179000",
                },
            )
        if request.url.path == path + "/recommendation":
            return httpx.Response(
                200,
                json={
                    "stages": {
                        "extraction": "completed",
                        "coverage": status,
                        "damage": "completed",
                        "fraud": "completed",
                    },
                    "recommendation": "fast_track" if status == "completed" else "standard_review",
                    "reserve": {"amount": "179000", "wording": {}},
                    "reasons": [],
                },
            )
        return httpx.Response(200, json=[])

    web = fake_web(answer)
    web.act_as("adj_a")
    page = web.client.get(path + "?tab=assessment").text
    assert message in page
    guidance = page.split('data-testid="waiting-on"')[1].split('id="claim-tabs"')[0]
    assert f'href="{path}?tab={target}"' in guidance
    assert not web.api_posts()


def test_apply_fraud_check_redirects_only_after_explicit_recalculation(desk: Web, api: Api) -> None:
    path = f"/claims/{api.submitted_claim_id()}"
    assert 'data-testid="apply-check"' not in desk.client.get(path + "?tab=investigation").text
    assert 'data-testid="apply-check"' in desk.post(path + "/fraud-check").text
    assert desk.api_posts() == [path + "/fraud-check"]
    reply = desk.client.post(
        path + "/recommendation",
        headers={"HX-Target": "sec-investigation", "X-CSRF-Token": desk.csrf()},
    )
    assert reply.headers["hx-redirect"] == path + "?tab=assessment#basis"
    assert desk.api_posts() == [path + "/fraud-check", path + "/recommendation"]
