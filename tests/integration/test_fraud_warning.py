"""Fraud warnings follow unresolved evidence across checks and case closure."""

import pytest

from tests.integration.test_web_ui import Web
from tests.integration.test_web_ui import web as web
from tests.support import fraud
from tests.support.api import Api
from web.api import Reply


def test_warning_history_and_closure(api: Api, web: Web) -> None:
    api.load_repair_rates()
    claim_id = fraud.file_claim(api, "CL-30611")
    [signal] = api.fraud_signals(claim_id)
    path = f"/claims/{claim_id}"
    signals = path + "/fraud-signals"
    view = signals + "?review=true"
    assert "review" not in api.call("adj_a", "GET", signals).json()
    for user in ("intake", "settlement"):
        assert api.call(user, "GET", view).status_code == 403
    review = api.call("adj_a", "GET", view).json()["review"]
    assert review == {
        "holding_signal": True,
        "inflated_signal_id": signal["signal_id"],
        "comparison": {
            "estimate": "380000.00",
            "market": "180000.00",
            "above_market_pct": "111.11",
        },
    }
    web.act_as("adj_a")
    web.client.post("/lang", data={"csrf_token": web.csrf(), "lang": "ja", "next": "/"})
    assessment = path + "?tab=assessment"
    page = web.client.get(assessment).text
    assert "調査開始前" in page and "要調査" in page and "+111.11%" in page
    api.submit_estimate(claim_id, fraud.fixture("CL-30418", "estimate.json"))
    assert api.fraud_signals(claim_id) == []
    assert api.call("adj_a", "GET", view).json()["review"] == review
    case = api.open_investigation_for(claim_id, "inflated_estimate", signal["signal_id"]).json()
    page = web.client.get(assessment).text
    assert "調査中" in page and "調査開始前" not in page and "+111.11%" in page
    closed = api.call(
        "investigator",
        "POST",
        f"{path}/investigations/{case['case_id']}/closure",
        json={"reason_code": "evidence_explained"},
    )
    assert closed.is_success
    assert "review" not in api.call("adj_a", "GET", view).json()
    assert 'data-testid="fraud-warning"' not in web.client.get(assessment).text


def test_intake_claim_view_does_not_request_fraud_review(api: Api, web: Web) -> None:
    path = f"/claims/{api.submitted_claim_id()}"
    web.act_as("intake")

    assert web.client.get(path + "?tab=coverage").is_success
    assert ("GET", path + "/fraud-signals?review=true") not in web.api_calls


def test_fraud_warning_keeps_payment_hold_reason(
    api: Api, web: Web, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = f"/claims/{api.submitted_claim_id()}"
    web.act_as("adj_a")
    client = web.app.state.api
    real_get = client.get

    def get(token: str | None, requested_path: str) -> Reply:
        if requested_path == path + "/fraud-signals?review=true":
            return Reply(200, {"signals": [], "review": {"holding_signal": False}})
        if requested_path == path + "/payments":
            return Reply(200, [{"status": "held", "hold_reason": "fraud_check_failed"}])
        return real_get(token, requested_path)

    monkeypatch.setattr(client, "get", get)
    page = web.client.get(path + "?tab=coverage")
    assert page.is_success
    assert 'data-testid="fraud-warning"' in page.text
    assert page.text.count('data-testid="hold-banner"') == 1
    assert "fraud_check_failed" in page.text
