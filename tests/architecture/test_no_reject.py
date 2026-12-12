"""Red line 2: the system never rejects a claim.

A payment request rejected by an approver is a different, allowed thing (PaymentStatus).
"""

import pytest
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

PDF_CLAIM_STATUSES = {
    "received",
    "pending_docs",
    "in_review",
    "investigation",
    "approved",
    "paid",
    "closed",
}
RECOMMENDATIONS = {"fast_track", "standard_review", "refer_to_investigation"}
REJECT_WORDS = ("reject", "deny", "denied", "declin", "repudiat", "refus")


def _has_reject_word(text: str) -> bool:
    return any(word in text.lower() for word in REJECT_WORDS)


@pytest.mark.req("NO-REJECT-ENUM")
def test_recommendation_has_only_the_three_outcomes() -> None:
    from app.domain import Recommendation

    assert {m.value for m in Recommendation} == RECOMMENDATIONS, (
        "Recommendation must be exactly fast_track | standard_review | refer_to_investigation. "
        "The system never rejects a claim; a human decides."
    )


@pytest.mark.req("NO-REJECT-ENUM")
def test_claim_status_matches_the_pdf_and_has_no_rejection() -> None:
    from app.domain import ClaimStatus

    assert {m.value for m in ClaimStatus} == PDF_CLAIM_STATUSES
    assert not any(_has_reject_word(m.name) or _has_reject_word(m.value) for m in ClaimStatus)


@pytest.mark.req("NO-REJECT-DB-SCHEMA")
def test_database_cannot_store_another_claim_status() -> None:
    from app.models import Claim

    column_type = Claim.__table__.c.status.type
    assert isinstance(column_type, SAEnum), "claims.status must be a database enum"
    assert set(column_type.enums) == PDF_CLAIM_STATUSES

    sqlite_ddl = str(CreateTable(Claim.__table__).compile(dialect=sqlite.dialect()))
    assert "CHECK" in sqlite_ddl, (
        "On SQLite the enum must be enforced by a CHECK constraint: "
        "use sqlalchemy.Enum(..., create_constraint=True)"
    )
    assert column_type.native_enum, "On PostgreSQL the status must be a native enum type"
    postgresql_ddl = str(CreateTable(Claim.__table__).compile(dialect=postgresql.dialect()))
    assert "status" in postgresql_ddl
