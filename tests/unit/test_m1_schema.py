"""M1 data model, static checks: no rejection value, ground truth isolated (ADR-024)."""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app import domain
from app.models import Base, EvalBase

ROOT = Path(__file__).resolve().parents[2]
REJECT_WORDS = ("reject", "deny", "denied", "declin", "repudiat", "refus")
EVAL_TABLES = set(EvalBase.metadata.tables)


def test_new_enums_have_no_rejection_value() -> None:
    for enum_cls in (
        domain.SourceFormat,
        domain.DocumentKind,
        domain.OcrStatus,
        domain.ReviewStatus,
        domain.ClauseKind,
        domain.CoverageOutcome,
    ):
        for member in enum_cls:
            text = f"{member.name} {member.value}".lower()
            assert not any(word in text for word in REJECT_WORDS), (enum_cls, member)


def test_coverage_outcome_is_the_pdf_vocabulary() -> None:
    assert {m.value for m in domain.CoverageOutcome} == {"met", "not_met", "unclear"}


def test_no_table_stores_a_claim_level_verdict() -> None:
    # Coverage is per condition; there is no column that decides the claim.
    for table in Base.metadata.tables.values():
        for column in table.columns:
            assert not any(word in column.name for word in REJECT_WORDS), (table.name, column.name)


def test_ground_truth_is_not_in_the_business_metadata() -> None:
    assert EVAL_TABLES == {"eval_claim_labels"}
    assert not EVAL_TABLES & set(Base.metadata.tables)
    for table in Base.metadata.tables.values():
        assert not any(c.name.startswith("gt_") for c in table.columns), table.name


def test_no_foreign_key_crosses_between_business_and_ground_truth() -> None:
    for table in Base.metadata.tables.values():
        for fk in table.foreign_keys:
            assert fk.column.table.name not in EVAL_TABLES, (table.name, fk.target_fullname)
    for table in EvalBase.metadata.tables.values():
        assert not table.foreign_keys, table.name


def test_the_app_schema_does_not_create_ground_truth_tables() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    assert not EVAL_TABLES & set(inspect(engine).get_table_names())
    EvalBase.metadata.create_all(engine)  # only evaluation tooling does this
    assert EVAL_TABLES <= set(inspect(engine).get_table_names())


def test_no_app_module_names_the_ground_truth() -> None:
    pattern = re.compile(r"EvalBase|EvalClaimLabel|eval_claim_labels|gt_fraud|gt_coverage")
    offenders = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "app").rglob("*.py")
        if path.name != "models.py" or path.parent != ROOT / "app"
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == [], (
        "Ground-truth labels are for evaluation only (ADR-024): no app module may read them"
    )
