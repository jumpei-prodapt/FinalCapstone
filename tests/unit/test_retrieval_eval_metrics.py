"""The retrieval evaluation's metric, BM25 and fusion code, checked by hand (ADR-170)."""

from __future__ import annotations

import math

import pytest

from scripts.retrieval_eval import metrics as m
from scripts.retrieval_eval.queries import Query, normalise, page_matches
from scripts.retrieval_eval.rank import BM25, order, rrf, terms


def test_dedupe_and_units_in_top_keep_first_appearance() -> None:
    chunks = ["a", "a", "b", "c", "b", "d"]
    assert m.dedupe(chunks) == ["a", "b", "c", "d"]
    # The copilot sees k chunks; two chunks of one document are one unit.
    assert m.units_in_top(chunks, 2) == ["a"]
    assert m.units_in_top(chunks, 4) == ["a", "b", "c"]


def test_recall_is_capped_at_k() -> None:
    ranked = ["x", "a", "y", "b"]
    assert m.recall_at_k(ranked, {"a", "b"}, 1) == 0.0
    assert m.recall_at_k(ranked, {"a", "b"}, 2) == 0.5
    assert m.recall_at_k(ranked, {"a", "b"}, 4) == 1.0
    # Three relevant, k = 2: both slots relevant is full recall at 2.
    assert m.recall_at_k(["a", "b", "x"], {"a", "b", "c"}, 2) == 1.0


def test_recall_needs_a_relevant_unit() -> None:
    with pytest.raises(ValueError):
        m.recall_at_k(["a"], set(), 1)
    with pytest.raises(ValueError):
        m.ndcg_at_k(["a"], set(), 1)


def test_reciprocal_rank() -> None:
    assert m.reciprocal_rank(["x", "y", "a"], {"a"}) == pytest.approx(1 / 3)
    assert m.reciprocal_rank(["a"], {"a"}) == 1.0
    assert m.reciprocal_rank(["x"], {"a"}) == 0.0


def test_ndcg_by_hand() -> None:
    # Relevant at positions 2 and 3, two relevant: DCG = 1/log2(3) + 1/log2(4).
    dcg = 1 / math.log2(3) + 1 / math.log2(4)
    ideal = 1 / math.log2(2) + 1 / math.log2(3)
    assert m.ndcg_at_k(["x", "a", "b"], {"a", "b"}, 5) == pytest.approx(dcg / ideal)
    assert m.ndcg_at_k(["a", "b", "x"], {"a", "b"}, 5) == pytest.approx(1.0)
    assert m.ndcg_at_k(["x", "y"], {"a"}, 2) == 0.0


def test_evaluate_works_on_chunk_rankings() -> None:
    # Chunks of documents d1, d1, d2, d3; d2 relevant.
    result = m.evaluate(["d1", "d1", "d2", "d3"], {"d2"}, ks=(1, 3, 5))
    assert result["recall@1"] == 0.0
    assert result["recall@3"] == 1.0  # the 3rd chunk is d2
    assert result["mrr"] == pytest.approx(1 / 2)  # d2 is the 2nd document
    assert result["ndcg@5"] == pytest.approx(1 / math.log2(3))


def test_percentile_and_mean() -> None:
    assert m.percentile([], 50) == 0.0
    assert m.percentile([4.0], 95) == 4.0
    assert m.percentile([1.0, 2.0, 3.0, 4.0], 50) == pytest.approx(2.5)
    assert m.percentile([1.0, 2.0, 3.0, 4.0], 100) == 4.0
    assert m.mean([]) == 0.0
    assert m.mean([1.0, 3.0]) == 2.0


def test_terms_keep_privacy_tokens_whole() -> None:
    assert terms("Policy tok_policy_ab12, FIR 4112/2026") == [
        "policy",
        "tok_policy_ab12",
        "fir",
        "4112",
        "2026",
    ]


def test_bm25_ranks_the_matching_document_first() -> None:
    docs = [
        "repair estimate total incl GST Rs 180,000",
        "first information report FIR number police station",
        "policy schedule period of insurance add-ons",
    ]
    index = BM25(docs)
    scores = index.scores("FIR police station")
    assert max(range(3), key=lambda i: scores[i]) == 1
    assert scores[0] == 0.0 and scores[2] == 0.0
    # Scoring a subset returns scores in the subset's order.
    assert index.scores("FIR police station", among=[2, 1]) == [scores[2], scores[1]]


def test_bm25_idf_is_never_negative() -> None:
    index = BM25(["claim"] * 5)
    assert all(score > 0 for score in index.scores("claim"))


def test_order_is_stable_on_ties() -> None:
    assert order([0.0, 1.0, 0.0], [7, 8, 9]) == [8, 7, 9]


def test_rrf_by_hand() -> None:
    # a: 1/61 + 1/62; b: 1/62 + 1/61; c: 1/63 only in the first.
    fused = rrf([["a", "b", "c"], ["b", "a"]])  # type: ignore[list-item]
    assert fused[:2] == ["a", "b"]  # equal scores keep first-seen order
    assert fused[2] == "c"
    assert rrf([[3, 1, 2], [1, 3, 2]])[0] in (1, 3)
    assert rrf([[1], [2, 1]]) == [1, 2]


def test_page_labels() -> None:
    query = Query("idv", "q", ("schedule",), "declared value")
    assert page_matches(query, "schedule", "Insured declared value (IDV): INR 650,000")
    assert not page_matches(query, "schedule", "Period of insurance: ...")
    assert not page_matches(query, "estimate", "declared value")
    no_anchor = Query("police", "q", ("police_report",))
    assert page_matches(no_anchor, "police_report", "anything")


def test_incident_lookup_matches_across_the_chunk_line_marker() -> None:
    query = Query(
        "incident_lookup", "Rear-end collision at a signal;  rear bumper damaged.", ("email",)
    )
    assert page_matches(
        query, "email", "Hello ; rear-end collision at a signal; rear bumper damaged."
    )
    assert not page_matches(
        query, "transcript", "rear-end collision at a signal; rear bumper damaged."
    )
    assert normalise("A ;  b\nc") == "a b c"
