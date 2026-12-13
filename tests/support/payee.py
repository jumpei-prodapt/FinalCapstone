"""The payee change workflow through the API (ADR-070).

request (POST /claims/{id}/payee) -> out-of-band verification by someone else
(POST /claims/{id}/payee/{version}/verification) -> approval by a senior who is neither
(POST /claims/{id}/payee/{version}/approve), or a decline by such a senior
(POST /claims/{id}/payee/{version}/decline). The history is GET /claims/{id}/payee-changes.

The verification is simulated: the verifier records the channel on file they used and the
last four digits the claimant read back, which must match the version's account.
"""

from __future__ import annotations

from typing import Any

import httpx

from tests.support.api import Api
from tests.support.forms import new_payee


def last4(payee: dict[str, str]) -> str:
    digits = [ch for ch in payee["account_number"] if ch.isdigit()]
    return "".join(digits[-4:])


def wrong_last4(payee: dict[str, str]) -> str:
    return "".join(str((int(d) + 1) % 10) for d in last4(payee))


def request(
    api: Api, claim_id: str, payee: dict[str, str] | None = None, user: str = "adj_a"
) -> httpx.Response:
    return api.call(user, "POST", f"/claims/{claim_id}/payee", json=payee or new_payee())


def requested(
    api: Api, claim_id: str, payee: dict[str, str] | None = None, user: str = "adj_a"
) -> dict[str, Any]:
    response = request(api, claim_id, payee, user)
    assert response.status_code == 201, f"POST /claims/{{id}}/payee -> {response.status_code}"
    body: dict[str, Any] = response.json()
    assert body.get("status") == "pending_verification", (
        f"a requested change waits for verification (ADR-070); status={body.get('status')!r}"
    )
    return body


def verify(
    api: Api,
    claim_id: str,
    version: int,
    user: str = "adj_b",
    *,
    payee: dict[str, str] | None = None,
    channel: str = "phone_on_file",
    outcome: str = "confirmed",
    account_last4: str | None = None,
) -> httpx.Response:
    """The out-of-band check. With `confirmed` and no `account_last4`, the right digits
    are sent; an explicit value (even "") is sent as given."""
    body: dict[str, Any] = {"channel": channel, "outcome": outcome}
    if account_last4 is not None:
        body["account_last4"] = account_last4
    elif outcome == "confirmed":
        body["account_last4"] = last4(payee or new_payee())
    return verify_raw(api, claim_id, version, body, user)


def verify_raw(
    api: Api, claim_id: str, version: int, body: dict[str, Any], user: str = "adj_b"
) -> httpx.Response:
    return api.call(user, "POST", f"/claims/{claim_id}/payee/{version}/verification", json=body)


def approve(api: Api, claim_id: str, version: int, user: str = "senior") -> httpx.Response:
    return api.call(user, "POST", f"/claims/{claim_id}/payee/{version}/approve", json={})


def decline(api: Api, claim_id: str, version: int, user: str = "senior") -> httpx.Response:
    return api.call(user, "POST", f"/claims/{claim_id}/payee/{version}/decline", json={})


def history(api: Api, claim_id: str, user: str = "adj_a") -> list[dict[str, Any]]:
    response = api.call(user, "GET", f"/claims/{claim_id}/payee-changes")
    assert response.status_code == 200, (
        f"GET /claims/{{id}}/payee-changes -> {response.status_code}, expected 200 (ADR-070)"
    )
    result: list[dict[str, Any]] = response.json()
    return result


def version_status(api: Api, claim_id: str, version: int) -> str:
    [entry] = [e for e in history(api, claim_id) if e["payee_version"] == version]
    return str(entry["status"])


def payee_in_force(api: Api, claim_id: str) -> dict[str, Any]:
    response = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert response.status_code == 200, response.text
    payee: dict[str, Any] = response.json()["payee"]
    return payee
