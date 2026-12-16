"""The synthetic fraud scenarios loaded through the API (ADR-049).

The data generator v1 made ten claims (tests/fixtures/synthetic/claims): three fraud
scenarios and normal claims that look like them on the surface. Each is filed as intake
would see it: the web form, its photos and the garage's itemised estimate. The ground
truth (labels/gt_fraud.json) is read here only to say what a test expects; the system
must never see it (ADR-024).

Every fixture claim shares the canary claimant, policy, phone and bank account (data
generator v1's limit): one holder's own claims. A check that flagged any shared account
or phone would flag every claim; the normal cases catch that. The shared-value rule
(ADR-145) links only other people's claims, built here by another_persons_form.
"""

from __future__ import annotations

import json
from typing import Any

from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.images import FIXTURES, photo, photos_of

CLAIMS = sorted(path.name for path in (FIXTURES / "claims").iterdir() if path.is_dir())
GROUND_TRUTH: dict[str, dict[str, Any]] = json.loads(
    (FIXTURES / "labels/gt_fraud.json").read_text("utf-8")
)
# The signal code each scenario of the ground truth is expected to raise.
SCENARIO_CODE = {
    "photo_reuse": "photo_reuse",
    "inflated_estimate": "inflated_estimate",
    "payee_change_before_settlement": "payee_change_before_settlement",
}
# ADR-145: an account or phone shared with other people's claims. No fixture raises them.
SHARED_CODES = frozenset({"shared_bank_account", "shared_phone"})
SIGNAL_CODES = frozenset(SCENARIO_CODE.values()) | SHARED_CODES
# Other claimants for the shared-value cases: a name and a licence of their own (synthetic,
# not canaries: the values these tests share are the canary account and phone).
OTHER_PEOPLE = (
    ("Arjun Menon", "KA01 20150004417"),
    ("Kavya Raman", "TN10 20170008812"),
    ("Rohit Bansal", "DL05 20160003390"),
    ("Neha Kulkarni", "MH12 20180006271"),
)


def fixture(claim: str, name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "claims" / claim / name).read_text("utf-8"))
    return data


def another_persons_form(
    n: int, *, account: str | None = None, phone: str | None = None
) -> dict[str, Any]:
    """CL-30418's incident filed by someone else (n from 1) on their own policy (the n-th
    wording-set policy canary), with a name and licence of their own. Their account and
    phone are their own unless one is given, to share it."""
    name, licence = OTHER_PEOPLE[n - 1]
    form = cl_30418_form(claim_id=f"CL-{40000 + n}", policy_number=canary("policy.number", n))
    form["claimant"] = {
        **form["claimant"],
        "name": name,
        "licence_number": licence,
        "phone": phone or f"+91 70000 {n:05d}",
    }
    form["payee"] = {
        "account_holder": name,
        "account_number": account or f"9100{n:08d}",
        "ifsc": "SBIN0004417",
    }
    return form


def file_claim(api: Api, claim: str) -> str:
    """File one fixture claim: the form, then its photos and its estimate on the claim the
    form landed on. A resubmitted form (CL-30431 repeats CL-30418) lands on the existing
    claim, so its photos and estimate join that claim. Returns the system's claim id."""
    response = api.submit_claim(fixture(claim, "form.json"))
    assert response.status_code in (200, 201), f"POST /claims ({claim}) -> {response.status_code}"
    claim_id = str(response.json()["claim_id"])
    for name in photos_of(claim):
        uploaded = api.upload("photo", name, photo(claim, name), documents.JPEG, claim_id)
        assert uploaded.status_code in (200, 201), f"photo {claim}/{name} -> {uploaded.status_code}"
    estimate = api.submit_estimate(claim_id, fixture(claim, "estimate.json"))
    assert estimate.status_code in (200, 201), (
        f"POST /claims/{{id}}/estimates ({claim}) -> {estimate.status_code}"
    )
    return claim_id


def file_all(api: Api) -> dict[str, str]:
    """Market rates, then every fixture claim in claim-number order (the order they were
    reported in the scenario). Fixture claim -> system claim id."""
    rates = api.load_repair_rates()
    assert rates.status_code in (200, 201), f"PUT /reference/repair-rates -> {rates.status_code}"
    return {claim: file_claim(api, claim) for claim in CLAIMS}


def codes(signals: list[dict[str, Any]]) -> set[str]:
    return {str(signal["code"]) for signal in signals}


def well_formed(signal: dict[str, Any]) -> None:
    """A signal is a candidate with a reason, never a verdict: an id, a code from the
    fixed list and the claims it connects to. No score, no 'fraud' finding."""
    assert isinstance(signal["signal_id"], str) and signal["signal_id"]
    assert signal["code"] in SIGNAL_CODES, signal["code"]
    assert isinstance(signal["linked_claims"], list)
    for word in ("verdict", "is_fraud", "fraud_score", "decision"):
        assert word not in signal, f"a signal carries no {word}"
