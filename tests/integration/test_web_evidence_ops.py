"""Read-only evidence navigation, photo interpretation, and AI operations triage."""

import httpx
from fastapi import FastAPI

from tests.integration.test_web_replaces_workbench import LABELS, _filed
from tests.integration.test_web_ui import Web, fake_web, no_clear_values
from tests.integration.test_web_ui import web as web
from tests.support.access import medical_report_on
from tests.support.api import Api
from tests.support.fraud import file_claim
from tests.support.llm import FakeLLM


def test_photos_are_inspectable_without_sending_to_a_model(
    app: FastAPI, api: Api, web: Web
) -> None:
    claim = _filed(api, app)
    medical_report_on(api, claim)
    web.act_as("adj_a")
    docs = api.call("adj_a", "GET", f"/claims/{claim}/documents").json()
    photos = [row["document_id"] for row in docs if row["kind"] == "photo"]
    assert photos
    page = web.client.get(f"/claims/{claim}?tab=photos").text
    assert 'data-start="photos"' in page and 'href="#sec-photos"' in page
    assert 'data-testid="photo-viewer"' in page
    assert "Enlarge photo" in page and "Analyse all photos" in page
    assert 'data-testid="documents"' in page
    for doc in photos:
        assert f'src="/claims/{claim}/photos/{doc}"' in page
        assert f"/documents/{doc}/summary" not in page
        assert f"/document?document_id={doc}" not in page
    preview = f"/claims/{claim}/photo-view"
    detail = web.client.get(f"{preview}/{photos[0]}")
    assert detail.status_code == 200
    assert f'src="/claims/{claim}/photos/{photos[0]}"' in detail.text
    assert "/original" not in detail.text
    paper = next(row["document_id"] for row in docs if row["kind"] != "photo")
    assert web.client.get(f"{preview}/{paper}").status_code == 404
    assert web.client.get(f"{preview}/invalid").status_code == 400
    other = file_claim(api, "CL-30502")
    assert web.client.get(f"/claims/{other}/photo-view/{photos[0]}").status_code == 404
    web.act_as("settlement")
    denied = web.client.get(f"{preview}/{photos[0]}")
    assert denied.status_code == 403
    assert "<img" not in denied.text
    assert not web.api_posts()
    no_clear_values(page)
    no_clear_values(detail.text)


def test_no_photos_has_an_empty_state_without_an_analysis_action(api: Api, web: Web) -> None:
    claim = api.submitted_claim_id()
    web.act_as("adj_a")
    page = web.client.get(f"/claims/{claim}?tab=coverage").text
    assert "No photos on this claim." in page
    assert 'data-testid="photo-viewer"' not in page
    assert 'data-testid="analyse-photos"' not in page


def test_each_result_is_shown_with_its_photo_and_held_runs_show_no_findings(
    app: FastAPI, api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    claim = _filed(api, app)
    web.act_as("adj_a")
    web.client.post("/lang", data={"csrf_token": web.csrf(), "lang": "ja"})
    fake_llm.respond("damage", LABELS)
    result = web.post(f"/claims/{claim}/damage").text
    assert 'data-testid="photo-findings"' in result
    for term in ("リアバンパー", "へこみ", "中程度", "見積との照合"):
        assert term in result
    matched = result.split('data-outcome="seen_in_photos"', 1)[1].split("</article>", 1)[0]
    assert "リアバンパー" in matched and 'for="shot-1"' in matched
    unmatched = result.split('data-outcome="not_seen_in_photos"', 1)[1].split("</article>", 1)[0]
    assert 'for="shot-' not in unmatched
    no_clear_values(result)
    fake_llm.respond("damage", ConnectionError())
    held = web.post(f"/claims/{claim}/damage").text
    assert 'data-code="llm_unavailable"' in held
    assert 'data-testid="photo-viewer"' in held
    assert 'data-testid="photo-findings"' not in held
    assert 'data-testid="estimate-comparison"' not in held
    assert "リアバンパー" not in held
    no_clear_values(held)


def test_monitoring_separates_no_calls_from_normal(api: Api, web: Web) -> None:
    web.act_as("manager")
    page = web.client.get("/monitoring").text
    assert "No AI calls in this period" in page
    assert 'data-testid="ops-alert"' not in page
    assert 'data-testid="unrated"' in page
    assert "docs/ai-monitoring-alerts.md" not in page
    no_clear_values(page)


def test_api_status_drives_urgency_even_when_the_sample_is_small() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/monitoring/ai":
            return httpx.Response(403, json={"detail": "role"})
        stage = {"stage": "damage", "held": 1, "holds_by_reason": {"llm_unavailable": 1}}
        report = {
            "window": {"since": "2026-12-01T00:00", "until": "2026-12-02T00:00"},
            "summary": {
                "status": "red",
                "checks_by_status": {"red": 1, "amber": 1, "low_volume": 1},
            },
            "model_calls": {"calls": 1, "held": 1, "by_stage": [dict(stage, calls=1)]},
            "stages": {"by_stage": [dict(stage, runs=1, completed=0)]},
            "drift": {"features": []},
            "checks": [
                dict(
                    metric="model_hold_rate",
                    status="low_volume",
                    count=1,
                    value=1,
                    amber=0.02,
                    red=0.05,
                ),
                dict(
                    metric="coverage_unclear_rate",
                    status="amber",
                    count=20,
                    value=0.2,
                    amber=0.15,
                    red=0.3,
                ),
                dict(metric="unknown_tool_denials", status="red", count=1, value=1, amber=1, red=1),
            ],
        }
        return httpx.Response(200, json=report)

    web = fake_web(answer, {"ops": "ai_ops"})
    web.act_as("ops")
    web.client.post("/lang", data={"csrf_token": web.csrf(), "lang": "ja"})
    html = web.client.get("/monitoring?hours=168").text
    assert html.count('data-testid="ops-alert"') == 2
    assert html.index("未登録ツールの呼び出し") < html.index("補償判断の保留率")
    assert "20%" in html and "15%" in html
    assert "損傷解析" in html and "AIに接続できません" in html
    assert "件数不足" in html and "セキュリティ担当" in html
    assert not web.api_posts()
    no_clear_values(html)
