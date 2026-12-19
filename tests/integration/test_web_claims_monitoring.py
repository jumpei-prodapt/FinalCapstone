"""The web UI's claims operations screen (ADR-179): the claims manager sees the queues,
cycle times and checks with the claim ids of what waits, and no clear value; every other
role is shown the API's refusal; the oversight menu links to it. Against the real API in
process, as the other web tests."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from app import users
from app.db import Database
from tests.integration.test_web_ui import ROLES, Web, no_clear_values
from tests.support.api import Api
from tests.support.copilot import sign_in_others
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim
from web.main import create_app

PAGE = "/monitoring/claims"


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    api.tokens["ai_ops"] = users.create_user(db, "ai_ops", "ai_ops")
    roles = {**ROLES, "ai_ops": "ai_ops"}
    users_ = {name: {"role": role, "token": api.tokens[name]} for name, role in roles.items()}
    return Web(create_app(api_http=api.client, users=users_))


def test_the_manager_sees_queues_cycle_times_and_checks(
    api: Api, app: FastAPI, web: Web, fake_llm: FakeLLM
) -> None:
    claim_id = prepared_claim(api, app, fake_llm, coverage="held", damage=None).claim_id
    web.act_as("manager")

    html = web.client.get(PAGE).text

    for heading in (
        "What waits and why",
        "Cycle times",
        "Open claims by step",
        "Checks against thresholds",
    ):
        assert heading in html, heading
    assert f'href="/claims/{claim_id}"' in html, "the held claim is listed by its id"
    assert "<td>held_oldest_hours</td>" in html
    assert 'href="/monitoring/claims"' in html and 'aria-current="page"' in html
    no_clear_values(html)


def test_the_screen_speaks_japanese(web: Web) -> None:
    web.act_as("manager")
    web.client.get(PAGE)
    switched = web.client.post(
        "/lang", data={"csrf_token": web.csrf(), "lang": "ja", "next": PAGE}, follow_redirects=False
    )
    assert switched.status_code == 303
    html = web.client.get(PAGE).text
    for text in ("クレーム運用", "待っているものと理由", "処理日数"):
        assert text in html, text


@pytest.mark.parametrize("user", sorted((set(ROLES) | {"ai_ops"}) - {"manager"}))
def test_every_other_role_sees_the_refusal(web: Web, user: str) -> None:
    web.act_as(user)
    refused = web.client.get(PAGE).text
    assert 'data-code="role"' in refused and "HTTP 403" in refused, user
    assert "Cycle times" not in refused


def test_the_ai_monitoring_screen_links_to_it(web: Web) -> None:
    web.act_as("manager")
    assert 'href="/monitoring/claims"' in web.client.get("/monitoring").text
