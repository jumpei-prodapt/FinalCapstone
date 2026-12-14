"""Failure simulation 3 (evidence/failure-sims.md): an intake burst on the synchronous
design. Runs scripts/sim/surge's burst in process (Starlette's TestClient, parallel threads,
no socket) at a size that suits the test suite; `make sim` runs 200 claims over HTTP.

Asserts: every claim id sent is stored once, every scan is stored once on its claim,
racing duplicates under one key are answered as replays, nothing is refused or lost, and
no clear value reaches a log line.
"""

from __future__ import annotations

import os

from scripts.sim import surge

CLAIMS = 30
CONCURRENCY = 6


def test_a_burst_loses_and_duplicates_nothing_and_leaks_nothing() -> None:
    result = surge.in_process(CLAIMS, CONCURRENCY, os.environ.get("TEST_DATABASE_URL"))

    claims = result["by_kind"]["claim"]
    scans = result["by_kind"]["scan"]
    pairs = result["duplicate_pairs_sent"]
    assert claims["statuses"] == {"201": CLAIMS, "200": pairs}, claims["statuses"]
    assert scans["statuses"] == {"201": result["scans_expected"]}, scans["statuses"]

    reconcile = result["reconcile"]
    assert reconcile["claim_ids_stored"] == CLAIMS
    assert reconcile["missing"] == [] and reconcile["unexpected"] == []
    assert reconcile["scans_stored"] == result["scans_expected"]
    assert reconcile["claims_missing_their_scan"] == []
    assert reconcile["claims_with_more_than_one_scan"] == []
    assert result["leaks"] == [], f"canary classes found: {result['leaks']}"
