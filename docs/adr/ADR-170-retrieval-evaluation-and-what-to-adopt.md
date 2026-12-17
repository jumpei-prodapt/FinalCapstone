---
id: ADR-170
title: "Retrieval is measured offline (Recall@K, MRR, nDCG) and compared with hybrid search, two re-rankers, nine chunk settings and three Top-K values; adopt none of them before the presentation; measure on longer, adjuster-labelled claims first, and any adoption needs its own ADR"
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-17
sources:
  - "command: uv run python -m scripts.retrieval_eval --model-cache data/models/fastembed --sweep (run 2026-12-17 16:36-17:02 IST, app main c90f00a; output evidence/retrieval-eval/results.json and tables.md)"
  - evidence/retrieval-eval.md (E35)
  - app/search.py (TOP_K = 5, claim-scoped, cosine), app/vectors.py (CHUNK_CHARS 800, CHUNK_OVERLAP_WORDS 12)
  - docs/adr/ADR-004-local-ocr-and-embeddings.md (local bge-small-en-v1.5, pgvector)
  - "command: curl -s https://huggingface.co/api/models/BAAI/bge-reranker-base (cardData.license mit, sha 2cfc18c9415c; checked 2026-12-17)"
  - "command: curl -s https://huggingface.co/api/models/cross-encoder/ms-marco-MiniLM-L6-v2 (cardData.license apache-2.0; checked 2026-12-17); Xenova/ms-marco-MiniLM-L-6-v2 is its ONNX copy (sha a09144355ade, no licence field)"
  - "command: du -sh of the fastembed cache after download: bge-reranker-base 1.1G, ms-marco-MiniLM-L-6-v2 103M (2026-12-17)"
  - "command: python -c 'from fastembed.rerank.cross_encoder import TextCrossEncoder; print(TextCrossEncoder.list_supported_models())' (fastembed 0.9.1, 2026-12-17)"
  - Cormack, Clarke and Buettcher, Reciprocal rank fusion outperforms Condorcet and individual rank learning methods, SIGIR 2009 (k = 60)
revisit_when: Claims with more chunks than TOP_K are measured (the near-real sample or real claims, W350), or a wrong copilot answer or abstention is traced to search ranking
approved_in: "Owner in chat in the retrieval-eval session on 2026-12-17: first 「推奨案で承認 (Recommended)」 (option 1 now); then, on the corrected wording (eight points: the pooled gain is the net of three queries, 93.75 against 95.0 without the verbatim queries, per-claim Recall@5 100% by construction and R@1 lower for hybrid and bge, n = 20 with no test, kind-discrimination labels, no recorded minimum, re-ranker p95, W331 inclusion only, adoption only after measuring longer adjuster-labelled claims and through its own red_line_control ADR), 「この修正で承認」"
---

## Context

A senior engineer's review found four retrieval gaps: no retrieval evaluation, no hybrid
search, no re-ranking and no chunk-size or Top-K experiment. The copilot's
`document_search` ranks one claim's tokenised chunks by cosine similarity of local
bge-small vectors and returns the top 5 (`app/search.py`). Coverage does not retrieve: it
reads the schedule's wording. So retrieval decides only which pages the copilot reads
and cites. The owner asked for the measurement and the comparison now, offline and at no
cost, and for the app's retrieval to stay as it is until after the presentation.

The measurement (E35, `scripts/retrieval_eval/`) runs the app's own intake, chunker,
embedder and gateway on the 53 eval claims, with 16 query templates and one incident query
per claim, labelled by agents. Two settings: per claim (the app) and pooled across claims
(a stress test). At today's settings:

| | per claim R@1 / R@5 / MRR (388 pairs) | pooled R@5 / MRR (n = 20) | latency p50 / p95 (pooled) |
|---|---|---|---:|
| vector (today) | 99.7 / 100.0 / 99.9 | 89.0 / 88.5 | 18 / 56 ms |
| BM25 | 91.5 / 100.0 / 95.7 | 72.0 / 71.8 | 0.6 / 3 ms |
| hybrid (RRF) | 99.2 / 100.0 / 99.6 | 94.0 / 92.2 | 19 / 57 ms |
| hybrid + MiniLM re-rank | 99.7 / 100.0 / 99.9 | 99.0 / 100.0 | 1.5 / 2.4 s |
| hybrid + bge-reranker-base | 99.0 / 100.0 / 99.5 | 99.0 / 97.5 | 10.4 / 15.1 s |

Limits of these numbers:

- **Per claim, Recall@5 is 100% by construction.** No eval claim has more than 5 chunks
  (median 3; the minimum was not recorded), and Top-5 returns them all (W350). The setting
  cannot separate rankers on Recall@5; only the order inside the five differs, where
  hybrid (R@1 99.2) and bge-reranker-base (99.0) are slightly worse than vector (99.7).
  The 388 pairs are 17 query templates over 53 claims, so they are not independent.
- **Pooled, n = 20, with no confidence interval and no paired significance test.** One
  query moves Recall@5 by 5 points. Hybrid's +5 points is the net of three moves:
  `incident_lookup` 70 → 90 over 4 queries, `licence_class` 0 → 40, and `workshop`
  100 → 80, a regression. The 4 incident queries are verbatim text of their target page,
  which favours BM25; without them (16 queries) Recall@5 is vector 93.75 against hybrid
  95.0. The +5 points also equals what vector alone gains when the overlap goes from 12
  to 40 words: within noise (W351).
- **Pooled labels test kind discrimination.** A pooled query's relevant set is every
  document of the right kind in any claim (`run.py` `make_tasks`): it measures whether
  search tells an estimate from a schedule among 133 chunks, not how it ranks inside one
  long claim.
- Chunk size (400, 800, 1,200 characters) and overlap (0, 12, 40 words) change no
  per-claim Recall@5; pooled, the best settings gain one query. K = 3, 5 and 10 all reach
  100% per claim.

## Options

1. **Keep today's retrieval (vector, 800/12, Top-5) and keep the measurement
   (recommended for now).**
   Costs nothing and risks nothing before the presentation. Buys a re-runnable harness, a
   metric definition and a baseline to compare against. Leaves the pooled gap (89% R@5)
   open, but the app never searches pooled.
2. **Hybrid: BM25 next to the vectors, fused by RRF.**
   Pooled +5 points R@5 and +3.7 MRR on n = 20 (the net of three queries; +1.25 points
   on the 16 non-verbatim queries), per claim R@1 99.7 → 99.2, under 1 ms extra. No new
   model, and BM25 reads the same tokenised chunks. But a keyword index (a tsvector with a
   GIN index, or an in-app BM25 index) is a new derived store of chunk text that the leak
   tests do not scan today, so adopting it touches red line 1. Costs a keyword index (PostgreSQL full-text search on `text_tokenised`,
   whose `ts_rank` is not BM25 and was not measured, or an in-app index), a second code path
   in `app/search.py`, and tests on both databases. Hybrid's gain comes from queries that
   repeat a document's own words (the incident descriptions); BM25 alone misses paraphrases.
3. **A cross-encoder re-ranker on the first 20.**
   Pooled R@5 99% and a relevant document first on 20 of 20 (MiniLM) or 19 of 20
   (bge-reranker-base); per claim R@1 99.7 with MiniLM and 99.0 with bge-reranker-base.
   Costs, on a laptop CPU shared with other work, p50 / p95 of 0.14 / 0.40 s (per claim)
   and 1.5 / 2.4 s (pooled) a question with MiniLM, and 0.76 / 2.2 s and 10.4 / 15.1 s
   with bge-reranker-base, where the copilot's P95 target already fails (E8). It is a
   second local model reading chunk text, outside the gateway: the experiment handed it
   text checked with the gateway's private `_blocked` check, which is acceptable offline
   only. In the app it would need a gateway `rerank` path with the same check, trace and
   fail-closed hold. MiniLM is trained on MS MARCO (non-commercial terms); bge is 1.1 GB.
4. **Change chunk size, overlap or Top-K.**
   No measurable gain on this set, whose documents are one short page. 1,200 characters
   hands the copilot about 10% more text at K = 5. A large overlap on small chunks
   degenerates (W354).

## Decision

Option 1 now; no retrieval change before the presentation. After it, measure first on
longer claims with more chunks than Top-K and labels from an adjuster (the near-real
sample's multi-page documents, then real claims), with confidence intervals and a paired
test against today's search. Any adoption of hybrid (option 2), a re-ranker (option 3) or
another chunk size or Top-K (option 4) needs its own ADR with `red_line_control`: a
keyword index is a new store of chunk text, and a re-ranker is a model outside the
gateway.

The one reason: every gain measured here is on a stress test the app does not run, and is
one to three queries of a synthetic set labelled by agents, with no significance test; per
claim, as the app searches, Recall@5 is 100% by construction on this set.

## Consequences

- The presentation can show Recall@K, MRR and nDCG for retrieval with their limits: per
  claim Recall@5 100% because every claim fits in Top-5, pooled 89% vector against 94%
  hybrid on n = 20 queries with no significance test (93.75 against 95.0 without the 4
  verbatim queries).
- The judge's 93 of 98 stays a copilot number, not a retrieval number (W352).
- On the eval set, W331's estimate chunk was always among the five chunks returned, so
  inclusion in Top-5 is ruled out as its cause; the order within the five, and the
  copilot's own search queries, were not measured (W350).
- Open: labelled queries on multi-page documents; a keyword index on PostgreSQL measured
  against in-app BM25; a gateway path for any second model; the copilot's own search
  queries, which the model writes, were not measured.
