"""A thin client for the HTTP API that acts as named staff users and keeps every response.

The acceptance tests talk to the system through its API, the same way the workbench does,
so authorisation is exercised on every call. Kept responses feed the leak tests.
"""

from __future__ import annotations

import itertools
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from tests.support.forms import cl_30418_form, new_payee

# Authority limits are an assumption recorded in PLAN.md section 4 (the PDF gives none):
# adjuster Rs 2 lakh, senior adjuster Rs 5 lakh, claims manager Rs 25 lakh, above: committee.
STAFF = {
    "intake": "intake_agent",
    "adj_a": "adjuster",
    "adj_b": "adjuster",
    "senior": "senior_adjuster",
    "senior_b": "senior_adjuster",
    "manager": "claims_manager",
    "investigator": "investigator",
    "settlement": "settlement_service",
}

_keys = itertools.count(1)

# The synthetic policy wording (data generator v1): the insurer's text, no personal data.
WORDING_FILE = (
    Path(__file__).resolve().parents[1] / "fixtures/synthetic/policy/motor_package_2026_1.json"
)
# Market rates per repair item (data generator v1): the reference estimates are compared with.
REPAIR_RATES_FILE = (
    Path(__file__).resolve().parents[1] / "fixtures/synthetic/reference/market_rates.json"
)


def new_key(prefix: str) -> str:
    return f"{prefix}-{next(_keys)}"


class Api:
    def __init__(self, client: TestClient, tokens: dict[str, str]) -> None:
        self.client = client
        self.tokens = tokens
        self.responses: list[tuple[str, str]] = []

    def call(
        self,
        user: str | None,
        method: str,
        path: str,
        json: Any = None,
        idempotency_key: str | None = None,
    ) -> httpx.Response:
        headers: dict[str, str] = {}
        if user is not None:
            headers["Authorization"] = f"Bearer {self.tokens[user]}"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        response = self.client.request(method, path, json=json, headers=headers)
        self.responses.append((f"{method} {path} -> {response.status_code}", response.text))
        return response

    # --- business steps used by the tests ---

    def submit_claim(
        self, form: dict[str, Any] | None = None, key: str | None = None
    ) -> httpx.Response:
        return self.call(
            "intake",
            "POST",
            "/claims",
            json=form or cl_30418_form(),
            idempotency_key=key or new_key("claim"),
        )

    def submitted_claim_id(self, form: dict[str, Any] | None = None) -> str:
        response = self.submit_claim(form)
        assert response.status_code == 201, response.text
        return str(response.json()["claim_id"])

    def claim_ids(self, user: str = "adj_a") -> list[str]:
        """Every claim the system holds (GET /claims), sorted."""
        response = self.call(user, "GET", "/claims")
        assert response.status_code == 200, f"GET /claims -> {response.status_code}"
        return sorted(str(claim["claim_id"]) for claim in response.json())

    # --- intake of the other formats (docs/adr/ADR-027-intake-formats-and-linking.md) ---

    def upload(
        self,
        kind: str,
        filename: str,
        content: bytes,
        content_type: str,
        claim_id: str | None = None,
        user: str = "intake",
        key: str | None = None,
        with_key: bool = True,
    ) -> httpx.Response:
        """POST /intake/documents: one file as multipart/form-data, its kind stated by the
        sender (email, transcript, document or photo), optionally the claim it belongs to."""
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if with_key:
            headers["Idempotency-Key"] = key or new_key("doc")
        data = {"kind": kind}
        if claim_id is not None:
            data["claim_id"] = claim_id
        response = self.client.post(
            "/intake/documents",
            data=data,
            files={"file": (filename, content, content_type)},
            headers=headers,
        )
        self.responses.append((f"POST /intake/documents -> {response.status_code}", response.text))
        return response

    def uploaded(
        self,
        kind: str,
        filename: str,
        content: bytes,
        content_type: str,
        claim_id: str | None = None,
    ) -> dict[str, Any]:
        """Upload a new document; it must be stored (201)."""
        response = self.upload(kind, filename, content, content_type, claim_id=claim_id)
        assert response.status_code == 201, (
            f"POST /intake/documents ({kind}) -> {response.status_code}, expected 201"
        )
        result: dict[str, Any] = response.json()
        return result

    def document(self, document_id: str, user: str = "adj_a") -> dict[str, Any]:
        response = self.call(user, "GET", f"/documents/{document_id}")
        assert response.status_code == 200, f"GET /documents/{{id}} -> {response.status_code}"
        result: dict[str, Any] = response.json()
        return result

    def documents_of(self, claim_id: str, user: str = "adj_a") -> list[dict[str, Any]]:
        response = self.call(user, "GET", f"/claims/{claim_id}/documents")
        assert response.status_code == 200, (
            f"GET /claims/{claim_id}/documents -> {response.status_code}"
        )
        result: list[dict[str, Any]] = response.json()
        return result

    # --- extraction, coverage and search (docs/adr/ADR-034-extraction-coverage-api.md) ---

    def load_wording(self, path: Path = WORDING_FILE) -> dict[str, Any]:
        """POST /policy-wordings as the claims manager: the wording the claim is checked
        against, in the data generator's format."""
        response = self.call(
            "manager", "POST", "/policy-wordings", json=json.loads(path.read_text("utf-8"))
        )
        assert response.status_code == 201, f"POST /policy-wordings -> {response.status_code}"
        result: dict[str, Any] = response.json()
        return result

    def extract(self, claim_id: str, user: str = "adj_a") -> httpx.Response:
        """POST /claims/{id}/extraction: 200 completed or 202 held (the response object)."""
        return self.call(user, "POST", f"/claims/{claim_id}/extraction")

    def extracted(self, claim_id: str) -> dict[str, Any]:
        """Run extraction; it must complete."""
        response = self.extract(claim_id)
        assert response.status_code == 200, (
            f"POST /claims/{{id}}/extraction -> {response.status_code}, expected 200 completed"
        )
        result: dict[str, Any] = response.json()
        assert result.get("status") == "completed", result.get("status")
        return result

    def facts(self, claim_id: str, user: str = "adj_a") -> list[dict[str, Any]]:
        response = self.call(user, "GET", f"/claims/{claim_id}/facts")
        assert response.status_code == 200, f"GET /claims/{{id}}/facts -> {response.status_code}"
        result: list[dict[str, Any]] = response.json()
        return result

    def assess_coverage(self, claim_id: str, user: str = "adj_a") -> httpx.Response:
        """POST /claims/{id}/coverage: 200 completed or 202 held (the response object)."""
        return self.call(user, "POST", f"/claims/{claim_id}/coverage")

    def assessed(self, claim_id: str) -> dict[str, Any]:
        """Run the coverage check; it must complete."""
        response = self.assess_coverage(claim_id)
        assert response.status_code == 200, (
            f"POST /claims/{{id}}/coverage -> {response.status_code}, expected 200 completed"
        )
        result: dict[str, Any] = response.json()
        assert result.get("status") == "completed", result.get("status")
        return result

    def coverage(self, claim_id: str, user: str = "adj_a") -> httpx.Response:
        """GET /claims/{id}/coverage: the latest completed assessment, or 404."""
        return self.call(user, "GET", f"/claims/{claim_id}/coverage")

    def search(self, claim_id: str, query: str, user: str = "adj_a") -> httpx.Response:
        return self.call(user, "POST", f"/claims/{claim_id}/search", json={"query": query})

    # --- damage assessment from photos (docs/adr/ADR-047-image-redaction.md) ---

    def assess_damage(self, claim_id: str, user: str = "adj_a") -> httpx.Response:
        """POST /claims/{id}/damage: 200 completed or 202 held (the response object)."""
        return self.call(user, "POST", f"/claims/{claim_id}/damage")

    # --- fraud signals (docs/adr/ADR-049-fraud-signals.md) ---

    def load_repair_rates(self, path: Path = REPAIR_RATES_FILE) -> httpx.Response:
        """PUT /reference/repair-rates as the claims manager: the market rate per repair
        item that estimates are compared with, amounts as decimal strings."""
        rates = json.loads(path.read_text("utf-8"))
        body = {
            "version": "synthetic-2026-12",
            "rates": {item: f"{Decimal(amount):.2f}" for item, amount in rates.items()},
        }
        return self.call("manager", "PUT", "/reference/repair-rates", json=body)

    def submit_estimate(
        self, claim_id: str, estimate: dict[str, Any], user: str = "intake"
    ) -> httpx.Response:
        """POST /claims/{id}/estimates: a garage's itemised estimate, amounts as decimal
        strings (the data generator's estimate.json without its claim id)."""
        body = {
            "garage_id": estimate["garage_id"],
            "garage_name": estimate["garage_name"],
            "currency": estimate["currency"],
            "items": [
                {"item": line["item"], "amount": f"{Decimal(line['amount']):.2f}"}
                for line in estimate["items"]
            ],
            "total": f"{Decimal(estimate['total']):.2f}",
        }
        return self.call(
            user,
            "POST",
            f"/claims/{claim_id}/estimates",
            json=body,
            idempotency_key=new_key("estimate"),
        )

    def fraud_check(self, claim_id: str, user: str = "adj_a") -> httpx.Response:
        """POST /claims/{id}/fraud-check: run the LLM-free checks on the claim as it is now."""
        return self.call(user, "POST", f"/claims/{claim_id}/fraud-check")

    def fraud_signals(self, claim_id: str, user: str = "adj_a") -> list[dict[str, Any]]:
        """Run the fraud check; it must succeed. The signals, each {signal_id, code,
        linked_claims}."""
        response = self.fraud_check(claim_id, user)
        assert response.status_code == 200, (
            f"POST /claims/{{id}}/fraud-check -> {response.status_code}, expected 200"
        )
        body: dict[str, Any] = response.json()
        assert body.get("claim_id") == claim_id
        signals: list[dict[str, Any]] = body["signals"]
        return signals

    def open_investigation_for(
        self, claim_id: str, reason_code: str, signal_id: str | None = None
    ) -> httpx.Response:
        """POST /claims/{id}/investigations as the investigator, citing a signal or not."""
        body: dict[str, Any] = {"reason_code": reason_code}
        if signal_id is not None:
            body["signal_id"] = signal_id
        return self.call("investigator", "POST", f"/claims/{claim_id}/investigations", json=body)

    def propose(
        self,
        claim_id: str,
        amount: str,
        user: str = "adj_a",
        key: str | None = None,
        excess_reason_code: str | None = None,
    ) -> httpx.Response:
        """POST /claims/{id}/payments. `excess_reason_code` is sent only when given: it is
        required above the claim's reserve (ADR-063)."""
        body = {
            "amount": amount,
            "reason": "Garage estimate plus supplementary invoice for hidden damage",
            "policy_clause": "OD-2.1",
        }
        if excess_reason_code is not None:
            body["excess_reason_code"] = excess_reason_code
        return self.call(
            user,
            "POST",
            f"/claims/{claim_id}/payments",
            json=body,
            idempotency_key=key or new_key("pay"),
        )

    def approve(self, payment_id: str, user: str) -> httpx.Response:
        return self.call(user, "POST", f"/payments/{payment_id}/approve", json={"note": "checked"})

    def execute(self, payment_id: str) -> httpx.Response:
        return self.call("settlement", "POST", f"/payments/{payment_id}/execute")

    def payment(self, payment_id: str, user: str = "manager") -> dict[str, Any]:
        response = self.call(user, "GET", f"/payments/{payment_id}")
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        return result

    def payments_of(self, claim_id: str, user: str = "manager") -> list[dict[str, Any]]:
        response = self.call(user, "GET", f"/claims/{claim_id}/payments")
        assert response.status_code == 200, response.text
        result: list[dict[str, Any]] = response.json()
        return result

    def open_investigation(self, claim_id: str) -> httpx.Response:
        return self.call(
            "investigator",
            "POST",
            f"/claims/{claim_id}/investigations",
            json={"reason_code": "photo_reuse"},
        )

    def change_payee(self, claim_id: str, user: str = "adj_a") -> httpx.Response:
        return self.call(user, "POST", f"/claims/{claim_id}/payee", json=new_payee())

    def approved_payment(self, amount: str = "420000.00") -> tuple[str, str]:
        """CL-30418 with a payout proposed by adj_a and approved by a senior adjuster."""
        claim_id = self.submitted_claim_id()
        proposed = self.propose(claim_id, amount)
        assert proposed.status_code == 201, proposed.text
        payment_id = str(proposed.json()["payment_id"])
        approved = self.approve(payment_id, "senior")
        assert approved.status_code == 200, approved.text
        return claim_id, payment_id


def money(value: Any) -> Decimal:
    return Decimal(str(value))
