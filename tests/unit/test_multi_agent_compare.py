"""The A/B comparison runner of ADR-001 (scripts/experiments/multi_agent_compare.py):
pricing, the cost cap and an offline run of both arms. No model is called."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.experiments import multi_agent_compare as mac


def test_rupees_use_the_luna_rates_and_the_rbi_rate() -> None:
    assert mac.rupees(1_000_000, 0, 0) == Decimal("9.270240")
    assert mac.rupees(0, 0, 1_000_000) == Decimal("46.351200")
    # Cached tokens are part of the input count and priced at the cached rate.
    assert mac.rupees(1_000_000, 1_000_000, 0) == Decimal("0.9270240")


def test_the_ledger_refuses_a_call_once_the_cap_is_spent(tmp_path: Path) -> None:
    ledger = mac.Ledger(tmp_path / "ledger.json", Decimal("1"), real=True)
    ledger.check()
    ledger.add(Decimal("1"))
    with pytest.raises(mac.CapReached):
        ledger.check()
    # The total is kept on disk, so the next run starts from it.
    again = mac.Ledger(tmp_path / "ledger.json", Decimal("1"), real=True)
    assert again.spent == Decimal("1")
    with pytest.raises(mac.CapReached):
        again.check()


def test_a_fake_run_charges_nothing(tmp_path: Path) -> None:
    ledger = mac.Ledger(tmp_path / "ledger.json", Decimal("0"), real=False)
    ledger.check()
    ledger.add(Decimal("5"))
    assert not (tmp_path / "ledger.json").exists()


def test_the_supervisor_sees_codes_and_counts_only() -> None:
    lines = mac.state_lines(
        {
            "extraction": {"status": "completed", "reason": None, "facts": 4, "pending": 1},
            "coverage": {"status": "held", "reason": "llm_unavailable", "results": {}},
        }
    )
    assert lines == [
        "- extraction: completed; 4 facts recorded, 1 waiting for review",
        "- coverage: held (llm_unavailable); conditions: none",
        "- fraud: not run",
    ]


@pytest.mark.parametrize("arm", ["A", "B"])
def test_an_offline_run_keeps_codes_and_never_rejects(arm: str, tmp_path: Path) -> None:
    summary = mac.run_batch(arm, 1, True, tmp_path, workers=1, limit=2)
    assert summary["claims"] == 2
    assert summary["scores"]["leaks"][0] == 0
    assert summary["scores"]["leaks"][1] > 0
    records = [
        json.loads(line)
        for line in (tmp_path / "fake" / f"{arm}-r1" / "claims.jsonl").read_text().splitlines()
    ]
    for record in records:
        assert record["recommendation"] in mac.RECOMMENDATIONS
        assert set(record["route"]) <= set(mac.SPECIALISTS)
    if arm == "B":
        assert all(r["calls_by_role"].get("supervisor", 0) >= 1 for r in records)
        assert all(r["recommendation_source"] == "model" for r in records)
    assert not (tmp_path / "ledger.json").exists()
