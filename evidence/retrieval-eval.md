# Retrieval evaluation: Recall@K, MRR, hybrid, re-ranking, chunk size and Top-K (E35)

This page measures the copilot's `document_search`: how well it ranks a claim's document
chunks for a question. It compares today's vector search with keyword (BM25) search, a
hybrid of the two, two local re-rankers, nine chunk settings and three Top-K values. It
runs offline: no API key, no cost. The app's retrieval is **not changed**; what to adopt is
[ADR-170](../docs/adr/ADR-170-retrieval-evaluation-and-what-to-adopt.md).

Measured on 2026-12-17, 16:36–17:02 IST, on the owner's laptop (CPU only). Application code
of `main` at `c90f00a` (the same `app/`, `harness/` and `eval/` as `8674ec3`). Full tables:
[retrieval-eval/tables.md](retrieval-eval/tables.md); every number:
[retrieval-eval/results.json](retrieval-eval/results.json) (ids and numbers only).

## In short

- **Per claim, as the app searches, the eval set cannot tell rankers apart.** At today's
  settings (800 characters, 12 words of overlap) the 53 eval claims hold 133 chunks: a
  median of 3 a claim, at most 5. `TOP_K = 5` returns every chunk of the claim whatever the
  ranking, so Recall@5 is 100% for every ranker **by construction**, as it would be for a
  random one (W350). Only the order inside the five differs: R@1 is 99.7% for vector,
  99.2% for hybrid and 99.0% for bge-reranker-base. The 388 (claim, query) pairs are 17
  templates over 53 claims, so they are not independent.
  - On W331's five abstentions on the estimate total: the estimate's chunk was among the
    five chunks returned on every eval claim, so **inclusion** in Top-5 is ruled out as the
    cause. The order within the five was not measured as a cause, and neither were the
    copilot's own search queries (the model writes them, not these templates).
  - The judge's eval-set run ranked by a hash stand-in, not the real embedder (W352). Its
    93 of 98 "cites the expected source" is not a retrieval number.
- **Pooled across all claims (a harder stress test, 133 chunks, n = 20 queries, no
  confidence interval and no paired significance test):**

  | Ranker | doc Recall@5 | doc MRR | nDCG@5 | latency p50 / p95 |
  |---|---:|---:|---:|---:|
  | vector (today) | 89.0% | 88.5% | 88.3% | 18 / 56 ms |
  | BM25 | 72.0% | 71.8% | 68.2% | 0.6 / 3 ms |
  | hybrid (RRF of vector and BM25) | 94.0% | 92.2% | 91.1% | 19 / 57 ms |
  | hybrid + MiniLM re-rank | 99.0% | 100.0% | 99.2% | 1.5 / 2.4 s |
  | hybrid + bge-reranker-base | 99.0% | 97.5% | 98.3% | 10.4 / 15.1 s |

  One query moves Recall@5 by 5 points (W351). Hybrid's +5 points over vector is the net
  of three moves: `incident_lookup` 70 → 90% over 4 queries, `licence_class` 0 → 40%, and
  `workshop` 100 → 80%, a regression. The 4 incident queries are verbatim text of their
  target page, which favours BM25; without them, on 16 queries, Recall@5 is vector 93.75%
  against hybrid 95.0%. The re-rankers gain about two queries more.
- **Pooled labels test kind discrimination.** A pooled query's relevant set is every
  document of the right kind in any claim (`scripts/retrieval_eval/run.py`, `make_tasks`):
  it measures whether search tells, say, an estimate from a schedule among 133 chunks,
  not how it ranks inside one long claim.
- **Chunk size and overlap:** no setting changes per-claim results. Pooled, vector search
  goes from 89% to 94% at 1,200 characters or at 40 words of overlap: one query, the same
  size as hybrid's gain, so within noise.
- **Top-K:** per claim, K = 3, 5 and 10 all reach 100%; the copilot is handed about 1,000
  characters at K = 5. Pooled, vector Recall goes 88.3 / 89.0 / 94.0% at K = 3 / 5 / 10.
- **Red line 1:** every text was tokenised by the app's own intake and passed the gateway's
  check before it was embedded, indexed or re-ranked: 0 chunks and 0 queries held. The
  canary scan of both output files found 0 of the `eval/canaries.json` values.
- **Decision (ADR-170, high):** adopt nothing before the presentation. The measurable
  gains are on a stress test the app does not run, and are one to three queries with no
  significance test. Measure first on longer, adjuster-labelled claims; any adoption needs
  its own ADR with `red_line_control` (a keyword index is a new store of chunk text; a
  re-ranker is a model outside the gateway).

## 1. What was measured

### 1.1 Corpus

- The 53 claims of `eval/cases.json` (39 datagen-v1, 14 hand-checked), loaded each into its
  own SQLite app exactly as the judge loads them (`scripts/llm_judge/run.py`): wording,
  schedule, `POST /claims`, each document through `POST /intake/documents`, which
  tokenises the text with the claim's declared values.
- The pages are read with `app.extraction.text_pages`, the function extraction indexes
  from: attached documents, never a medical report, tokenised text only. 112 documents,
  112 pages (every eval document is one page, so **page level equals document level** on
  this set).
- Kinds: estimate 52, schedule 31, email 12, licence 9, police report 6, transcript 2.
- Chunks: `app.vectors.chunks` with `max_chars` set and `app.vectors.CHUNK_OVERLAP_WORDS`
  set for the run (the module value is read at call time; the app's default is untouched).
- Embeddings: the app's `LocalEmbedder` (fastembed `BAAI/bge-small-en-v1.5`, 384
  dimensions, ADR-004) through the app's `LLMGateway.embed`, so each text passes the
  gateway's clear-value check and tripwire first.

### 1.2 Labelled queries (synthetic, written by agents)

`scripts/retrieval_eval/queries.py`. **The labels are synthetic and were written by
agents, not by adjusters** (W351).

- The judge's three document templates (`scripts/llm_judge/questions.py`): estimate total,
  claimant's account, police report, with the judge's expected document kinds. The clause
  template is left out: clauses come from the policy wording, which `document_search`
  does not index. The abstain templates are left out: they have no relevant document.
- 13 more written for this evaluation: workshop, parts and costs, policy period, add-ons,
  IDV, deductible, licence validity, licence class, FIR number and station, helpline call,
  where and when, and two keyword-style queries ("repair estimate total GST", "FIR police
  station complainant").
- `incident_lookup`, one per claim: the claim form's incident description (no personal
  value in the eval set), asked against the claimant's email or call transcript.
- A label is a set of document kinds and an optional anchor phrase the page must hold
  (for example `declared value` for IDV, so schedules without an IDV line are not
  relevant). A query applies to a claim only if the claim has a relevant page.
- `evidence/copilot-demo-questions.md` was read for more labelled questions: its document
  question (Q6, intake summary) is refused for the garage role before any search, and the
  rest are about coverage, payments and fraud, so none was added.

388 (claim, query) pairs per claim; 20 distinct queries pooled.

### 1.3 Settings

- **per_claim**: only the claim's own chunks are ranked, as `app/search.py` does.
  Relevant: the claim's pages that match the label.
- **pooled**: every claim's chunks are ranked together, a stress test the app never runs.
  Relevant: every page in the pool that matches the label (any claim). A template query
  has the same text for every claim, so it is asked once.
- BM25's term statistics are the pooled corpus in both settings, as one index would be.

### 1.4 Rankers

- `vector`: cosine similarity of the query's vector with each chunk's (as SQLite's brute
  force in `app/search.py`; pgvector's cosine distance gives the same order).
- `bm25`: Okapi BM25 (k1 1.5, b 0.75) over the same tokenised chunks; terms are runs of
  letters, digits and underscores, so a privacy token is one term
  (`scripts/retrieval_eval/rank.py`, no dependency).
- `hybrid`: reciprocal rank fusion of the two rankings, k = 60.
- `+rerank`: a local cross-encoder (fastembed 0.9.1 `TextCrossEncoder`) re-orders the first
  20 of the vector or hybrid ranking. `Xenova/ms-marco-MiniLM-L-6-v2` and
  `BAAI/bge-reranker-base`.

### 1.5 Metrics

`scripts/retrieval_eval/metrics.py`, checked by hand in
`tests/unit/test_retrieval_eval_metrics.py`.

- A chunk ranking becomes a ranking of documents (or pages) in the order of their first
  chunk. Recall@K counts the distinct documents among the first K **chunks**, as the
  copilot is handed K chunks.
- **Recall@K is capped**: relevant found / min(K, relevant). A pooled query can have 52
  relevant estimates; capping lets it reach 100% at K = 5. Capped recall is not monotone
  in K (hybrid pooled: 90.0% at K = 1, 88.3% at K = 3).
- **MRR**: 1 / position of the first relevant document. **nDCG@5**: binary gain.
- **Latency**: wall time per query, query embedding through the gateway included for the
  vector rankers, re-ranking including its base ranker. The laptop ran other sessions'
  work at the same time, so latencies are indicative (vector p95 was 24 ms in a quieter
  run at 16:30 IST, 91 ms here).

## 2. Results at today's settings (800 characters, 12 words)

### 2.1 Per claim (the app's setting)

| ranker | queries | doc R@1 | doc R@5 | doc MRR | doc nDCG@5 | ms p50 | ms p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| vector (today) | 388 | 99.7 | 100.0 | 99.9 | 99.9 | 15 | 91 |
| bm25 | 388 | 91.5 | 100.0 | 95.7 | 96.8 | 0.03 | 0.13 |
| hybrid | 388 | 99.2 | 100.0 | 99.6 | 99.7 | 15 | 92 |
| vector + MiniLM | 388 | 99.7 | 100.0 | 99.9 | 99.9 | 157 | 407 |
| hybrid + MiniLM | 388 | 99.7 | 100.0 | 99.9 | 99.9 | 144 | 400 |
| vector + bge-reranker-base | 388 | 99.0 | 100.0 | 99.5 | 99.6 | 778 | 2,279 |
| hybrid + bge-reranker-base | 388 | 99.0 | 100.0 | 99.5 | 99.6 | 759 | 2,172 |

Near-trivial, as expected: with at most 5 chunks a claim and Top-5, every ranker returns
every chunk. Only the order inside the five differs (R@1, MRR): vector is first 99.7% of
the time, BM25 91.5%. Re-ranking adds nothing here and costs 0.1 to 2 s a question.

### 2.2 Pooled (stress test)

| ranker | doc R@1 | doc R@3 | doc R@5 | doc R@10 | doc MRR | doc nDCG@5 | ms p50 | ms p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| vector (today) | 85.0 | 88.3 | 89.0 | 94.0 | 88.5 | 88.3 | 18 | 56 |
| bm25 | 60.0 | 66.7 | 72.0 | 80.4 | 71.8 | 68.2 | 0.6 | 3 |
| hybrid | 90.0 | 88.3 | 94.0 | 96.2 | 92.2 | 91.1 | 19 | 57 |
| vector + MiniLM | 100.0 | 95.0 | 95.0 | 95.6 | 100.0 | 95.9 | 1,095 | 2,284 |
| hybrid + MiniLM | 100.0 | 98.3 | 99.0 | 99.4 | 100.0 | 99.2 | 1,550 | 2,439 |
| vector + bge-reranker-base | 100.0 | 96.7 | 96.0 | 95.6 | 100.0 | 96.7 | 7,167 | 15,409 |
| hybrid + bge-reranker-base | 95.0 | 98.3 | 99.0 | 98.9 | 97.5 | 98.3 | 10,366 | 15,072 |

Page-level numbers equal document-level ones (one page a document). Where the rankers
differ, by query ([tables.md](retrieval-eval/tables.md), "Pooled, per query"):

- Vector search misses `licence_class` ("Which class of vehicle is the driver licensed
  for?": first relevant licence at position 20) and ranks some incident descriptions low
  (`incident_lookup` R@5 70%).
- BM25 misses paraphrases with no shared word (`add_ons` 0%, `parts_costs` 0%, `workshop`
  0%) and wins on the incident descriptions (95%), which repeat the email's own words.
- Hybrid keeps vector's results on paraphrases and recovers most incident descriptions
  (90%). A re-ranker on top of hybrid puts a relevant document first on all 20 queries
  (MiniLM) or 19 (bge-reranker-base).
- The two keyword-style queries were found by every ranker.

## 3. Chunk size and overlap (vector, BM25 and hybrid; no re-ranking)

| chars | overlap (words) | chunks | max a claim | per-claim vector R@5 / MRR | pooled vector | pooled bm25 | pooled hybrid | chars@5 pooled |
|---:|---:|---:|---:|---|---|---|---|---:|
| 400 | 0 | 169 | 8 | 100.0 / 99.9 | 89.0 / 88.5 | 72.0 / 74.1 | 94.0 / 92.0 | 1,546 |
| 400 | 12 | 171 | 10 | 100.0 / 99.9 | 89.0 / 88.5 | 71.0 / 69.8 | 96.0 / 96.0 | 1,582 |
| 400 | 40 | 406 | 102 | 100.0 / 98.5 | 82.0 / 84.8 | 68.0 / 74.8 | 93.0 / 94.2 | 1,582 |
| 800 | 0 | 133 | 5 | 100.0 / 99.9 | 89.0 / 88.5 | 72.0 / 71.8 | 95.0 / 92.7 | 1,904 |
| **800** | **12** | **133** | **5** | **100.0 / 99.9** | **89.0 / 88.5** | **72.0 / 71.8** | **94.0 / 92.2** | **1,919** |
| 800 | 40 | 134 | 6 | 100.0 / 99.9 | 94.0 / 93.2 | 71.0 / 71.5 | 98.0 / 96.0 | 1,830 |
| 1,200 | 0 | 113 | 4 | 100.0 / 99.9 | 94.0 / 93.2 | 68.0 / 70.2 | 96.0 / 96.0 | 2,084 |
| 1,200 | 12 | 113 | 4 | 100.0 / 99.9 | 94.0 / 93.2 | 68.0 / 70.2 | 96.0 / 96.0 | 2,092 |
| 1,200 | 40 | 113 | 4 | 100.0 / 99.9 | 94.0 / 93.2 | 67.0 / 70.2 | 96.0 / 96.0 | 2,103 |

Bold: today. The eval documents are short (the longest, a call transcript, is about 1,050
characters), so chunk size barely matters here. Every pooled difference is one query.

One defect in the chunker shows up: the overlap is in words and is not capped against the
chunk. With 400 characters and 40 words of overlap, a chunk holds about 40 words, so each
step moves one word, and one claim gets 102 chunks (W354). Today's 800/12 is far from it.

## 4. Top-K

| setting | ranker | R@3 | R@5 | R@10 | characters handed over at K = 3 / 5 / 10 |
|---|---|---:|---:|---:|---|
| per claim | vector | 100.0 | 100.0 | 100.0 | 942 / 1,004 / 1,004 |
| per claim | hybrid | 100.0 | 100.0 | 100.0 | 934 / 1,004 / 1,004 |
| pooled | vector | 88.3 | 89.0 | 94.0 | 1,164 / 1,919 / 3,768 |
| pooled | hybrid | 88.3 | 94.0 | 96.2 | 1,180 / 1,943 / 3,930 |

Per claim, K = 3 already holds every relevant document on this set; K = 10 hands over
nothing more, because no claim has more than 5 chunks. Nothing here argues for changing
`TOP_K = 5`; a claim with long documents could (W350).

## 5. Red line 1

- **Tokenised text only.** Pages come from intake's tokenised text; queries go through
  `tokenise_free_text` with the claim's declared values, as `app/search.py` does.
- **The gateway's check on every text.** Every chunk and every query went through
  `LLMGateway.embed` (check, tripwire on `eval/canaries.json`, fail closed); the same
  check was applied to the texts handed to BM25 and to the re-rankers, which are not
  gateway paths. Held: 0 chunks and 0 queries in every setting.
- **Nothing written but ids and numbers.** The texts lived in memory for the run.
  `results.json` holds settings, counts, metric values and query ids; `tables.md` is
  generated from it.
- **Canary scan.** The run ends by searching both output files for every value of
  `eval/canaries.json` (identical to `origin/main`) and prints only the count:
  `{'results.json': 0, 'tables.md': 0}`. This page was scanned the same way before commit.
- **Telemetry off.** `HF_HUB_DISABLE_TELEMETRY=1` and `onnxruntime.disable_telemetry_events()`
  before the models load, as ADR-039. The models were downloaded once from Hugging Face
  (public weights, no data sent) and the run itself used `HF_HUB_OFFLINE=1`.

## 6. The models, as checked

| model | on disk (measured) | licence | checked |
|---|---:|---|---|
| `BAAI/bge-small-en-v1.5` (fastembed ONNX, the app's) | 64 MB | MIT | ADR-004, ADR-039 |
| `Xenova/ms-marco-MiniLM-L-6-v2` | 103 MB | Apache-2.0, from `cross-encoder/ms-marco-MiniLM-L6-v2` (the Xenova ONNX copy has no licence field) | Hugging Face API `cardData.license`, 2026-12-17; fastembed's model list |
| `BAAI/bge-reranker-base` | 1.1 GB | MIT | Hugging Face API `cardData.license` (`license:mit`), 2026-12-17 |

MiniLM was trained on MS MARCO, whose terms are for non-commercial research; a product
would need that reviewed (W353).

## 7. Caveats

- One synthetic set; labels written by agents; 20 pooled queries (W351).
- Every eval document is one short page, so page-level results equal document-level ones
  and chunk size has little to act on.
- Per-claim pools are at most 5 chunks (median 3; the minimum was not recorded), so
  per-claim Recall@5 is 100% by construction and cannot separate rankers (W350); the 388
  pairs are not independent.
- Pooled: n = 20, no confidence interval, no paired test; relevance is by document kind
  across claims, so it tests kind discrimination.
- The re-rankers were handed text checked with the gateway's private `_blocked` check,
  outside the gateway's own paths: acceptable for an offline experiment only (W353).
- The pooled setting is a stress test, not a way the app searches.
- Latency was measured on a shared laptop CPU; the re-rankers would be slower or faster on
  the production host, and nothing was measured on PostgreSQL.
- Not measured: the near-real sample (multi-page documents), real claims, the copilot's
  own search queries (the model writes them, not these templates), PostgreSQL's full-text
  ranking as the keyword side.

## 8. How to re-run

The models must be in a fastembed cache first (`make demo-warm` puts bge-small in
`data/models/fastembed/`; the re-rankers download on first use, about 1.2 GB).

```bash
uv run python -m scripts.retrieval_eval --model-cache data/models/fastembed --sweep
```

```bash
uv run python -m scripts.retrieval_eval --no-rerank
```

The first writes `evidence/retrieval-eval/results.json` and `tables.md` (26 minutes on
the laptop, most of it bge-reranker-base); the second, today's settings without
re-ranking, takes about a minute. `--rerankers Xenova/ms-marco-MiniLM-L-6-v2` runs one
re-ranker; `--limit N` the first N claims; `--out DIR` writes elsewhere. The run exits 1
if the canary scan finds a value.

Unit tests of the metric, BM25 and fusion code: `uv run pytest
tests/unit/test_retrieval_eval_metrics.py` (in `make check`).
