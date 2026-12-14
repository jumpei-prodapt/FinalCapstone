"""Simulation 2: OCR is out.

Three injections, each on a fresh app, by changing PATH for this process only (the app
finds Tesseract with shutil.which, app/intake/readers.py):
- `missing`: PATH holds no `tesseract` (not installed, or the binary went away);
- `crash`:   PATH holds a `tesseract` that exits 1 (a broken install, a bad language pack);
- `hang`:    PATH holds a `tesseract` that never answers, so the 60 s per-image timeout ends it.

For each: a claim is submitted (JSON form), then a scanned estimate (an image-only PDF,
so only OCR can read it) is uploaded to it. Recorded: what the upload answered and how
long it took, what the adjuster sees in the claim's document list and the document view,
what extraction and the recommendation then do, and whether the scan is read (a) when
Tesseract is back and nobody acts, (b) when the same upload is replayed with the same
Idempotency-Key, (c) when the same file is sent again with a new key.

Run: uv run python -m scripts.sim ocr [--skip-hang]
"""

from __future__ import annotations

import os
import stat
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from scripts.sim.env import Env, environment, leak_classes

FAKES = {
    "crash": "#!/bin/sh\nexit 1\n",
    "hang": "#!/bin/sh\nexec /bin/sleep 600\n",
}


def scan_bytes() -> bytes:
    from tests.support.documents import scanned_text_page
    from tests.support.forms import canary

    return scanned_text_page(
        [
            "REPAIR ESTIMATE",
            "Claim CL-30418",
            f"Vehicle {canary('vehicle.plate')}",
            "Rear bumper replace Rs 42000",
            "Boot lid repair Rs 18000",
            "Total Rs 60000",
        ]
    )


@contextmanager
def tesseract(mode: str) -> Iterator[None]:
    """PATH for this process: without Tesseract, with a broken one, or unchanged."""
    if mode == "ok":
        yield
        return
    saved = os.environ.get("PATH", "")
    with tempfile.TemporaryDirectory() as directory:
        if mode in FAKES:
            fake = Path(directory) / "tesseract"
            fake.write_text(FAKES[mode], encoding="utf-8")
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        os.environ["PATH"] = directory
        try:
            yield
        finally:
            os.environ["PATH"] = saved


def _view(api: Any, claim_id: str, document_id: str) -> dict[str, Any]:
    listed = [d for d in api.documents_of(claim_id) if d["document_id"] == document_id]
    one = api.document(document_id)
    return {
        "in_claim_list": len(listed) == 1,
        "list_ocr_status": listed[0]["ocr_status"] if listed else None,
        "ocr_status": one["ocr_status"],
        "page_count": one["page_count"],
        "warnings": [w.get("code") for w in one["warnings"]],
        "text_available": one["text"] is not None,
    }


def scenario(env: Env, mode: str) -> dict[str, Any]:
    from app import audit
    from tests.support import documents
    from tests.support.recommendation import recommend

    api: Any = env.api
    claim_id = api.submitted_claim_id()
    content = scan_bytes()
    key = "sim-ocr-scan-1"
    with tesseract(mode):
        started = time.perf_counter()
        first = api.upload("document", "scan.pdf", content, documents.PDF, claim_id, key=key)
        upload_seconds = round(time.perf_counter() - started, 2)
        body = first.json()
        document_id = body["document_id"]
        during = {
            "upload_http": first.status_code,
            "upload_seconds": upload_seconds,
            "upload_ocr_status": body["ocr_status"],
            "link": body["link"],
            "adjuster_sees": _view(api, claim_id, document_id),
        }
        extraction = api.extract(claim_id)
        rec = recommend(api, claim_id).json()
        during["extraction"] = {
            "http": extraction.status_code,
            "status": extraction.json().get("status"),
            "reason": extraction.json().get("reason"),
        }
        during["model_calls_with_scan_text"] = sum(
            1 for call in env.app.state.llm_transport.calls if "REPAIR" in call.content().upper()
        )
        during["recommendation"] = {
            "value": rec.get("recommendation"),
            "reason_codes": sorted({r["code"] for r in rec.get("reasons", [])}),
        }

    # Tesseract is back (the real one on PATH).
    recovery: dict[str, Any] = {"nobody_acts": _view(api, claim_id, document_id)}
    replay = api.upload("document", "scan.pdf", content, documents.PDF, claim_id, key=key)
    recovery["replay_same_key"] = {"http": replay.status_code} | _view(api, claim_id, document_id)
    started = time.perf_counter()
    resend = api.upload(
        "document", "scan.pdf", content, documents.PDF, claim_id, key="sim-ocr-scan-2"
    )
    recovery["resend_new_key"] = {
        "http": resend.status_code,
        "seconds": round(time.perf_counter() - started, 2),
        "same_document": resend.json().get("document_id") == document_id,
    } | _view(api, claim_id, document_id)
    recovery["documents_on_claim"] = len(api.documents_of(claim_id))
    recovery["reread_audit_rows"] = sum(
        1 for e in audit.events(env.app.state.db, claim_id) if e.action == "document.reread"
    )
    texts = list(env.logs.texts()) + list(api.responses)
    texts += [
        (f"audit:{e.id}", f"{e.action} {e.outcome} {e.reason} {e.target_id}")
        for e in audit.events(env.app.state.db, claim_id)
    ]
    return {
        "during_outage": during,
        "after_tesseract_is_back": recovery,
        "leaks": leak_classes(texts),
        "texts_scanned": len(texts),
    }


def unread_scan_on_a_clear_claim(env: Env) -> dict[str, Any]:
    """A claim whose checks are all clear gets one more scan while Tesseract is missing;
    the adjuster re-runs extraction, coverage and the fraud check. What is recommended?"""
    from tests.support import documents
    from tests.support.recommendation import prepared_claim, recommended

    api: Any = env.api
    prepared = prepared_claim(api, env.app, env.app.state.llm_transport)
    before = recommended(api, prepared.claim_id)
    with tesseract("missing"):
        scan = api.uploaded("document", "scan.pdf", scan_bytes(), documents.PDF, prepared.claim_id)
    after_upload = recommended(api, prepared.claim_id)
    reruns = [
        api.extract(prepared.claim_id).status_code,
        api.assess_coverage(prepared.claim_id).status_code,
        api.fraud_check(prepared.claim_id).status_code,
    ]
    after = recommended(api, prepared.claim_id)

    def brief(body: dict[str, Any]) -> dict[str, Any]:
        return {
            "value": body["recommendation"],
            "stages": body["stages"],
            "reason_codes": sorted({r["code"] for r in body["reasons"]}),
        }

    return {
        "before_scan": brief(before),
        "scan_ocr_status": scan["ocr_status"],
        "after_scan_upload": brief(after_upload),
        "rerun_http": reruns,
        "after_rerun": brief(after),
        "scan_still_unread": api.document(scan["document_id"])["text"] is None,
    }


def run(skip_hang: bool = False) -> dict[str, Any]:
    from app.intake import readers

    out: dict[str, Any] = {
        "tesseract_found": readers.tesseract_path() is not None,
        "ocr_timeout_seconds_per_image": readers.OCR_TIMEOUT_SECONDS,
        "ocr_budget_seconds_per_document": readers.OCR_DOCUMENT_BUDGET_SECONDS,
    }
    for mode in ("missing", "crash", "hang"):
        if mode == "hang" and skip_hang:
            continue
        with environment() as env:
            out[mode] = scenario(env, mode)
    with environment() as env:
        out["unread_scan_on_a_clear_claim"] = unread_scan_on_a_clear_claim(env)
    return out
