"""Failure simulation 2 (evidence/failure-sims.md): OCR is out (Tesseract missing or
crashing). Runs scripts/sim/ocr_outage, the same code `make sim` runs, without the 60 s
hang. Needs the real Tesseract for the recovery step, as tests/integration/test_intake_ocr.py.

Asserts: the scan is kept (stored `pending` or `failed`, attached to its claim), its text
is not made up, nothing re-reads it on its own, a resend with a new key reads it, no
rejection, no payout, no clear value in logs, responses or audit rows.
"""

from __future__ import annotations

import os

import pytest

from app.domain import Recommendation
from app.intake import readers
from scripts.sim import ocr_outage
from scripts.sim.env import environment

RECOMMENDATIONS = {r.value for r in Recommendation}


@pytest.mark.parametrize(("mode", "status"), [("missing", "pending"), ("crash", "failed")])
def test_a_scan_sent_during_an_ocr_outage_is_kept_and_read_on_resend(
    mode: str, status: str
) -> None:
    assert readers.tesseract_path() is not None, "Tesseract is needed for the recovery step"
    with environment(os.environ.get("TEST_DATABASE_URL")) as env:
        result = ocr_outage.scenario(env, mode)

    during = result["during_outage"]
    assert (during["upload_http"], during["upload_ocr_status"], during["link"]) == (
        201,
        status,
        "attached",
    )
    assert during["adjuster_sees"]["ocr_status"] == status
    assert during["adjuster_sees"]["list_ocr_status"] == status
    assert not during["adjuster_sees"]["text_available"], "no text is made up"
    assert during["model_calls_with_scan_text"] == 0
    assert during["recommendation"]["value"] in RECOMMENDATIONS

    back = result["after_tesseract_is_back"]
    assert back["nobody_acts"]["ocr_status"] == status, "nothing re-reads it on its own"
    assert back["replay_same_key"]["ocr_status"] == status, "a replay returns the first result"
    assert back["resend_new_key"]["ocr_status"] == "done"
    assert back["resend_new_key"]["same_document"], "the resend fills in the stored document"
    assert back["documents_on_claim"] == 1, "no duplicate document"
    assert result["leaks"] == [], f"canary classes found: {result['leaks']}"


def test_an_unread_scan_never_leads_to_a_rejection_or_a_payout() -> None:
    assert readers.tesseract_path() is not None
    with environment(os.environ.get("TEST_DATABASE_URL")) as env:
        result = ocr_outage.unread_scan_on_a_clear_claim(env)
        from sqlalchemy import func, select

        from app.models import PaymentRequest

        with env.app.state.db.session() as session:
            payments = session.scalar(select(func.count()).select_from(PaymentRequest))

    assert result["scan_ocr_status"] == "pending"
    assert result["scan_still_unread"]
    assert result["after_rerun"]["value"] in RECOMMENDATIONS
    assert payments == 0
