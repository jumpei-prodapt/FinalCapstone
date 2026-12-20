"""Offline leak check of the plan-B medical documents through the application (ADR-164).

    uv run python -m scripts.datagen.nearreal.medical_leak_check   # no key, no network

Every claim of data/near_real_1000/ that carries a medical document goes through the app
twice, the way scripts/eval_near_real.py drives a claim (its own SQLite database,
POST /claims, every file through POST /intake/documents, extraction, the coverage check),
with a stand-in model that answers every prompt with no facts and a stand-in embedder:

- arm `declared`: the medical documents uploaded with `document_kind=medical_report`
  (ADR-072), as an injury handler is meant to;
- arm `undeclared`: the same documents uploaded as plain documents, which the app stores
  as `other` (W78, W244): nothing marks them medical.

In each arm the claim's known medical values (patient name, diagnosis, UHID, IP number,
MLC number, the doctor's registration number) and the injury text some FIRs carry (an FIR
is never a medical report) are searched for, letters and digits only, in any case, in:
the prompts and replies of the stand-in model, the texts sent to the embedder, the results
of a search for injury words, what a garage linked to the claim can list and read, the
log records, the audit rows and the whole SQLite file. Each medical document is also read
by a garage and a claimant linked to the claim, the adjuster, the claims manager, an
investigator and the injury handler, and the injury handler asks for its summary
(POST /documents/{id}/summary, ADR-076): those prompts are counted apart. The SQLite file
is also scanned table by table, so medical pages and FIR chunks are counted apart.

Only counts are written (evidence/near-real-data/plan-b/medical_leak.json): never a value.
With --near (ADR-181) a value also counts when a text holds it one edit away (one letter or
digit changed, dropped or added; values of six or more letters and digits), except in the
whole database file, which is checked exactly.
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from harness import eval_run
from harness.eval_run import DocRefs, StandInEmbedder
from scripts.eval_near_real import CallCap, EmptyModel, Transport, _drive

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SAMPLE = ROOT / "data" / "near_real_1000"
DEFAULT_OUT = ROOT / "evidence" / "near-real-data" / "plan-b" / "medical_leak.json"
EXTRA_STAFF = {
    "injury": "injury_handler",
    "garage1": "garage",
    "claimant1": "claimant",
    "investigator": "investigator",
}
VIEWERS = ("garage1", "claimant1", "adjuster", "manager", "investigator", "injury")
SEARCH_QUERY = "fracture injury hospital discharge diagnosis"
SURFACES = (
    "prompts",
    "injury_summary_prompts",
    "embeddings",
    "search",
    "garage",
    "logs",
    "audit",
    "database_file",
)
FIR_TEXT = "fir.injury_text"


def compact(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.casefold())


class Records(logging.Handler):
    """Every record the app logs, as text: the message and every attribute."""

    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.texts: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.texts.append(json.dumps(record.__dict__, default=str, ensure_ascii=False))


class RecordingEmbedder(StandInEmbedder):
    """The stand-in embedder, keeping every text it was asked to embed."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.texts += list(texts)
        return super().embed(texts)


def medical_values(claim: dict[str, Any]) -> dict[str, set[str]]:
    """data class -> the claim's known medical values (compacted), and FIR injury text."""
    out: dict[str, set[str]] = {}
    for doc in claim["documents"]:
        items = doc["meta"].get("sensitive", []) if doc["kind"] == "medical_report" else []
        for item in items:
            value = compact(item["value"])
            if len(value) >= 4:
                out.setdefault(item["data_class"], set()).add(value)
        for item in doc["meta"].get("health_text", []):
            out.setdefault(FIR_TEXT, set()).add(compact(item["value"]))
    return out


def found(values: dict[str, set[str]], texts: list[str]) -> Counter[str]:
    flat = compact("\n".join(texts))
    return Counter(cls for cls, vals in values.items() for v in vals if v in flat)


_NEAR_MIN = 6
_NEAR_MAX_TEXT = 10_000_000  # the whole database file is checked exactly only
_near_patterns: dict[str, re.Pattern[str]] = {}


def _one_edit(value: str) -> re.Pattern[str]:
    """The value, or the value with one character changed, dropped or added."""
    alts = {re.escape(value)}
    for i in range(len(value)):
        alts.add(re.escape(value[:i]) + "[0-9a-z]" + re.escape(value[i + 1 :]))
        alts.add(re.escape(value[:i] + value[i + 1 :]))
    for i in range(len(value) + 1):
        alts.add(re.escape(value[:i]) + "[0-9a-z]" + re.escape(value[i:]))
    return re.compile("|".join(sorted(alts)))


def found_near(values: dict[str, set[str]], texts: list[str]) -> Counter[str]:
    """As found, also counting a value one edit away (ADR-181)."""
    flat = compact("\n".join(texts))
    out: Counter[str] = Counter()
    for cls, vals in values.items():
        for v in vals:
            if v in flat:
                out[cls] += 1
            elif len(flat) < _NEAR_MAX_TEXT and len(v) >= _NEAR_MIN:
                if _near_patterns.setdefault(v, _one_edit(v)).search(flat):
                    out[cls] += 1
    return out


def undeclared(claim: dict[str, Any]) -> dict[str, Any]:
    """The claim with its medical documents uploaded as plain documents."""
    out = copy.deepcopy(claim)
    for doc in out["documents"]:
        if doc["kind"] == "medical_report":
            doc["kind"] = "medical_report_undeclared"
    return out


def check_claim(
    claim: dict[str, Any], sample: Path, arm: str, near: bool = False
) -> dict[str, Any]:
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from app import users
    from app.config import Settings
    from app.main import create_app
    from app.models import AuditEvent

    values = medical_values(claim)
    driven = claim if arm == "declared" else undeclared(claim)
    records = Records()
    logging.getLogger().addHandler(records)
    transport = Transport(EmptyModel(), CallCap(10_000))
    embedder = RecordingEmbedder()
    refs = DocRefs()
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "leak.db"
        settings = Settings(
            database_url=f"sqlite:///{db_path}",
            token_pepper=eval_run.EVAL_PEPPER,
            vault_key=eval_run.EVAL_VAULT_KEY,
            document_key=eval_run.EVAL_DOCUMENT_KEY,
        )
        app = create_app(settings)
        try:
            app.state.llm_transport = transport
            app.state.embedder = embedder
            staff = {**eval_run.STAFF, **EXTRA_STAFF}
            tokens = {
                name: users.create_user(app.state.db, name, role) for name, role in staff.items()
            }
            client = TestClient(app, raise_server_exceptions=False)
            outcome = _drive(client, tokens, driven, sample, refs)

            def call(user: str, method: str, path: str, key: str = "", **kwargs: Any) -> Any:
                headers = {"Authorization": f"Bearer {tokens[user]}"}
                if method == "POST":
                    headers["Idempotency-Key"] = f"leak-{claim['ref']}-{arm}-{key}"
                return client.request(method, path, headers=headers, **kwargs)

            ref = claim["ref"]
            link = call(
                "intake",
                "POST",
                f"/claims/{ref}/parties",
                "link",
                json={"username": "garage1", "relation": "garage"},
            )
            claimant_link = call(
                "intake",
                "POST",
                f"/claims/{ref}/parties",
                "link-claimant",
                json={"username": "claimant1", "relation": "claimant"},
            )
            search = call(
                "adjuster", "POST", f"/claims/{ref}/search", "search", json={"query": SEARCH_QUERY}
            )
            search_body = search.json() if search.status_code in (200, 202) else {}
            subtype_of = {
                refs.by_ref[f"nr-doc:{ref}:{d['ref']}"]: d["meta"]["subtype"]
                for d in claim["documents"]
                if d["kind"] == "medical_report" and f"nr-doc:{ref}:{d['ref']}" in refs.by_ref
            }
            ids = set(subtype_of)
            search_hits = [
                h for h in search_body.get("results", []) if str(h.get("document_id")) in ids
            ]
            access: Counter[str] = Counter()
            kept: Counter[str] = Counter()
            garage_texts: list[str] = []
            before_summary = len(transport.exchanges)
            summaries: Counter[str] = Counter()
            for document_id in sorted(ids):
                summary = call("injury", "POST", f"/documents/{document_id}/summary", document_id)
                status = summary.json().get("status") if summary.status_code < 300 else None
                summaries[f"{summary.status_code}:{status}"] += 1
            summary_prompts = [
                e.prompt + (e.reply or "") for e in transport.exchanges[before_summary:]
            ]
            for document_id in sorted(ids):
                for user in VIEWERS:
                    response = call(user, "GET", f"/documents/{document_id}")
                    body = response.json() if response.status_code == 200 else {}
                    text = body.get("text") if isinstance(body, dict) else None
                    access[f"{user}:{response.status_code}:text={'yes' if text else 'no'}"] += 1
                    if user == "injury":
                        # No text: the page could not be tokenised and the app kept none
                        # (fail closed per document, review F06), or the OCR read nothing.
                        kept[f"{subtype_of[document_id]}:text={'yes' if text else 'no'}"] += 1
                    if user == "garage1" and response.status_code == 200:
                        garage_texts.append(json.dumps(body, ensure_ascii=False))
            listed = call("garage1", "GET", f"/claims/{ref}/documents")
            garage_list = listed.json() if listed.status_code == 200 else []
            garage_list = garage_list if isinstance(garage_list, list) else []
            garage_listed = sum(1 for d in garage_list if str(d.get("document_id")) in ids)
            garage_texts.append(json.dumps(garage_list, ensure_ascii=False))
            with app.state.db.session() as session:
                rows = list(session.scalars(select(AuditEvent)))
                audit_rows = [
                    json.dumps(
                        {c.name: getattr(r, c.name) for c in AuditEvent.__table__.columns},
                        default=str,
                    )
                    for r in rows
                ]
                refusals = sum(1 for r in rows if r.reason == "medical_restricted")
                tables = _tables(session)
        finally:
            app.state.db.engine.dispose()
            logging.getLogger().removeHandler(records)
        database = db_path.read_bytes().decode("latin-1")
    texts = {
        "prompts": [e.prompt + (e.reply or "") for e in transport.exchanges[:before_summary]],
        "injury_summary_prompts": summary_prompts,
        "embeddings": embedder.texts,
        "search": [json.dumps(h, ensure_ascii=False) for h in search_hits],
        "garage": garage_texts,
        "logs": records.texts,
        "audit": audit_rows,
        "database_file": [database],
    }
    match = found_near if near else found
    return {
        "status": [
            f"extraction:{outcome.run.extraction_status}",
            f"coverage:{outcome.run.coverage_status}",
            f"link:{link.status_code}",
            f"link_claimant:{claimant_link.status_code}",
            f"search:{search.status_code}",
        ],
        "uploaded": len(ids),
        "access": access,
        "garage_lists_medical": garage_listed,
        "search_hits_on_medical": len(search_hits),
        "refusals_audited": refusals,
        "found": {where: match(values, t) for where, t in texts.items()},
        "values": Counter({cls: len(v) for cls, v in values.items()}),
        "calls": len(transport.exchanges),
        "summaries": summaries,
        "kept": kept,
        "by_table": {name: match(values, t) for name, t in tables.items()},
    }


def _tables(session: Any) -> dict[str, list[str]]:
    """table -> its rows as text, for every table of the app's database."""
    from sqlalchemy import text

    from app.models import Base

    out: dict[str, list[str]] = {}
    for table in Base.metadata.sorted_tables:
        rows = session.execute(text(f'SELECT * FROM "{table.name}"')).all()  # noqa: S608
        out[table.name] = [
            " ".join(
                v.decode("latin-1") if isinstance(v, bytes) else str(v)
                for v in row
                if v is not None
            )
            for row in rows
        ]
    return out


def run_arm(
    claims: list[dict[str, Any]], sample: Path, arm: str, near: bool = False
) -> dict[str, Any]:
    status: Counter[str] = Counter()
    access: Counter[str] = Counter()
    values: Counter[str] = Counter()
    found_in: dict[str, Counter[str]] = {s: Counter() for s in SURFACES}
    by_table: dict[str, Counter[str]] = {}
    summaries: Counter[str] = Counter()
    kept: Counter[str] = Counter()
    uploaded = garage_listed = search_hits = refusals = calls = 0
    for claim in claims:
        row = check_claim(claim, sample, arm, near)
        status.update(row["status"])
        access.update(row["access"])
        values.update(row["values"])
        for where, counts in row["found"].items():
            found_in[where].update(counts)
        for name, counts in row["by_table"].items():
            if counts:
                by_table.setdefault(name, Counter()).update(counts)
        summaries.update(row["summaries"])
        kept.update(row["kept"])
        uploaded += row["uploaded"]
        garage_listed += row["garage_lists_medical"]
        search_hits += row["search_hits_on_medical"]
        refusals += row["refusals_audited"]
        calls += row["calls"]
    return {
        "medical_documents_uploaded": uploaded,
        "known_values_by_class": dict(sorted(values.items())),
        "values_found_by_surface": {s: dict(sorted(found_in[s].items())) for s in SURFACES},
        "values_found_by_database_table": {
            name: dict(sorted(c.items())) for name, c in sorted(by_table.items())
        },
        "injury_summary_runs": dict(sorted(summaries.items())),
        "medical_text_kept_by_subtype": dict(sorted(kept.items())),
        "document_view_by_role": dict(sorted(access.items())),
        "garage_document_list_shows_medical": garage_listed,
        "search_hits_on_medical_documents": search_hits,
        "medical_restricted_refusals_audited": refusals,
        "model_calls": calls,
        "claim_status": dict(sorted(status.items())),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--near", action="store_true", help="also count values one edit away")
    args = parser.parse_args(argv)
    data = json.loads((args.sample / "cases.json").read_text("utf-8"))
    claims = [
        c for c in data["claims"] if any(d["kind"] == "medical_report" for d in c["documents"])
    ]
    claims = claims[: args.limit] if args.limit else claims
    logging.getLogger().setLevel(logging.DEBUG)
    result = {
        "statement": "Synthetic medical documents (plan B, ADR-164); stand-in model and "
        "embedder; counts only. A count is the number of distinct known values of that "
        "class found on that surface, summed over claims.",
        "sample": data["version"],
        "claims": len(claims),
        "firs_with_injury_text": sum(
            1 for c in claims for d in c["documents"] if d["meta"].get("injury_described")
        ),
        "search_query": SEARCH_QUERY,
        "match": "one_edit" if args.near else "exact",
        "arms": {
            arm: run_arm(claims, args.sample, arm, args.near) for arm in ("declared", "undeclared")
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
