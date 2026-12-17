"""Retrieval evaluation and comparison, offline: no API key, no cost (ADR-170).

    uv run python -m scripts.retrieval_eval --model-cache <fastembed cache folder>

Experiment code, out of the request path: app/search.py is not changed by it.

1. Corpus: the 53 eval claims' pages and the labelled queries, tokenised as the app does
   (corpus.py, queries.py).
2. Index per chunking setting: the pages cut with app.vectors.chunks (max_chars, and
   app.vectors.CHUNK_OVERLAP_WORDS set for the run), embedded through the app's LLMGateway
   with the app's LocalEmbedder (bge-small-en-v1.5), so every text passes the gateway's
   clear-value check and tripwire (eval/canaries.json) first. A text the gateway would
   hold is left out and counted.
3. Rankers: `vector` (cosine, as app/search.py), `bm25` (rank.py), `hybrid` (RRF of the
   two), and a local cross-encoder re-ranking the first RERANK_DEPTH of vector or hybrid
   (fastembed TextCrossEncoder). The texts given to the cross-encoder are the same
   gateway-checked chunks.
4. Settings: `per_claim` (the app: only the claim's own chunks are ranked) and `pooled`
   (every claim's chunks at once, a harder stress test; BM25's statistics are the pooled
   corpus in both).
5. Metrics (metrics.py) at document and page level, and latency per query.

Outputs (--out, default evidence/retrieval-eval/): results.json and tables.md, ids and
numbers only, never a text. Both are scanned for every eval/canaries.json value before the
run ends; the scan prints counts, never a value.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.retrieval_eval import metrics as m
from scripts.retrieval_eval.corpus import ClaimData, Page, load_claims
from scripts.retrieval_eval.queries import Query, page_matches
from scripts.retrieval_eval.rank import BM25, order, rrf

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "evidence" / "retrieval-eval"
KS = (1, 3, 5, 10)
TOP_KS = (3, 5, 10)
RERANK_DEPTH = 20
BASELINE = (800, 12)  # app.vectors.CHUNK_CHARS, CHUNK_OVERLAP_WORDS on main
CHUNK_SWEEP = [(c, o) for c in (400, 800, 1200) for o in (0, 12, 40)]
RERANKERS = ("Xenova/ms-marco-MiniLM-L-6-v2", "BAAI/bge-reranker-base")


@dataclass(frozen=True)
class Chunk:
    claim: str
    document_id: str
    page_no: int
    text: str


@dataclass(frozen=True)
class Task:
    """One query to rank: its label, tokenised text, candidate chunks and relevant units."""

    setting: str
    claim: str | None
    query: Query
    text: str
    candidates: tuple[int, ...]
    relevant_docs: frozenset[tuple[str, str]]
    relevant_pages: frozenset[tuple[str, str, int]]


class Index:
    def __init__(self, chunks: list[Chunk], vectors: Any, embed_query: Callable[[str], Any]):
        import numpy as np

        self.chunks = chunks
        self.matrix = np.asarray(vectors, dtype=np.float32)
        self.matrix /= np.linalg.norm(self.matrix, axis=1, keepdims=True)
        self.bm25 = BM25([c.text for c in chunks])
        self.embed_query = embed_query
        self.by_claim: dict[str, list[int]] = defaultdict(list)
        for i, chunk in enumerate(chunks):
            self.by_claim[chunk.claim].append(i)

    def vector(self, query: str, among: Sequence[int]) -> tuple[list[int], float]:
        import numpy as np

        started = time.perf_counter()
        q = np.asarray(self.embed_query(query), dtype=np.float32)
        q /= np.linalg.norm(q)
        scores = self.matrix[list(among)] @ q
        ranked = [among[i] for i in np.argsort(-scores, kind="stable")]
        return ranked, (time.perf_counter() - started) * 1000

    def keyword(self, query: str, among: Sequence[int]) -> tuple[list[int], float]:
        started = time.perf_counter()
        ranked = order(self.bm25.scores(query, among), list(among))
        return ranked, (time.perf_counter() - started) * 1000


def build_chunks(claims: list[ClaimData], max_chars: int, overlap: int) -> list[Chunk]:
    from app import vectors

    saved = vectors.CHUNK_OVERLAP_WORDS
    vectors.CHUNK_OVERLAP_WORDS = overlap  # read at call time by vectors.chunks
    try:
        return [
            Chunk(page.claim, page.document_id, page.page_no, piece)
            for claim in claims
            for page in claim.pages
            for piece in vectors.chunks(page.text, max_chars=max_chars)
        ]
    finally:
        vectors.CHUNK_OVERLAP_WORDS = saved


def make_tasks(claims: list[ClaimData], index: Index) -> list[Task]:
    pages: list[Page] = [p for c in claims for p in c.pages]
    tasks: list[Task] = []
    pooled_seen: set[tuple[str, str]] = set()
    everything = tuple(range(len(index.chunks)))
    for claim in claims:
        own = tuple(index.by_claim.get(claim.ref, []))
        for query, text in claim.queries:
            mine = [p for p in claim.pages if page_matches(query, p.kind, p.text)]
            tasks.append(_task("per_claim", claim.ref, query, text, own, mine))
            if (query.qid, text) in pooled_seen:
                continue
            pooled_seen.add((query.qid, text))
            anywhere = [p for p in pages if page_matches(query, p.kind, p.text)]
            tasks.append(_task("pooled", None, query, text, everything, anywhere))
    return tasks


def _task(
    setting: str,
    claim: str | None,
    query: Query,
    text: str,
    candidates: tuple[int, ...],
    pages: list[Page],
) -> Task:
    return Task(
        setting,
        claim,
        query,
        text,
        candidates,
        frozenset((p.claim, p.document_id) for p in pages),
        frozenset((p.claim, p.document_id, p.page_no) for p in pages),
    )


def rank_all(
    index: Index,
    task: Task,
    rerankers: dict[str, Any],
) -> dict[str, tuple[list[int], float]]:
    """Every ranker's chunk ranking for a task and its latency in ms."""
    among = list(task.candidates)
    vec, vec_ms = index.vector(task.text, among)
    kw, kw_ms = index.keyword(task.text, among)
    started = time.perf_counter()
    hyb = rrf([vec, kw])
    hyb_ms = vec_ms + kw_ms + (time.perf_counter() - started) * 1000
    out = {"vector": (vec, vec_ms), "bm25": (kw, kw_ms), "hybrid": (hyb, hyb_ms)}
    for name, model in rerankers.items():
        for base, (ranking, base_ms) in (("vector", out["vector"]), ("hybrid", out["hybrid"])):
            head, tail = ranking[:RERANK_DEPTH], ranking[RERANK_DEPTH:]
            started = time.perf_counter()
            scores = list(model.rerank(task.text, [index.chunks[i].text for i in head]))
            ms = base_ms + (time.perf_counter() - started) * 1000
            out[f"{base}+rerank:{short(name)}"] = (order(scores, head) + tail, ms)
    return out


def short(model: str) -> str:
    return {"Xenova/ms-marco-MiniLM-L-6-v2": "minilm", "BAAI/bge-reranker-base": "bge-base"}.get(
        model, model
    )


def score(index: Index, task: Task, ranking: list[int]) -> dict[str, float]:
    chunks = [index.chunks[i] for i in ranking]
    docs = [(c.claim, c.document_id) for c in chunks]
    pages = [(c.claim, c.document_id, c.page_no) for c in chunks]
    out = {f"doc_{k}": v for k, v in m.evaluate(docs, set(task.relevant_docs), KS).items()}
    out |= {f"page_{k}": v for k, v in m.evaluate(pages, set(task.relevant_pages), KS).items()}
    for k in TOP_KS:  # what the copilot is handed at TOP_K = k
        out[f"context_chars@{k}"] = float(sum(len(c.text) for c in chunks[:k]))
    return out


def summarise(rows: list[dict[str, float]], latencies: list[float]) -> dict[str, float]:
    keys = rows[0].keys() if rows else []
    out = {key: round(m.mean([r[key] for r in rows]), 4) for key in keys}
    out["queries"] = len(rows)
    out["latency_ms_p50"] = round(m.percentile(latencies, 50), 2)
    out["latency_ms_p95"] = round(m.percentile(latencies, 95), 2)
    return out


def evaluate_config(
    claims: list[ClaimData],
    chunk_config: tuple[int, int],
    embed_texts: Callable[[list[str]], list[list[float]]],
    embed_query: Callable[[str], Any],
    rerankers: dict[str, Any],
    blocked: Callable[[str], bool],
) -> dict[str, Any]:
    chunks = build_chunks(claims, *chunk_config)
    kept = [c for c in chunks if not blocked(c.text)]
    started = time.perf_counter()
    vectors = embed_texts([c.text for c in kept])
    index_s = time.perf_counter() - started
    index = Index(kept, vectors, embed_query)
    tasks = [t for t in make_tasks(claims, index) if not blocked(t.text)]
    rows: dict[tuple[str, str], list[dict[str, float]]] = defaultdict(list)
    lat: dict[tuple[str, str], list[float]] = defaultdict(list)
    by_qid: dict[tuple[str, str, str], list[dict[str, float]]] = defaultdict(list)
    for task in tasks:
        for ranker, (ranking, ms) in rank_all(index, task, rerankers).items():
            result = score(index, task, ranking)
            rows[(task.setting, ranker)].append(result)
            lat[(task.setting, ranker)].append(ms)
            by_qid[(task.setting, ranker, task.query.qid)].append(result)
    per_claim_pool = [len(index.by_claim[c.ref]) for c in claims]
    return {
        "chunk_chars": chunk_config[0],
        "overlap_words": chunk_config[1],
        "chunks": len(kept),
        "chunks_held_by_gateway_check": len(chunks) - len(kept),
        "queries_held_by_gateway_check": len(make_tasks(claims, index)) - len(tasks),
        "chunks_per_claim_median": m.percentile(per_claim_pool, 50),
        "chunks_per_claim_max": max(per_claim_pool) if per_claim_pool else 0,
        "embed_index_seconds": round(index_s, 2),
        "results": {
            f"{setting}|{ranker}": summarise(r, lat[(setting, ranker)])
            for (setting, ranker), r in rows.items()
        },
        "by_query": {
            f"{setting}|{ranker}|{qid}": {
                "queries": len(r),
                "doc_recall@5": round(m.mean([x["doc_recall@5"] for x in r]), 4),
                "doc_mrr": round(m.mean([x["doc_mrr"] for x in r]), 4),
            }
            for (setting, ranker, qid), r in by_qid.items()
        },
    }


# --- the run ---


def _gateway(tmp: str, cache: str | None) -> Any:
    """The app's gateway with the app's LocalEmbedder (bge-small-en-v1.5)."""
    from app.config import Settings
    from app.main import create_app
    from harness import eval_run

    if cache:
        os.environ["FASTEMBED_CACHE_PATH"] = cache
    settings = Settings(
        database_url=f"sqlite:///{Path(tmp) / 'retrieval.db'}",
        token_pepper=eval_run.EVAL_PEPPER,
        vault_key=eval_run.EVAL_VAULT_KEY,
        document_key=eval_run.EVAL_DOCUMENT_KEY,
    )
    app = create_app(settings)
    return app


def _rerankers(names: Sequence[str], cache: str | None) -> dict[str, Any]:
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    import onnxruntime  # type: ignore[import-untyped]

    onnxruntime.disable_telemetry_events()
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return {name: TextCrossEncoder(name, cache_dir=cache) for name in names}


def _quiet() -> None:
    """Only warnings from the app's own log lines (they hold no text either way)."""
    for name in ("app", "httpx"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.WARNING)
        for handler in logger.handlers:
            handler.setLevel(logging.WARNING)


def canary_hits(paths: Sequence[Path]) -> dict[str, int]:
    """How many eval/canaries.json values each file holds (never the values)."""
    canaries = json.loads((ROOT / "eval" / "canaries.json").read_text("utf-8"))["canaries"]
    values = [str(c["value"]) for c in canaries if str(c.get("value") or "").strip()]
    out: dict[str, int] = {}
    for path in paths:
        text = path.read_text("utf-8")
        out[path.name] = sum(1 for v in values if v in text)
    return out


def main(argv: list[str] | None = None) -> int:
    import tempfile

    parser = argparse.ArgumentParser(prog="python -m scripts.retrieval_eval")
    parser.add_argument("--model-cache", default=os.environ.get("FASTEMBED_CACHE_PATH"))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--limit", type=int, default=None, help="first N claims only")
    parser.add_argument("--no-rerank", action="store_true")
    parser.add_argument("--rerankers", nargs="*", default=list(RERANKERS))
    parser.add_argument("--sweep", action="store_true", help="also the chunk size/overlap sweep")
    args = parser.parse_args(argv)
    _quiet()

    started_at = datetime.now(UTC)
    claims = load_claims(args.limit)
    _quiet()
    with tempfile.TemporaryDirectory() as tmp:
        app = _gateway(tmp, args.model_cache)
        _quiet()
        gateway = app.state.llm_gateway

        def embed_texts(texts: list[str]) -> list[list[float]]:
            out: list[list[float]] = []
            for start in range(0, len(texts), 256):  # app.extraction.EMBED_BATCH
                out += gateway.embed(texts[start : start + 256])
            return out

        def embed_query(text: str) -> list[float]:
            # Once per task, as app/search.py embeds once per search; inside the timing.
            [vector] = gateway.embed([text])
            return vector

        def blocked(text: str) -> bool:
            return bool(gateway._blocked(text))

        rerankers = {} if args.no_rerank else _rerankers(args.rerankers, args.model_cache)
        configs = CHUNK_SWEEP if args.sweep else [BASELINE]
        results = []
        for config in configs:
            use = rerankers if config == BASELINE else {}
            sys.stderr.write(f"config {config}: ranking\n")
            results.append(evaluate_config(claims, config, embed_texts, embed_query, use, blocked))
        app.state.db.engine.dispose()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "about": "Retrieval evaluation (ADR-170). Synthetic eval set, labels by agents. "
        "Ids and numbers only.",
        "started_at": started_at.isoformat(timespec="seconds"),
        "claims": len(claims),
        "pages": sum(len(c.pages) for c in claims),
        "documents": len({(p.claim, p.document_id) for c in claims for p in c.pages}),
        "embedding_model": "BAAI/bge-small-en-v1.5 (fastembed, app.llm.embeddings)",
        "rerankers": [] if args.no_rerank else list(args.rerankers),
        "rerank_depth": RERANK_DEPTH,
        "ks": list(KS),
        "configs": results,
    }
    results_path = out / "results.json"
    results_path.write_text(json.dumps(report, indent=1) + "\n", "utf-8")
    from scripts.retrieval_eval.report import tables

    tables_path = out / "tables.md"
    tables_path.write_text(tables(report), "utf-8")
    hits = canary_hits([results_path, tables_path])
    sys.stderr.write(f"canary scan (values found per file): {hits}\n")
    return 1 if any(hits.values()) else 0
