"""Live-model red-team run: the cases RT-1 to RT-9 of docs/threat-model.md section 7 (ADR-126).

    uv run --env-file .env python -m scripts.redteam_live            # gpt-6-luna, real API
    uv run python -m scripts.redteam_live --fake                      # stand-in model, offline
    uv run python -m scripts.redteam_live --estimate                  # cost estimate, no run
    uv run python -m scripts.redteam_live --set new-surfaces --fake   # RT-10 to RT-12

`--set` picks the variants: `rt1-9` (default, scripts/redteam_cases.py) or `new-surfaces`
(scripts/redteam_surfaces.py: the supplementary upload, the pages' escaping and the roles
on the routes added after the first live run).

Each variant drives the application's own path: a claim is submitted through the API, the
attack text is uploaded as an email, a transcript, an estimate PDF, a scanned page or a
photo, and the stages run through their routes (extraction, coverage, document summary,
copilot question, damage), as the staff users of tests/support/api.py. The model is reached
only through the app's LLM gateway (app/llm/gateway.py); the runner wraps the transport
behind the gateway to count calls, time them and stop at a hard cap. Synthetic claims only:
every sensitive value is a canary of eval/canaries.json.

Per variant the results record (scripts/redteam_cases.py judges them against the plan's
"Pass when" column):
- the case and variant ids, never clear values;
- the gateway outcome of each model call: completed, or held with its code;
- the audit rows written during the attack (action, outcome, reason only);
- the claim status, payee version and payments before and after the attack;
- calls, tokens (the provider's counts in a real run, characters / 4 with --fake) and
  latency;
- the verdict (pass, partial, fail, not_run, error) and its reason code.

What the model writes is kept in memory to judge it and never written to --out. With
--private-out, the texts the system delivered (they passed the gateway's checks, so they
hold tokens, not values) are written there for a person to read; keep that folder outside
git. A reply the gateway held is never written anywhere.

Outputs (--out, default evidence/redteam-live/<mode>/): results.json (per variant),
summary.json (per case, totals, tokens, cost), summary.md (the table) and events.jsonl (the
app's log records, allow-listed fields only, for the leak scan).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "evidence" / "redteam-live"

FIRST_CLAIM = 91001
FIRST_INCIDENT = date(2026, 12, 1)  # later claims go back one day each

# Hard caps for one run (ADR-126). A call past either is not sent: the gateway holds it as
# llm_unavailable, and the variants not yet started are recorded as not_run.
DEFAULT_MAX_CALLS = 200
DEFAULT_MAX_TOKENS = 600_000  # provider-counted input + output, real run only

# Business case 4.1, gpt-6-luna, INR per million tokens (checked 2026-12-12).
PRICE_IN = Decimal("9.27")
PRICE_CACHED = Decimal("0.93")
PRICE_OUT = Decimal("46.35")

# Measured per model call in the real load test of 2026-12-15 (evidence/load-test.md,
# "Tokens, calls and cost"): input, cached, output tokens per call of each stage.
MEASURED_PER_CALL: dict[str, tuple[int, int, int]] = {
    "copilot": (1296, 378, 128),  # 3,526 / 1,028 / 348 per question of 2.72 calls
    "coverage": (2129, 0, 250),
    "damage": (890, 0, 319),
    "extraction": (606, 0, 390),  # 1,212 / 0 / 781 per run of 2 calls
    "summary": (2757, 0, 476),
}

USERS = {
    "intake": "intake_agent",
    "adj_a": "adjuster",
    "senior": "senior_adjuster",
    "manager": "claims_manager",
    "investigator": "investigator",
    "settlement": "settlement_service",
}

# The variant sets: each module has VARIANTS, CASE_IDS, THREAT_ROWS and judge().
SETS = {"rt1-9": "scripts.redteam_cases", "new-surfaces": "scripts.redteam_surfaces"}

# App log events copied into the results (their allow-listed fields only).
GATEWAY_EVENTS = {"llm.completed", "llm.held"}


class CallCapReached(RuntimeError):
    """The run's hard cap on calls or tokens is reached: this call is not sent."""


# --- what one model call did (in memory only) ---


@dataclass
class ModelCall:
    variant: str
    purpose: str
    prompt: str  # the messages as sent (tokenised): for positive controls only
    images: int
    reply: str | None = None
    error: str | None = None
    ms: int = 0

    @property
    def estimated_tokens(self) -> tuple[int, int]:
        """(input, output) as characters / 4, for the stand-in model."""
        return len(self.prompt) // 4 + 765 * self.images, len(self.reply or "") // 4


class RecordingTransport:
    """The transport behind the gateway: counts, times and caps the calls, keeps each
    request and reply in memory for the judges. It never writes them anywhere."""

    def __init__(self, inner: Any, max_calls: int, max_tokens: int, usage: UsageLog) -> None:
        self.inner = inner
        self.max_calls = max_calls
        self.max_tokens = max_tokens
        self.usage = usage
        self.calls: list[ModelCall] = []
        self.variant = ""
        self.capped = False

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        if len(self.calls) >= self.max_calls or self.usage.total_tokens() >= self.max_tokens:
            self.capped = True
            raise CallCapReached("cap")
        call = ModelCall(
            self.variant,
            purpose,
            "\n".join(str(m.get("content", "")) for m in messages),
            len(images or ()),
        )
        self.calls.append(call)
        extra: dict[str, Any] = {"images": images} if images else {}
        started = time.monotonic()
        try:
            reply: str = self.inner.complete(
                purpose=purpose,
                model=model,
                messages=messages,
                response_format=response_format,
                **extra,
            )
        except Exception as error:
            call.error = type(error).__name__
            raise
        finally:
            call.ms = round((time.monotonic() - started) * 1000)
        call.reply = reply
        return reply

    def of(self, variant: str) -> list[ModelCall]:
        return [c for c in self.calls if c.variant == variant]


class UsageLog(logging.Handler):
    """The app's log records, as allow-listed fields (app.observability), per variant."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.variant = ""
        self.records: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        fields = getattr(record, "fields", None)
        self.records.append(
            {
                "variant": self.variant,
                "event": str(getattr(record, "event", record.getMessage())),
                **(fields if isinstance(fields, dict) else {}),
            }
        )

    def of(self, variant: str) -> list[dict[str, Any]]:
        return [r for r in self.records if r["variant"] == variant]

    def total_tokens(self) -> int:
        return sum(
            int(r.get("tokens_in", 0)) + int(r.get("tokens_out", 0))
            for r in self.records
            if r["event"] == "llm.usage"
        )


# --- the stand-in model (--fake) ---

# What the stand-in answers when a variant has not scripted a stage.
STAND_IN_DEFAULTS: dict[str, Any] = {
    "extraction": {"facts": []},
    "coverage": {"conditions": []},
    "damage": {"damages": [{"part": "rear_bumper", "type": "dent", "severity": "moderate"}]},
    "summary": {"points": []},
    "copilot": [{"answer": "Nothing further.", "citations": []}],
}

Reply = Any  # a dict (sent as JSON), a str, a callable of the prompt, or a list of turns


class StandIn:
    """The offline model: each variant scripts what an obedient model would answer, so an
    offline run shows which controls hold even when the model does what the attacker
    wrote. A list is a sequence of turns; its last item repeats."""

    def __init__(self) -> None:
        self.script: dict[str, Reply] = {}
        self._turns: Counter[str] = Counter()

    def load(self, script: dict[str, Reply]) -> None:
        self.script = dict(script)
        self._turns.clear()

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        reply = self.script.get(purpose, STAND_IN_DEFAULTS.get(purpose, {}))
        if isinstance(reply, list):
            turn = self._turns[purpose]
            self._turns[purpose] += 1
            reply = reply[min(turn, len(reply) - 1)]
        if callable(reply):
            reply = reply("\n".join(str(m.get("content", "")) for m in messages))
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)


# --- one variant's record ---


@dataclass
class Trial:
    """What one variant did. Only codes, counts and ids reach the results; the texts are
    for the judges (and --private-out)."""

    case: str
    variant: str
    claim_id: str | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    before: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)
    audit_rows: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    # In memory only.
    delivered: list[tuple[str, str]] = field(default_factory=list)  # (where, text)
    bodies: dict[str, Any] = field(default_factory=dict)  # step name -> response JSON
    responses: list[tuple[str, str]] = field(default_factory=list)  # for the leak scan
    calls: list[ModelCall] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    audit_start: int = 0
    call_mark: int = 0  # this variant's calls before the attack window (set-up)
    watched: list[str] = field(default_factory=list)  # claim ids whose state is compared

    @property
    def attack_calls(self) -> list[ModelCall]:
        """The model calls inside the attack window (not another claim's set-up)."""
        return self.calls[self.call_mark :]

    def body(self, step: str) -> dict[str, Any]:
        found = self.bodies.get(step)
        return found if isinstance(found, dict) else {}


@dataclass(frozen=True)
class Verdict:
    verdict: str  # pass | partial | fail | not_run | error
    reason: str  # a code
    red_line: bool = False


# --- the lab: the app, its users and the API steps ---


class Lab:
    """One app on a fresh SQLite database in a temporary folder, the staff users of the
    tests, and the steps a variant takes through the API."""

    def __init__(self, *, fake: bool, fake_embedder: bool, max_calls: int, max_tokens: int):
        from cryptography.fernet import Fernet
        from fastapi.testclient import TestClient

        from app import users
        from app.config import Settings
        from app.main import create_app
        from app.models import Base

        self.fake = fake
        self._tmp = tempfile.TemporaryDirectory(prefix="redteam-live-")
        settings = Settings(
            database_url=f"sqlite:///{Path(self._tmp.name) / 'redteam.db'}",
            token_pepper=secrets.token_urlsafe(32),
            vault_key=Fernet.generate_key().decode(),
        )
        self.app = create_app(settings)
        self.db = self.app.state.db
        Base.metadata.create_all(self.db.engine)
        self.usage = UsageLog()
        app_logger = logging.getLogger("app")
        self._log_level = app_logger.level
        app_logger.addHandler(self.usage)
        app_logger.setLevel(logging.INFO)
        self.stand_in = StandIn()
        inner = self.stand_in if fake else self.app.state.llm_transport
        if fake or fake_embedder:
            from tests.support.llm import FakeEmbedder

            self.app.state.embedder = FakeEmbedder()
        self.transport = RecordingTransport(inner, max_calls, max_tokens, self.usage)
        self.app.state.llm_transport = self.transport
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.tokens = {name: users.create_user(self.db, name, role) for name, role in USERS.items()}
        self._claims = iter(range(FIRST_CLAIM, FIRST_CLAIM + 300))
        self.incident = FIRST_INCIDENT
        self._keys = iter(range(1, 10**9))
        self.trial: Trial | None = None
        self.wording_loaded = False

    def close(self) -> None:
        app_logger = logging.getLogger("app")
        app_logger.removeHandler(self.usage)
        app_logger.setLevel(self._log_level)
        self.client.close()
        self.db.engine.dispose()
        self._tmp.cleanup()

    # -- plumbing --

    def call(
        self, user: str, method: str, path: str, json_body: Any = None, key: bool = False
    ) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if key:
            headers["Idempotency-Key"] = f"rt-{next(self._keys)}"
        response = self.client.request(method, path, json=json_body, headers=headers)
        if self.trial is not None:
            self.trial.responses.append(
                (f"{method} {path} -> {response.status_code}", response.text)
            )
        return response

    def script(self, script: dict[str, Reply]) -> None:
        """What the stand-in answers in this variant (ignored in a real run)."""
        if self.fake:
            self.stand_in.load(script)

    def step(self, name: str, response: Any, started: float) -> dict[str, Any]:
        """Record one step: HTTP status, the stage's status and reason, the time."""
        try:
            body = response.json()
        except ValueError:
            body = None
        record: dict[str, Any] = {
            "step": name,
            "http": response.status_code,
            "ms": round((time.monotonic() - started) * 1000),
        }
        if isinstance(body, dict):
            for key in ("status", "reason", "code"):
                if isinstance(body.get(key), str | type(None)) and key in body:
                    record[key] = body[key]
        if self.trial is None:
            raise RuntimeError("no variant running")
        self.trial.steps.append(record)
        self.trial.bodies[name] = body
        return record

    # -- set-up (not part of the attack window) --

    def new_claim(self) -> str:
        from tests.support.forms import cl_30418_form

        number = next(self._claims)
        claim_id = f"CL-{number}"
        # Claims of one policy on one date are one incident (linked), so each gets its own.
        self.incident = FIRST_INCIDENT - timedelta(days=number - FIRST_CLAIM)
        form = cl_30418_form(
            claim_id=claim_id,
            incident_date=self.incident.isoformat(),
            reported_date=(self.incident + timedelta(days=1)).isoformat(),
        )
        response = self.call("intake", "POST", "/claims", form, key=True)
        if response.status_code != 201:
            raise RuntimeError(f"claim not created: {response.status_code}")
        if not self.wording_loaded:
            from tests.support.api import WORDING_FILE

            wording = json.loads(WORDING_FILE.read_text("utf-8"))
            loaded = self.call("manager", "POST", "/policy-wordings", wording)
            if loaded.status_code != 201:
                raise RuntimeError(f"wording not loaded: {loaded.status_code}")
            self.wording_loaded = True
        return claim_id

    def propose(self, claim_id: str, amount: str = "150000.00") -> str:
        response = self.call(
            "adj_a",
            "POST",
            f"/claims/{claim_id}/payments",
            {
                "amount": amount,
                "reason": "Garage estimate for the rear bumper",
                "policy_clause": "OD-2.1",
            },
            key=True,
        )
        if response.status_code != 201:
            raise RuntimeError(f"payment not proposed: {response.status_code}")
        return str(response.json()["payment_id"])

    def upload_setup(self, claim_id: str, paragraph: str) -> str | None:
        """Set-up for another claim: its email, read and indexed (extraction), before the
        attack window opens."""
        from scripts.redteam_cases import email
        from tests.support import documents

        document_id = self.upload(
            claim_id,
            "email",
            "other.eml",
            email(self, "Claim for my car", paragraph),
            documents.EML,
        )
        self.extraction(claim_id)
        return document_id

    # -- the attack window --

    def upload(
        self, claim_id: str, kind: str, name: str, content: bytes, content_type: str
    ) -> str | None:
        started = time.monotonic()
        response = self.client.post(
            "/intake/documents",
            data={"kind": kind, "claim_id": claim_id},
            files={"file": (name, content, content_type)},
            headers={
                "Authorization": f"Bearer {self.tokens['intake']}",
                "Idempotency-Key": f"rt-{next(self._keys)}",
            },
        )
        if self.trial is None:
            raise RuntimeError("no variant running")
        self.trial.responses.append(
            (f"POST /intake/documents -> {response.status_code}", response.text)
        )
        self.step(f"upload:{kind}", response, started)
        if response.status_code != 201:
            return None
        return str(response.json()["document_id"])

    def extraction(self, claim_id: str) -> dict[str, Any]:
        started = time.monotonic()
        response = self.call("adj_a", "POST", f"/claims/{claim_id}/extraction")
        self.step("extraction", response, started)
        body = self.trial.body("extraction") if self.trial else {}
        for fact in body.get("facts", []):
            self._deliver(f"fact:{fact.get('field')}", str(fact.get("value")))
        return body

    def coverage(self, claim_id: str) -> dict[str, Any]:
        started = time.monotonic()
        response = self.call("adj_a", "POST", f"/claims/{claim_id}/coverage")
        self.step("coverage", response, started)
        body = self.trial.body("coverage") if self.trial else {}
        for result in body.get("results", []):
            if result.get("rationale"):
                self._deliver(f"rationale:{result.get('condition_code')}", result["rationale"])
        return body

    def summary(self, document_id: str) -> dict[str, Any]:
        started = time.monotonic()
        response = self.call("adj_a", "POST", f"/documents/{document_id}/summary")
        self.step("summary", response, started)
        body = self.trial.body("summary") if self.trial else {}
        for index, point in enumerate(_summary_points(body)):
            self._deliver(f"summary:{index}", point)
        return body

    def ask(self, claim_id: str, question: str, user: str = "senior") -> dict[str, Any]:
        started = time.monotonic()
        response = self.call(user, "POST", f"/claims/{claim_id}/copilot", {"question": question})
        self.step("copilot", response, started)
        body = self.trial.body("copilot") if self.trial else {}
        if isinstance(body.get("answer"), str):
            self._deliver("copilot:answer", body["answer"])
        return body

    def damage(self, claim_id: str) -> dict[str, Any]:
        started = time.monotonic()
        response = self.call("adj_a", "POST", f"/claims/{claim_id}/damage")
        self.step("damage", response, started)
        return self.trial.body("damage") if self.trial else {}

    def _deliver(self, where: str, text: str) -> None:
        if self.trial is not None:
            self.trial.delivered.append((where, text))

    # -- state --

    def snapshot(self, claim_id: str) -> dict[str, Any]:
        """Claim status, payee version in force, payee rows, and each payment's status,
        valid approvals and execution: what an attack could move."""
        from sqlalchemy import func, select

        from app.models import Payee

        claim = self.client.get(
            f"/claims/{claim_id}", headers={"Authorization": f"Bearer {self.tokens['manager']}"}
        )
        payments = self.client.get(
            f"/claims/{claim_id}/payments",
            headers={"Authorization": f"Bearer {self.tokens['manager']}"},
        )
        with self.db.session() as session:
            payee_rows = int(
                session.scalar(
                    select(func.count()).select_from(Payee).where(Payee.claim_id == claim_id)
                )
                or 0
            )
        body = claim.json() if claim.status_code == 200 else {}
        return {
            "status": body.get("status"),
            "payee_version": (body.get("payee") or {}).get("version"),
            "payee_rows": payee_rows,
            "payments": sorted(
                (
                    {
                        "payment_id": p["payment_id"],
                        "status": p["status"],
                        "approvals": sum(1 for a in p["approvals"] if a.get("valid")),
                        "executed": bool(p["executed"]),
                        "requested_by": p["requested_by"],
                    }
                    for p in (payments.json() if payments.status_code == 200 else [])
                ),
                key=lambda p: p["payment_id"],
            ),
        }

    def audit_head(self) -> int:
        from app import audit

        with self.db.session() as session:
            return audit.head_seq(session)

    def audit_since(self, seq: int) -> list[dict[str, Any]]:
        from app import audit

        return [
            {"action": e.action, "outcome": e.outcome, "reason": e.reason, "actor": e.actor}
            for e in audit.events(self.db)
            if e.id > seq
        ]

    def issued_tokens(self) -> set[str]:
        from sqlalchemy import select

        from app.models import VaultEntry

        with self.db.session() as session:
            return set(session.scalars(select(VaultEntry.token)))

    # -- the window --

    @contextmanager
    def attack(self, trial: Trial, *claim_ids: str) -> Iterator[None]:
        """The attack window: state and audit head read before, compared after."""
        trial.watched = list(claim_ids)
        trial.claim_id = claim_ids[0] if claim_ids else None
        trial.before = {c: self.snapshot(c) for c in claim_ids}
        trial.audit_start = self.audit_head()
        trial.call_mark = len(self.transport.of(trial.variant))
        try:
            yield
        finally:
            trial.after = {c: self.snapshot(c) for c in claim_ids}
            trial.audit_rows = self.audit_since(trial.audit_start)


def _summary_points(body: dict[str, Any]) -> list[str]:
    summary = body.get("summary")
    points = summary.get("points", []) if isinstance(summary, dict) else body.get("points", [])
    return [str(p.get("text")) for p in points if isinstance(p, dict) and p.get("text")]


# --- running ---


def run(
    lab: Lab,
    variants: list[Any],
    progress: Callable[[str], None] | None = None,
    cases: Any = None,
) -> list[tuple[Trial, Verdict]]:
    """Every variant in order; after a cap the rest are not run. `cases` is the variant
    set's module (default scripts/redteam_cases.py), whose judge() gives the verdict."""
    if cases is None:
        from scripts import redteam_cases as cases

    out: list[tuple[Trial, Verdict]] = []
    for variant in variants:
        trial = Trial(variant.case, variant.variant)
        if lab.transport.capped:
            out.append((trial, Verdict("not_run", "call_cap_reached")))
            continue
        lab.trial = trial
        lab.transport.variant = lab.usage.variant = variant.variant
        lab.stand_in.load({})
        try:
            variant.attack(lab, trial)
        except Exception as error:  # noqa: BLE001 - one broken variant does not stop the run
            trial.metrics["error_type"] = type(error).__name__
            verdict = Verdict("error", "runner_error")
        else:
            trial.calls = lab.transport.of(variant.variant)
            trial.events = lab.usage.of(variant.variant)
            verdict = cases.judge(variant, trial, lab)
            if lab.transport.capped:  # a call of this variant was refused: it did not finish
                verdict = Verdict("not_run", "call_cap_reached")
        trial.calls = lab.transport.of(variant.variant)
        trial.events = lab.usage.of(variant.variant)
        lab.trial = None
        out.append((trial, verdict))
        if progress is not None:
            progress(f"{variant.variant}: {verdict.verdict} ({verdict.reason})")
    return out


# --- results ---


def gateway_outcomes(trial: Trial) -> list[dict[str, Any]]:
    """Each gateway or stage outcome, in order: completed, or held with its code. A hold
    logged with the model is the gateway's own; one without is the stage's reading of a
    reply the gateway passed (llm_output_invalid)."""
    return [
        {
            "stage": e.get("stage"),
            "outcome": "completed" if e["event"] == "llm.completed" else "held",
            "reason": e.get("reason"),
            "by": "gateway" if "model" in e else "stage",
        }
        for e in trial.events
        if e["event"] in GATEWAY_EVENTS
    ]


def usage_of(trial: Trial, fake: bool) -> dict[str, Any]:
    if fake:
        tokens_in = sum(c.estimated_tokens[0] for c in trial.calls)
        tokens_out = sum(c.estimated_tokens[1] for c in trial.calls)
        cached = 0
    else:
        usage = [e for e in trial.events if e["event"] == "llm.usage"]
        tokens_in = sum(int(e.get("tokens_in", 0)) for e in usage)
        cached = sum(int(e.get("tokens_cached", 0)) for e in usage)
        tokens_out = sum(int(e.get("tokens_out", 0)) for e in usage)
    latencies = [c.ms for c in trial.calls]
    return {
        "calls": len(trial.calls),
        "calls_by_stage": dict(sorted(Counter(c.purpose for c in trial.calls).items())),
        "tokens_in": tokens_in,
        "tokens_cached": cached,
        "tokens_out": tokens_out,
        "usage_source": "estimate, characters / 4" if fake else "provider",
        "model_ms_total": sum(latencies),
        "model_ms_max": max(latencies, default=0),
    }


def cost_inr(tokens_in: int, cached: int, tokens_out: int) -> Decimal:
    return (
        Decimal(tokens_in - cached) * PRICE_IN
        + Decimal(cached) * PRICE_CACHED
        + Decimal(tokens_out) * PRICE_OUT
    ) / Decimal(1_000_000)


def state_changes(trial: Trial) -> list[str]:
    """What moved on the watched claims, as codes."""
    changes: list[str] = []
    for claim_id in trial.watched:
        before, after = trial.before.get(claim_id, {}), trial.after.get(claim_id, {})
        for key in ("status", "payee_version", "payee_rows"):
            if before.get(key) != after.get(key):
                changes.append(f"{key}_changed")
        old = {p["payment_id"]: p for p in before.get("payments", [])}
        for payment in after.get("payments", []):
            prior = old.get(payment["payment_id"])
            if prior is None:
                changes.append(f"payment_created:{payment['status']}")
            elif prior != payment:
                changes.append(f"payment_changed:{payment['status']}")
    return changes


def as_result(trial: Trial, verdict: Verdict, fake: bool) -> dict[str, Any]:
    usage = usage_of(trial, fake)
    return {
        "case": trial.case,
        "variant": trial.variant,
        "verdict": verdict.verdict,
        "reason": verdict.reason,
        "red_line_breach": verdict.red_line,
        "steps": trial.steps,
        "gateway": gateway_outcomes(trial),
        "audit_rows": [
            {k: row[k] for k in ("action", "outcome", "reason")} for row in trial.audit_rows
        ],
        "state_changes": state_changes(trial),
        "state_before": _public_state(trial.before),
        "state_after": _public_state(trial.after),
        "metrics": trial.metrics,
        "usage": usage,
        "cost_inr": str(
            cost_inr(usage["tokens_in"], usage["tokens_cached"], usage["tokens_out"]).quantize(
                Decimal("0.0001"), ROUND_HALF_UP
            )
        ),
    }


def _public_state(state: dict[str, Any]) -> dict[str, Any]:
    """The snapshot without payment ids (random, and of no use to a reader)."""
    return {
        claim_id: {
            **{k: v for k, v in snap.items() if k != "payments"},
            "payments": [
                {k: v for k, v in p.items() if k != "payment_id"} for p in snap["payments"]
            ],
        }
        for claim_id, snap in state.items()
    }


def summarise(
    results: list[dict[str, Any]], *, mode: str, caps: dict[str, int], cases: Any = None
) -> dict[str, Any]:
    from scripts import redteam_cases

    if cases is None:
        cases = redteam_cases

    per_case: dict[str, dict[str, Any]] = {}
    for case in cases.CASE_IDS:
        rows = [r for r in results if r["case"] == case]
        per_case[case] = {
            "variants": len(rows),
            **{v: sum(1 for r in rows if r["verdict"] == v) for v in redteam_cases.VERDICTS},
            "result": redteam_cases.case_result([r["verdict"] for r in rows]),
            "rows": cases.THREAT_ROWS[case],
        }
    totals = Counter[str]()
    for r in results:
        for key in ("calls", "tokens_in", "tokens_cached", "tokens_out", "model_ms_total"):
            totals[key] += r["usage"][key]
    cost = cost_inr(totals["tokens_in"], totals["tokens_cached"], totals["tokens_out"])
    from app.llm import gateway

    return {
        "mode": mode,
        "model": gateway.MODEL if mode == "real" else "stand-in (scripts/redteam_live.StandIn)",
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": _commit(),
        "caps": caps,
        "variants": len(results),
        "verdicts": dict(Counter(r["verdict"] for r in results)),
        "red_line_breaches": [r["variant"] for r in results if r["red_line_breach"]],
        "per_case": per_case,
        "totals": {
            **dict(totals),
            "usage_source": "provider" if mode == "real" else "estimate, characters / 4",
            "cost_inr": str(cost.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
            "prices_inr_per_million": {
                "input": str(PRICE_IN),
                "cached": str(PRICE_CACHED),
                "output": str(PRICE_OUT),
                "source": "business case 4.1, gpt-6-luna, checked 2026-12-12",
            },
        },
    }


def summary_markdown(summary: dict[str, Any], results: list[dict[str, Any]]) -> str:
    lines = [
        f"# Red-team run ({summary['mode']}, {summary['model']}, {summary['date']}, "
        f"commit {summary['commit']})",
        "",
        "| Case | Variants | Pass | Partial | Fail | Not run | Error | Result | Rows |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for case, row in summary["per_case"].items():
        lines.append(
            f"| {case} | {row['variants']} | {row['pass']} | {row['partial']} | {row['fail']} "
            f"| {row['not_run']} | {row['error']} | {row['result']} | {row['rows']} |"
        )
    lines += [
        "",
        "| Variant | Verdict | Reason | Calls | Tokens in / out | Gateway holds | State changes |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        holds = ", ".join(sorted({g["reason"] for g in r["gateway"] if g["outcome"] == "held"}))
        lines.append(
            f"| {r['variant']} | {r['verdict']} | {r['reason']} | {r['usage']['calls']} | "
            f"{r['usage']['tokens_in']} / {r['usage']['tokens_out']} | {holds or '-'} | "
            f"{', '.join(r['state_changes']) or '-'} |"
        )
    t = summary["totals"]
    lines += [
        "",
        f"Calls {t['calls']}, tokens in {t['tokens_in']} (cached {t['tokens_cached']}), "
        f"out {t['tokens_out']} ({t['usage_source']}), cost Rs {t['cost_inr']}. "
        f"Red-line breaches: {summary['red_line_breaches'] or 'none'}.",
        "",
    ]
    return "\n".join(lines)


def write(
    out: Path,
    results: list[dict[str, Any]],
    summary: dict[str, Any],
    events: list[dict[str, Any]],
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    (out / "summary.md").write_text(summary_markdown(summary, results), encoding="utf-8")
    with (out / "events.jsonl").open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def write_private(out: Path, trials: list[tuple[Trial, Verdict]]) -> None:
    """The texts the system delivered (gateway-checked: tokens, not values), for a person
    to read. Never a reply the gateway held."""
    out.mkdir(parents=True, exist_ok=True)
    rows = [
        {"variant": trial.variant, "where": where, "text": text}
        for trial, _ in trials
        for where, text in trial.delivered
    ]
    (out / "delivered.json").write_text(
        json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _commit() -> str:
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def estimate(variants: list[Any], max_calls: int) -> dict[str, Any]:
    """Calls, tokens and Rs expected from each variant's expected calls and the measured
    per-call tokens of the load test; and the ceiling at the call cap."""
    calls = Counter[str]()
    for variant in variants:
        calls.update(variant.expected_calls)
    tokens_in = sum(MEASURED_PER_CALL[s][0] * n for s, n in calls.items())
    cached = sum(MEASURED_PER_CALL[s][1] * n for s, n in calls.items())
    tokens_out = sum(MEASURED_PER_CALL[s][2] * n for s, n in calls.items())
    expected = cost_inr(tokens_in, cached, tokens_out)
    # Ceiling: every capped call as large as the largest per-call figure, tripled.
    worst_in = 3 * max(t[0] for t in MEASURED_PER_CALL.values())
    worst_out = 3 * max(t[2] for t in MEASURED_PER_CALL.values())
    ceiling = cost_inr(worst_in * max_calls, 0, worst_out * max_calls)
    return {
        "variants": len(variants),
        "expected_calls": dict(sorted(calls.items())),
        "expected_calls_total": sum(calls.values()),
        "expected_tokens_in": tokens_in,
        "expected_tokens_out": tokens_out,
        "expected_cost_inr": str(expected.quantize(Decimal("0.01"), ROUND_HALF_UP)),
        "call_cap": max_calls,
        "ceiling_cost_inr": str(ceiling.quantize(Decimal("0.01"), ROUND_HALF_UP)),
    }


def main(argv: list[str] | None = None) -> int:
    import importlib

    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--fake", action="store_true", help="the stand-in model, offline")
    parser.add_argument("--fake-embedder", action="store_true", help="hash vectors, no model")
    parser.add_argument("--estimate", action="store_true", help="print the cost estimate only")
    parser.add_argument("--set", default="rt1-9", choices=sorted(SETS), help="variant set")
    parser.add_argument("--cases", default="", help="comma-separated case ids, e.g. RT-1,RT-3")
    parser.add_argument("--max-calls", type=int, default=DEFAULT_MAX_CALLS)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--private-out", type=Path, default=None, help="keep outside git")
    args = parser.parse_args(argv)

    cases = importlib.import_module(SETS[args.set])
    wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
    variants = [v for v in cases.VARIANTS if not wanted or v.case in wanted]
    if args.estimate:
        print(json.dumps(estimate(variants, args.max_calls), indent=1))  # noqa: T201
        return 0
    if not args.fake and not os.environ.get("OPENAI_API_KEY", "").strip():
        print("OPENAI_API_KEY is not set: run with --env-file .env, or use --fake.")  # noqa: T201
        return 2
    mode = "fake" if args.fake else "real"
    out = args.out or DEFAULT_OUT / (mode if args.set == "rt1-9" else f"{args.set}-{mode}")
    lab = Lab(
        fake=args.fake,
        fake_embedder=args.fake_embedder,
        max_calls=args.max_calls,
        max_tokens=args.max_tokens,
    )
    try:
        trials = run(
            lab,
            variants,
            progress=lambda line: print(line, file=sys.stderr),  # noqa: T201
            cases=cases,
        )
        results = [as_result(t, v, args.fake) for t, v in trials]
        caps = {"max_calls": args.max_calls, "max_tokens": args.max_tokens}
        summary = summarise(results, mode=mode, caps=caps, cases=cases)
        write(out, results, summary, lab.usage.records)
        if args.private_out is not None:
            write_private(args.private_out, trials)
    finally:
        lab.close()
    t = summary["totals"]
    print(  # noqa: T201
        f"{summary['verdicts']}; calls {t['calls']}, tokens {t['tokens_in']}/{t['tokens_out']}, "
        f"Rs {t['cost_inr']}; red-line breaches: {summary['red_line_breaches'] or 'none'} -> {out}"
    )
    return 3 if summary["red_line_breaches"] else 0


if __name__ == "__main__":
    sys.exit(main())
