"""The demo's upload samples (ADR-175) carry the claim's own identity: the first canary of
each class, as the web form and every flow claim's documents do. No value is printed."""

from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfReader

from harness.eval_run import canary_values
from scripts.demo import upload_samples


def _text(path: Path) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def test_the_cl_60105_licence_names_the_claims_person_and_licence(tmp_path: Path) -> None:
    assert upload_samples.main(["--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["driving_licence.pdf"]
    text = _text(tmp_path / "driving_licence.pdf")
    canaries = canary_values()
    for data_class in ("personal.name", "personal.licence"):
        assert canaries[data_class] in text, data_class
    assert "CL-60105" in text


def test_cl_30418_gets_both_documents_it_lacks(tmp_path: Path) -> None:
    assert upload_samples.main(["--out", str(tmp_path), "--claim", "CL-30418"]) == 0
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["driving_licence.pdf", "policy_schedule.pdf"]
    schedule = _text(tmp_path / "policy_schedule.pdf")
    canaries = canary_values()
    for data_class in ("policy.number", "personal.name", "vehicle.plate"):
        assert canaries[data_class] in schedule, data_class


def test_the_samples_are_never_written_into_the_tracked_tree() -> None:
    with pytest.raises(SystemExit):
        upload_samples.main(["--out", str(upload_samples.ROOT / "docs" / "uploads")])
    assert not (upload_samples.ROOT / "docs" / "uploads").exists()
