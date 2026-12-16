"""The demo seed and the fast-track guards (ADR-154): the guards must not change a demo
story by accident. On a fresh seed (no model key), the recommendation of every seeded
claim is computed and its reasons are compared with what the guards would add.

- Q1's claim CL-30418 has a scanned document (`scan.pdf`); it is read (`done`), so Q1
  carries no `document_unread` (docs/demo-script.md Q1: `standard_review` for the stages
  not run without the key).
- The injury claim CL-29915 (Q4, Q6) has a medical report scan that reads only in part,
  so it carries `document_unread`; Q4 and Q6 show no recommendation, so their story does
  not change.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Document
from scripts.demo import walk
from scripts.demo.seed import INJURY_CLAIM, seed
from tests.support.llm import FakeEmbedder


@pytest.fixture(scope="module")
def seeded(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, str]]:
    directory = tmp_path_factory.mktemp("demo-seed-guards")
    return directory, seed(directory)


@pytest.fixture(scope="module")
def recommendations(
    seeded: tuple[Path, dict[str, str]],
) -> Iterator[dict[str, dict[str, Any]]]:
    directory, filed = seeded
    app = walk.in_process_app(directory)
    app.state.embedder = FakeEmbedder()
    tokens = walk.read_tokens(directory)
    headers = {"Authorization": f"Bearer {tokens['adjuster_a']}"}
    result: dict[str, dict[str, Any]] = {}
    with TestClient(app, raise_server_exceptions=False) as http:
        for claim_id in sorted(set(filed.values())):
            response = http.post(f"/claims/{claim_id}/recommendation", headers=headers)
            assert response.status_code == 200, (claim_id, response.status_code)
            result[claim_id] = response.json()
        with app.state.db.session() as session:
            result["_scans"] = {
                "statuses": {
                    str(document_id): (str(claim_id), str(status))
                    for document_id, claim_id, status in session.execute(
                        select(Document.document_id, Document.claim_id, Document.ocr_status)
                        .where(Document.source_format == "scan")
                    )
                }
            }
    app.state.db.engine.dispose()
    yield result


def _codes(body: dict[str, Any]) -> set[str]:
    return {reason["code"] for reason in body["reasons"]}


def test_q1_scan_is_read_and_q1_carries_no_unread_document(
    seeded: tuple[Path, dict[str, str]], recommendations: dict[str, dict[str, Any]]
) -> None:
    _, filed = seeded
    q1 = filed["CL-30418"]
    scans = [s for c, s in recommendations["_scans"]["statuses"].values() if c == q1]
    assert scans == ["done"], scans
    body = recommendations[q1]
    assert body["recommendation"] == "standard_review"
    assert _codes(body) == {"stage_not_checked"}, body["reasons"]


def test_only_the_injury_claim_carries_an_unread_document(
    seeded: tuple[Path, dict[str, str]], recommendations: dict[str, dict[str, Any]]
) -> None:
    _, filed = seeded
    unread = sorted(
        claim_id
        for claim_id, body in recommendations.items()
        if not claim_id.startswith("_") and "document_unread" in _codes(body)
    )
    assert unread == [filed[INJURY_CLAIM]], unread
