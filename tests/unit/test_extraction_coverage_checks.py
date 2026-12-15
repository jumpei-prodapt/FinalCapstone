"""Small pure checks of the extraction, coverage and vector code (ADR-034, ADR-041, ADR-042)."""

from __future__ import annotations

import json
import math
import uuid

import pytest
from sqlalchemy.dialects import postgresql, sqlite

from app.coverage import passable_rationale, says_rejected
from app.extraction import REVIEW_THRESHOLD, usable_confidence
from app.privacy.scan import clear_value_findings, without_system_ids
from app.vectors import (
    EMBEDDING_DIMENSIONS,
    Embedding,
    chunks,
    cosine,
    truncate_at_whitespace,
)

TOKEN = "tok_plate_abcdefghij234567abcd"  # gitleaks:allow (synthetic token shape, no secret)


def test_the_review_threshold_is_the_owners_choice_inside_the_spec_range() -> None:
    assert REVIEW_THRESHOLD == 0.8  # ADR-041
    assert 0.6 <= REVIEW_THRESHOLD <= 0.9  # ADR-034


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(0.35, 0.35), (1, 1.0), (0, 0.0), (0.97, 0.97)],
)
def test_a_number_from_0_to_1_is_a_usable_confidence(raw: object, expected: float) -> None:
    assert usable_confidence(raw) == pytest.approx(expected)


@pytest.mark.parametrize(
    "raw", [None, "very high", "0.9", 1.7, -0.1, True, False, math.inf, math.nan, [0.9]]
)
def test_anything_else_is_not_a_confidence(raw: object) -> None:
    assert usable_confidence(raw) is None


def test_canonical_uuid4_record_ids_pass_the_gateway_check() -> None:
    """ADR-042: document ids are what the model cites as evidence."""
    for _ in range(200):
        document_id = str(uuid.uuid4())
        text = f'{{"evidence": {{"document_id": "{document_id}", "page": 1}}}}'
        assert clear_value_findings(text) == [], document_id
    assert clear_value_findings("00000000-0000-4000-8000-000000000000") == []


@pytest.mark.parametrize(
    "text",
    [
        "8E38A24F-ED36-41D7-AF76-30CDEB7C2731",  # upper case: not one of our ids
        "8e38a24f-ed36-11d7-af76-30cdeb7c2731",  # version 1, not 4
        "8e38a24f-ed36-41d7-cf76-30cdeb7c2731",  # wrong variant
        "OG-24-1234-12345678",  # an insurer's policy reference
        "x8e38a24f-ed36-41d7-af76-30cdeb7c2731",  # glued to other letters
        "8e38a24f-ed36-41d7-af76-30cdeb7c2731-9876543210",  # a longer reference
        # Only an id written exactly so counts; normalising the text does not make one.
        "\uff18e38a24f-ed36-41d7-af76-30cdeb7c2731",  # a full-width first digit
        "8e38a24f-ed36-41d7-af76-30cdeb7c\u200b2731",  # an invisible character inside
    ],
)
def test_other_reference_shapes_are_still_held(text: str) -> None:
    assert "policy.number" in clear_value_findings(text), text


def test_a_value_beside_a_record_id_is_still_seen() -> None:
    document_id = str(uuid.uuid4())
    assert "personal.pan" in clear_value_findings(f"{document_id} PAN ABCDE1234F")


def test_chunks_cut_at_whitespace_keep_tokens_whole_and_overlap() -> None:
    words = [f"word{i}" for i in range(400)] + [TOKEN] + [f"tail{i}" for i in range(400)]
    text = " ".join(words)
    pieces = chunks(text, max_chars=200)
    assert len(pieces) > 1
    assert all(len(piece) <= 200 for piece in pieces)
    assert any(TOKEN in piece.split() for piece in pieces), "the token is never cut"
    assert set(" ".join(pieces).split()) == set(words), "nothing is lost"
    assert pieces[0].split()[-1] in pieces[1].split(), "neighbours overlap"
    assert chunks("   ") == []
    assert chunks("x" * 1000, max_chars=200) == ["x" * 1000], "one long word stays whole"


def test_chunks_keep_the_line_breaks_the_tokeniser_saw() -> None:
    """Most recognisers stop at a line break; joining lines with spaces made words of two
    lines one phrase intake had not seen ("India Limitations" read as a
    name), and held every extraction with such a schedule (W108)."""
    page = "Geographical area: India\nLimitations as to use: any purpose other than hire"
    (piece,) = chunks(page)
    assert piece == "Geographical area: India ; Limitations as to use: any purpose other than hire"
    assert not clear_value_findings(piece)
    # Inside a JSON tool result too (the copilot's document_search).
    assert not clear_value_findings(json.dumps({"text": piece}))
    # A cued address and the next line (CL-30418's invoice scan, W114).
    address = "Address: tok_addr_cy44t5q5fdj5pxti4hlu\nDriving licence: tok_dl_aaaaaaaaaaaaaaaaaaaa"
    (piece,) = chunks(address)
    assert not clear_value_findings(piece)
    assert not clear_value_findings(json.dumps({"text": piece}))
    assert chunks("a  b\n\n  c d\ne", max_chars=7) == ["a b ; c", "b ; c d", "c d ; e"]
    lines = "\n".join(" ".join(f"w{i}x{j}" for j in range(7)) for i in range(60))
    pieces = chunks(lines, max_chars=120)
    assert len(pieces) > 1 and all(len(piece) <= 120 for piece in pieces)
    assert set(" ".join(pieces).replace(" ; ", " ").split()) == set(lines.split())
    assert pieces[0].split()[-1] in pieces[1].split(), "neighbours overlap"


def test_the_embedding_column_round_trips_on_both_dialects() -> None:
    column = Embedding(EMBEDDING_DIMENSIONS)
    vector = [i / EMBEDDING_DIMENSIONS for i in range(EMBEDDING_DIMENSIONS)]
    for dialect in (sqlite.dialect(), postgresql.dialect()):
        stored = column.process_bind_param(vector, dialect)
        back = column.process_result_value(stored, dialect)
        assert back == pytest.approx(vector, abs=1e-6)
    assert "vector(384)" in str(
        column.load_dialect_impl(postgresql.dialect()).compile(dialect=postgresql.dialect())
    )
    with pytest.raises(ValueError):
        column.process_bind_param([0.1] * 3, sqlite.dialect())
    with pytest.raises(ValueError):
        column.process_bind_param([math.nan] * EMBEDDING_DIMENSIONS, sqlite.dialect())


def test_cosine_orders_by_direction() -> None:
    assert cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0


@pytest.mark.parametrize(
    "text",
    [
        "Claim rejected.",
        "The insurer has denied this claim.",
        "We decline the claim.",
        "Repudiation is advised.",
        "The driver refused to show a licence.",
        "The insurer denies this claim.",
        "Claim denial is final.",
        "Claim re\u200bjected.",
        "CLAIM REJECTED",
    ],
)
def test_rejection_wording_is_not_passed_on(text: str) -> None:
    assert says_rejected(text)
    assert passable_rationale(text) is None


def test_clean_rationales_pass_and_tokens_do_not_spell_words() -> None:
    assert passable_rationale("  Rear-end collision reported.  ") == "Rear-end collision reported."
    assert passable_rationale("Seen in tok_name_rejectabcdefghij2345.") is not None
    assert passable_rationale(None) is None
    assert passable_rationale("") is None
    assert passable_rationale("x" * 1001) is None


def test_truncation_cuts_at_whitespace_so_a_token_stays_whole() -> None:
    text = "alpha " + TOKEN + " omega"
    for limit in range(len("alpha "), len("alpha " + TOKEN)):
        assert truncate_at_whitespace(text, limit) == "alpha", limit
    assert truncate_at_whitespace(text, len(text)) == text
    assert truncate_at_whitespace(TOKEN, 10) == ""


def test_only_an_id_written_exactly_so_beside_no_letter_is_blanked() -> None:
    document_id = "8e38a24f-ed36-41d7-af76-30cdeb7c2731"
    blank = " " * len(document_id)
    assert without_system_ids(f"see {document_id}.", f"see {document_id}.") == f"see {blank}."
    glued = "\u3042" + document_id  # a Japanese letter in front: not one of our ids
    assert without_system_ids(glued, glued) == glued
    # Present in the normalised view but not in the original text: not blanked.
    assert without_system_ids(document_id, "\uff18" + document_id[1:]) == document_id
