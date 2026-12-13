"""A medical report is never read by extraction (ADR-072), so it does not make extraction
stale; coverage and the fraud check still count it as a new document (ADR-060)."""

from __future__ import annotations

from fastapi import FastAPI

from tests.support import access
from tests.support.api import Api
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim, recommended


def test_a_medical_report_does_not_make_extraction_stale(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    access.medical_report_on(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert body["stages"] == {
        "extraction": "completed",
        "coverage": "stale",
        "damage": "completed",
        "fraud": "stale",
    }
