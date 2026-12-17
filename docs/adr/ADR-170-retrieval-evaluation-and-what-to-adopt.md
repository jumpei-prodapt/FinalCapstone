---
id: ADR-170
title: "Retrieval is measured offline (Recall@K, MRR, nDCG) and compared with hybrid search, two re-rankers, nine chunk settings and three Top-K values; adopt none of them before the presentation, and decide on hybrid first once claims with more chunks than Top-K are measured"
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
approved_in: "Owner in chat in the retrieval-eval session on 2026-12-17, answering which option of ADR-170 to take: 「推奨案で承認 (Recommended)」 (the agent's recommendation: option 1 now, hybrid first after a measurement on claims with more chunks than Top-K)"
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

| | per claim R@5 / MRR | pooled R@5 / MRR | latency p50 (pooled) |
|---|---|---|---:|
| vector (today) | 100.0 / 99.9 | 89.0 / 88.5 | 18 ms |
| BM25 | 100.0 / 95.7 | 72.0 / 71.8 | 0.6 ms |
| hybrid (RRF) | 100.0 / 99.6 | 94.0 / 92.2 | 19 ms |
| hybrid + MiniLM re-rank | 100.0 / 99.9 | 99.0 / 100.0 | 1.5 s |
| hybrid + bge-reranker-base | 100.0 / 99.5 | 99.0 / 97.5 | 10.4 s |

The per-claim numbers cannot separate rankers: eval claims hold 2 to 5 chunks and Top-5
returns them all (W350). The pooled test has 20 queries, so each step in the table is one
or two queries (W351). Chunk size (400, 800, 1,200 characters) and overlap (0, 12, 40
words) change no per-claim result; pooled, the best settings gain one query. K = 3, 5 and
10 all reach 100% per claim.

## Options

1. **Keep today's retrieval (vector, 800/12, Top-5) and keep the measurement
   (recommended for now).**
   Costs nothing and risks nothing before the presentation. Buys a re-runnable harness, a
   metric definition and a baseline to compare against. Leaves the pooled gap (89% R@5)
   open, but the app never searches pooled.
2. **Hybrid: BM25 next to the vectors, fused by RRF.**
   Pooled +5 points R@5 and +3.7 MRR (one query), per claim no change, under 1 ms extra.
   No new model and no new data class: BM25 reads the same tokenised chunks, so red line 1
   is unchanged. Costs a keyword index (PostgreSQL full-text search on `text_tokenised`,
   whose `ts_rank` is not BM25 and was not measured, or an in-app index), a second code path
   in `app/search.py`, and tests on both databases. Hybrid's gain comes from queries that
   repeat a document's own words (the incident descriptions); BM25 alone misses paraphrases.
3. **A cross-encoder re-ranker on the first 20.**
   Pooled R@5 99% and a relevant document first on 20 of 20 (MiniLM) or 19 of 20
   (bge-reranker-base); per claim no change. Costs 0.15 to 1.5 s a question with MiniLM and
   0.8 to 10 s with bge-reranker-base on a laptop CPU, where the copilot's P95 target
   already fails (E8). It is a second local model reading chunk text, which the gateway
   does not cover today: it would need a gateway `rerank` path with the same check, trace
   and fail-closed hold. MiniLM is trained on MS MARCO (non-commercial terms); bge is 1.1 GB.
4. **Change chunk size, overlap or Top-K.**
   No measurable gain on this set, whose documents are one short page. 1,200 characters
   hands the copilot about 10% more text at K = 5. A large overlap on small chunks
   degenerates (W354).

## Decision

Option 1 now; no retrieval change before the presentation. After it, measure on
claims with more chunks than Top-K (the near-real sample's multi-page documents, then real
claims with labels from an adjuster). If hybrid still gains there, adopt it first (option
2): it needs no new model and keeps red line 1 as it is. Consider a re-ranker (option 3)
only if hybrid leaves a measured gap, through a gateway path and within the copilot's
latency budget. Leave chunk size and Top-K as they are (option 4) until a measurement on
longer documents says otherwise.

The one reason: every gain measured here is on a stress test the app does not run, and is
one to three queries of a synthetic set labelled by agents; per claim, as the app searches,
nothing can be gained on this set.

## Consequences

- The presentation can show Recall@K, MRR and nDCG for retrieval with their limits: per
  claim 100% because every claim fits in Top-5, pooled 89% vector against 94% hybrid on
  20 queries.
- The judge's 93 of 98 stays a copilot number, not a retrieval number (W352).
- W331's abstentions are not caused by search ranking on the eval set (W350).
- Open: labelled queries on multi-page documents; a keyword index on PostgreSQL measured
  against in-app BM25; a gateway path for any second model; the copilot's own search
  queries, which the model writes, were not measured.
