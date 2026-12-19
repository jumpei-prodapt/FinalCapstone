"""The demo seed and the fast-track guards (ADR-154): the guards must not change a demo
story by accident. On a fresh seed (no model key), the recommendation of every seeded
claim is computed and its reasons are compared with what the guards would add.

- Q1's claim CL-30418 has a scanned document (`scan.pdf`); it is read (`done`), so Q1
  carries no `document_unread` (docs/demo-script.md Q1: `standard_review` for the stages
  not run without the key).
- The injury claim CL-29915 (Q4, Q6) has a medical report scan that reads only in part,
  so it carries `document_unread`; Q4 and Q6 show no recommendation, so their story does
  not change.
- The identity check (ADR-154, W211) flags no seeded claim: the seed loads the holder of
  the policy every demo claim is filed on.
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
from scripts.demo.seed import INJURY_CLAIM
from tests.integration.demo_state import DemoTemplate, copy_demo_state
from tests.support.llm import FakeEmbedder


@pytest.fixture(scope="module")
def seeded(
    demo_template: DemoTemplate, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, dict[str, str]]:
    """A copy of the session's default seed (a fresh seed, no model key)."""
    copy = copy_demo_state(
        demo_template.directory, tmp_path_factory.mktemp("demo-seed-guards") / "demo"
    )
    return copy, dict(demo_template.filed)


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
            scans = select(Document.claim_id, Document.ocr_status).where(
                Document.source_format == "scan"
            )
            result["_scans"] = {"rows": [(str(c), str(s)) for c, s in session.execute(scans)]}
    app.state.db.engine.dispose()
    yield result


def _codes(body: dict[str, Any]) -> set[str]:
    return {reason["code"] for reason in body["reasons"]}


def test_q1_scan_is_read_and_q1_carries_no_unread_document(
    seeded: tuple[Path, dict[str, str]], recommendations: dict[str, dict[str, Any]]
) -> None:
    _, filed = seeded
    q1 = filed["CL-30418"]
    scans = [status for claim, status in recommendations["_scans"]["rows"] if claim == q1]
    assert scans == ["done"], scans
    body = recommendations[q1]
    assert body["recommendation"] == "standard_review"
    # The seed's recorded stages leave coverage unclear (schedule and licence missing,
    # ADR-179) and fraud not yet checked: still no unread document.
    assert _codes(body) == {"coverage_unclear", "stage_not_checked"}, body["reasons"]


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


def test_no_seeded_claim_is_held_back_by_the_identity_check(
    recommendations: dict[str, dict[str, Any]],
) -> None:
    """Every demo claim is filed on the first fixture policy by its holder, whose phone and
    account the seed loads on the schedule (ADR-154): the check adds nothing to the demo."""
    flagged = sorted(
        claim_id
        for claim_id, body in recommendations.items()
        if not claim_id.startswith("_") and "claimant_identity_unverified" in _codes(body)
    )
    assert flagged == [], flagged
