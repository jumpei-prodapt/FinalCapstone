"""Run the evaluation claims through the real application (ADR-090).

Each claim of eval/cases.json goes in the way production data does: the form through
POST /claims, each document through POST /intake/documents (tokenisation, reading), then
POST /claims/{id}/extraction and POST /claims/{id}/coverage. The gateway, the parsers and
the system's own checks all run. Only the model behind the gateway is swapped:

- `Recorder` wraps the live transport (OpenAI, needs OPENAI_API_KEY) and keeps each reply;
- `Replayer` answers from eval/recordings/replies.json and counts the prompts it has no
  reply for (the gate fails on any: a changed prompt is never scored with an old answer).

A reply is keyed by a hash of exactly what the transport received: purpose, model, the
messages and the response format. The eval uses a fixed pepper and vault key (test values,
published here on purpose) so tokens, and therefore prompts, are the same on every run.
Document ids are random, so they are replaced by stable references in the key and in the
stored reply, and put back when replaying.

Embeddings use a deterministic stand-in: search is not scored, and the local model would
be a large download in CI (ADR-039).
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import itertools
import json
import logging
import math
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RECORDING_FILE = ROOT / "eval" / "recordings" / "replies.json"
CANARY_FILE = ROOT / "eval" / "canaries.json"

# Test values, not secrets: they only make the eval's tokens reproducible (ADR-090).
EVAL_PEPPER = "eval-gate-pepper-published-not-a-secret-v1"  # noqa: S105
EVAL_VAULT_KEY = base64.urlsafe_b64encode(b"eval-gate-vault-key-not-secret!!").decode()
EVAL_DOCUMENT_KEY = base64.urlsafe_b64encode(b"eval-gate-document-key-not-secr!").decode()
EMBEDDING_DIMENSIONS = 384  # ADR-004
STAFF = {"intake": "intake_agent", "adjuster": "adjuster", "manager": "claims_manager"}
PLACEHOLDER = re.compile(r"\{\{([a-z]+\.[a-z]+(?:#[0-9]+)?)\}\}")  # {{class}}, {{class#N}}
WORDING_INDEX = ROOT / "tests" / "fixtures" / "synthetic" / "reference" / "wordings.json"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
REF = re.compile(r"eval-doc:[A-Za-z0-9\-]+:[a-z_]+")


class RecordingError(Exception):
    """The recording cannot be used (wrong model, unreadable)."""


def canary_values(path: Path = CANARY_FILE) -> dict[str, str]:
    """The eval's only sensitive values: the first canary of each data class under the class
    name, and the n-th under "class#n" (the wording-set policies, ADR-104)."""
    values: dict[str, str] = {}
    seen: dict[str, int] = {}
    for item in json.loads(path.read_text("utf-8"))["canaries"]:
        data_class = item["data_class"]
        seen[data_class] = seen.get(data_class, 0) + 1
        values.setdefault(data_class, item["value"])
        values[f"{data_class}#{seen[data_class]}"] = item["value"]
    return values


def data_class_of(key: str) -> str:
    """The class a canary key is tokenised as: policy.number#2 -> policy.number."""
    return key.split("#", 1)[0]


def fill(text: str, canaries: dict[str, str]) -> str:
    return PLACEHOLDER.sub(lambda m: canaries[m.group(1)], text)


# --- the model's side ---


class DocRefs:
    """Document ids of this run <-> stable references (eval-doc:<claim>:<document>)."""

    def __init__(self) -> None:
        self.by_id: dict[str, str] = {}
        self.by_ref: dict[str, str] = {}

    def add(self, document_id: str, ref: str) -> None:
        self.by_id[document_id] = ref
        self.by_ref[ref] = document_id

    def to_refs(self, text: str) -> str:
        return UUID.sub(lambda m: self.by_id.get(m.group(0), m.group(0)), text)

    def to_ids(self, text: str) -> str:
        return REF.sub(lambda m: self.by_ref.get(m.group(0), m.group(0)), text)


def prompt_key(
    refs: DocRefs,
    purpose: str,
    model: str,
    messages: list[dict[str, str]],
    response_format: dict[str, Any] | None,
) -> str:
    stable = {
        "purpose": purpose,
        "model": model,
        "messages": [
            {key: refs.to_refs(value) for key, value in message.items()} for message in messages
        ],
        "response_format": response_format,
    }
    text = json.dumps(stable, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Exchange:
    """One call that reached the transport: what was sent and what came back."""

    purpose: str
    prompt: str
    reply: str | None


@dataclass
class Recorder:
    """The live transport, keeping every reply (ADR-090 `--record`)."""

    inner: Any
    refs: DocRefs
    replies: dict[str, dict[str, str]] = field(default_factory=dict)
    exchanges: list[Exchange] = field(default_factory=list)

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        if images:
            raise ValueError("the eval sends no images")
        prompt = json.dumps(messages, ensure_ascii=False)
        try:
            reply: str = self.inner.complete(
                purpose=purpose, model=model, messages=messages, response_format=response_format
            )
        except Exception:
            self.exchanges.append(Exchange(purpose, prompt, None))
            raise
        key = prompt_key(self.refs, purpose, model, messages, response_format)
        self.replies[key] = {"purpose": purpose, "reply": self.refs.to_refs(reply)}
        self.exchanges.append(Exchange(purpose, prompt, reply))
        return reply


@dataclass
class Replayer:
    """Answers from the recording; a prompt it has no reply for is counted and fails."""

    replies: dict[str, dict[str, str]]
    refs: DocRefs
    missing: int = 0
    exchanges: list[Exchange] = field(default_factory=list)

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        prompt = json.dumps(messages, ensure_ascii=False)
        key = prompt_key(self.refs, purpose, model, messages, response_format)
        entry = self.replies.get(key)
        if entry is None or images:
            self.missing += 1
            self.exchanges.append(Exchange(purpose, prompt, None))
            raise LookupError("no recorded reply for this prompt")
        reply = self.refs.to_ids(entry["reply"])
        self.exchanges.append(Exchange(purpose, prompt, reply))
        return reply


class StandInEmbedder:
    """A deterministic unit vector per text: search is not scored by the gate."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_vector(text) for text in texts]


def _vector(text: str) -> list[float]:
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [
        (seed[i % len(seed)] ^ (i * 31 % 256)) / 255.0 - 0.5 for i in range(EMBEDDING_DIMENSIONS)
    ]
    norm = math.sqrt(sum(x * x for x in raw)) or 1.0
    return [x / norm for x in raw]


def load_recording(path: Path = RECORDING_FILE) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def write_recording(
    replies: dict[str, dict[str, str]], model: str, cases_version: str, path: Path = RECORDING_FILE
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "_about": (
            "Replies of the real model to the eval prompts (ADR-090), written by "
            "python -m harness.eval_gate --record. Keyed by a hash of the tokenised prompt; "
            "document ids are eval-doc references. Replayed by make gate-ai. Protected file."
        ),
        "model": model,
        "recorded_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cases_version": cases_version,
        "replies": dict(sorted(replies.items())),
    }
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# --- documents in the intake formats ---


def _eml(subject: str, body: str, sender: str) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "claims@insurer.example"
    message["Subject"] = subject
    message["Date"] = format_datetime(dt.datetime(2026, 12, 2, 9, 30, tzinfo=dt.UTC))
    digest = hashlib.sha256(f"{subject}\n{body}".encode()).hexdigest()[:16]
    message["Message-ID"] = f"<{digest}@mail.example>"
    message.set_content(body, charset="utf-8")
    return message.as_bytes(policy=policy.SMTP)


def _pdf_literal(text: str) -> str:
    if not text.isascii():
        raise ValueError("eval PDF text is ASCII only (the standard Helvetica font)")
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"({escaped})"


def pdf_with_text(lines: list[str]) -> bytes:
    """A one-page PDF with an uncompressed text layer (a digital document)."""
    ops = ["BT", "/F1 11 Tf", "14 TL", "50 800 Td"]
    ops += [f"{_pdf_literal(line)} Tj T*" for line in lines]
    ops.append("ET")
    content = "\n".join(ops).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def document_file(doc: dict[str, Any], canaries: dict[str, str]) -> tuple[str, str, bytes, str]:
    """(intake kind, file name, bytes, content type) of an eval document."""
    fmt = doc["format"]
    if fmt == "email":
        sender = fill("{{personal.name}} <{{personal.email}}>", canaries)
        raw = _eml(fill(doc["subject"], canaries), fill(doc["body"], canaries), sender)
        return "email", f"{doc['ref']}.eml", raw, "message/rfc822"
    if fmt == "email_raw":
        return "email", f"{doc['ref']}.eml", fill(doc["raw"], canaries).encode(), "message/rfc822"
    if fmt == "transcript":
        return "transcript", f"{doc['ref']}.txt", fill(doc["text"], canaries).encode(), "text/plain"
    if fmt == "pdf_text":
        lines = [fill(line, canaries) for line in doc["lines"]]
        return "document", f"{doc['ref']}.pdf", pdf_with_text(lines), "application/pdf"
    raise ValueError(f"unknown document format {fmt!r}")


def claim_form(claim: dict[str, Any], canaries: dict[str, str]) -> dict[str, Any]:
    return {
        "claim_id": claim["ref"],
        "policy_number": fill(claim.get("policy_number", "{{policy.number}}"), canaries),
        "vehicle_reg": canaries["vehicle.plate"],
        "vin": canaries["vehicle.vin"],
        **claim["form"],
        "claimant": {
            "name": canaries["personal.name"],
            "phone": canaries["personal.phone"],
            "email": canaries["personal.email"],
            "address": canaries["personal.address"],
            "licence_number": canaries["personal.licence"],
        },
        "payee": {
            "account_holder": canaries["personal.name"],
            "account_number": canaries["financial.account"],
            "ifsc": canaries["financial.ifsc"],
        },
    }


def wordings(data: dict[str, Any], claim: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The wordings in force for a claim. A claim of the wording set (ADR-104) gets the ten
    wordings of the generator's index; every other claim gets the generator's first wording,
    ended at the revision date, and the revision (2026.2), so it keeps the date rule."""
    if claim is not None and claim.get("wording_set"):
        index = json.loads(WORDING_INDEX.read_text("utf-8"))
        folder = WORDING_INDEX.parent.parent
        return [json.loads((folder / entry["file"]).read_text("utf-8")) for entry in index]
    spec = data["wordings"]["revision"]
    base = json.loads((ROOT / spec["base"]).read_text("utf-8"))
    first = dict(base, effective_to=spec["base_effective_to"])
    clauses = []
    for clause in base["clauses"]:
        moved = spec["page_moves"].get(clause["clause_code"])
        if moved:
            clause = dict(clause, page_start=moved[0], page_end=moved[1])
        clauses.append(clause)
    revision = dict(
        base,
        version=spec["version"],
        effective_from=spec["effective_from"],
        effective_to=None,
        pages=spec["pages"],
        clauses=clauses,
    )
    return [first, revision]


# --- the run ---


@dataclass
class ClaimRun:
    extraction_status: str = "not_run"
    extraction_reason: str | None = None
    facts: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # by document ref
    coverage_status: str = "not_run"
    coverage_reason: str | None = None
    wording_version: str | None = None
    results: dict[str, dict[str, Any]] = field(default_factory=dict)  # by condition code
    claim_status: str | None = None
    upload_failures: int = 0


@dataclass
class RunOutput:
    claims: dict[str, ClaimRun]
    exchanges: list[Exchange]
    responses: list[tuple[str, str]]
    logs: list[tuple[str, str]]
    missing_recordings: int
    expected_token: Callable[[str], str]


def _quiet_app_stream() -> None:
    """The app's own stderr stream shows warnings only during the gate; every record still
    propagates to the capture below, which the leak scan reads."""
    for handler in logging.getLogger("app").handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.setLevel(logging.WARNING)


class _LogCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[tuple[str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        text = json.dumps({k: str(v) for k, v in vars(record).items()}, ensure_ascii=False)
        self.records.append((f"log:{record.name}", text))


def run(data: dict[str, Any], transport_factory: Callable[[DocRefs], Any]) -> RunOutput:
    """Every claim through the application, with the given transport behind the gateway."""
    from fastapi.testclient import TestClient

    from app import users
    from app.config import Settings
    from app.main import create_app
    from app.privacy.tokens import Tokenizer

    canaries = canary_values()
    refs = DocRefs()
    transport = transport_factory(refs)
    capture = _LogCapture()
    root = logging.getLogger()
    claims: dict[str, ClaimRun] = {}
    responses: list[tuple[str, str]] = []
    root.addHandler(capture)
    try:
        # One database per claim: each case is judged on its own, and the generator's
        # variants (same identity and incident) are not linked as duplicates by intake.
        for claim in data["claims"]:
            with tempfile.TemporaryDirectory() as tmp:
                settings = Settings(
                    database_url=f"sqlite:///{Path(tmp) / 'eval.db'}",
                    token_pepper=EVAL_PEPPER,
                    vault_key=EVAL_VAULT_KEY,
                    document_key=EVAL_DOCUMENT_KEY,
                )
                app = create_app(settings)
                _quiet_app_stream()
                try:
                    app.state.llm_transport = transport
                    app.state.embedder = StandInEmbedder()
                    tokens = {
                        name: users.create_user(app.state.db, name, role)
                        for name, role in STAFF.items()
                    }
                    client = TestClient(app, raise_server_exceptions=False)
                    claims[claim["ref"]] = _run_claim(
                        client, tokens, data, claim, canaries, refs, responses
                    )
                finally:
                    app.state.db.engine.dispose()
    finally:
        root.removeHandler(capture)
    tokenizer = Tokenizer(EVAL_PEPPER, EVAL_VAULT_KEY)
    return RunOutput(
        claims=claims,
        exchanges=list(transport.exchanges),
        responses=responses,
        logs=capture.records,
        missing_recordings=int(getattr(transport, "missing", 0)),
        expected_token=lambda key: tokenizer.token_for(data_class_of(key), canaries[key]),
    )


def _run_claim(
    client: Any,
    tokens: dict[str, str],
    data: dict[str, Any],
    claim: dict[str, Any],
    canaries: dict[str, str],
    refs: DocRefs,
    responses: list[tuple[str, str]],
) -> ClaimRun:
    keys = itertools.count(1)

    def call(user: str, method: str, path: str, **kwargs: Any) -> Any:
        headers = {"Authorization": f"Bearer {tokens[user]}"}
        if method == "POST":
            headers["Idempotency-Key"] = f"eval-{next(keys)}"
        response = client.request(method, path, headers=headers, **kwargs)
        responses.append((f"{method} {path} -> {response.status_code}", response.text))
        return response

    for wording in wordings(data, claim):
        response = call("manager", "POST", "/policy-wordings", json=wording)
        if response.status_code != 201:
            raise RuntimeError(f"loading wording {wording['version']} -> {response.status_code}")
    if claim.get("schedule_record"):
        record = dict(claim["schedule_record"])
        record["policy_number"] = fill(record["policy_number"], canaries)
        response = call("manager", "PUT", "/policy-schedules", json=record)
        if response.status_code not in (200, 201):
            raise RuntimeError(f"loading the schedule of {claim['ref']} -> {response.status_code}")
    ref = claim["ref"]
    result = ClaimRun()
    response = call("intake", "POST", "/claims", json=claim_form(claim, canaries))
    if response.status_code != 201:
        raise RuntimeError(f"submitting {ref} -> {response.status_code}")
    doc_ids: dict[str, str] = {}
    for doc in claim["documents"]:
        kind, name, content, content_type = document_file(doc, canaries)
        response = call(
            "intake",
            "POST",
            "/intake/documents",
            data={"kind": kind, "claim_id": ref},
            files={"file": (name, content, content_type)},
        )
        if response.status_code != 201:
            result.upload_failures += 1
            continue
        document_id = str(response.json()["document_id"])
        doc_ids[document_id] = doc["ref"]
        refs.add(document_id, f"eval-doc:{ref}:{doc['ref']}")
    response = call("adjuster", "POST", f"/claims/{ref}/extraction")
    body = (
        response.json()
        if response.headers.get("content-type", "").startswith("application/json")
        else {}
    )
    result.extraction_status = str(body.get("status", f"http_{response.status_code}"))
    result.extraction_reason = body.get("reason")
    for fact in body.get("facts", []) if result.extraction_status == "completed" else []:
        doc_ref = doc_ids.get(str(fact.get("document_id")))
        if doc_ref is not None:
            result.facts.setdefault(doc_ref, []).append(fact)
    response = call("adjuster", "POST", f"/claims/{ref}/coverage")
    body = (
        response.json()
        if response.headers.get("content-type", "").startswith("application/json")
        else {}
    )
    result.coverage_status = str(body.get("status", f"http_{response.status_code}"))
    result.coverage_reason = body.get("reason")
    if result.coverage_status == "completed":
        result.wording_version = (body.get("wording") or {}).get("version")
        for item in body.get("results", []):
            evidence = item.get("evidence")
            if evidence is not None:
                evidence = {
                    "document": doc_ids.get(str(evidence.get("document_id"))),
                    "page": evidence.get("page"),
                }
            result.results[str(item["condition_code"])] = {
                "result": item.get("result"),
                "clause": (item.get("policy_citation") or {}).get("clause_code"),
                "wording_version": (item.get("policy_citation") or {}).get("wording_version"),
                "evidence": evidence,
                "rationale": item.get("rationale"),
            }
    response = call("adjuster", "GET", f"/claims/{ref}")
    if response.status_code == 200:
        result.claim_status = str(response.json().get("status"))
    return result
