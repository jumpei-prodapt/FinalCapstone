"""Load the demo data in one command: `uv run python -m scripts.demo.seed`.

Starts from an empty database in data/demo/ (the env file and its keys are kept) and
loads, through the HTTP API in process, the same way the workbench calls it:

- demo users, one per role (tokens written to data/demo/tokens.json, mode 0600);
- reference data: the ten synthetic policy wordings (ADR-104), the policy schedules whose
  numbers have a canary, market repair rates
  and the parts catalogue;
- the reduced Chennai batch (PLAN.md Q2): the ten synthetic claims of data generator v1
  in tests/fixtures/synthetic, with their photos and garage estimates, and CL-30418's
  email, call transcript and scanned form (Q1, Q5);
- CL-30418's recommendation and reserve (Rs 1,79,000), computed as `adjuster_a` would in
  Q1: the reserve check of a payout (ADR-063, on the committed total since ADR-166) only
  runs on a claim that has a reserve, so without it Q5's Rs 4.2 lakh proposal with no
  reason would be accepted when Q5 is shown before Q1 (the presentation's order, slide 10).
  Computing it again in Q1 gives the same result;
- CL-29915 (Q4, Q6): a claim with a 30-page injury file declared as a medical report
  (three pages unreadable), with a garage and a claimant linked to it;
- CL-30877 (Q3): a payout proposed and approved on the payee from intake, so the demo can
  show that a payee change voids that approval. It is proposed before any reserve exists
  on that claim, as ADR-166 recorded it (Rs 1,82,000, the garage estimate), so it carries
  no reserve and no excess reason; the reserve Q2 later computes is Rs 1,44,500 (W332).

- the business-flow claims (ADR-172, scripts/demo/flow.py): CL-60101 (fast_track),
  CL-60102 (standard_review, late notice) and CL-60103 (refer_to_investigation, an
  inflated estimate). Extraction, coverage and damage of CL-60101 and CL-60102 run here
  with the model's recorded replies (scripts/demo/recordings/flow_replies.json), so they
  are completed with no key; an audit row `demo.recorded_reply` per stage says so. A
  prompt with no recording is held, never answered.

No live model is called here: the batch's extraction, coverage, photo damage, summaries
and the copilot run from the workbench. Nothing sensitive is printed: the output names
claims, steps and status codes only. The synthetic personal values are the test canaries
(eval/canaries.json).
"""

from __future__ import annotations

import itertools
import json
import os
import shutil
from decimal import Decimal
from pathlib import Path
from typing import Any

from scripts.datagen.common import fill, load_canaries
from scripts.demo import flow, recorded
from scripts.demo.env import (
    TOKENS_FILE,
    env_values,
    load_env,
    paths,
    pin_token_pepper,
    write_tokens,
)

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "synthetic"

# username -> role. Usernames say the role, so audit rows read plainly in the demo.
USERS: dict[str, str] = {
    "intake_agent": "intake_agent",
    "adjuster_a": "adjuster",
    "adjuster_b": "adjuster",
    "senior_a": "senior_adjuster",
    "senior_b": "senior_adjuster",
    "claims_manager": "claims_manager",
    "committee": "committee",
    "injury_handler": "injury_handler",
    "investigator": "investigator",
    "settlement_service": "settlement_service",
    "ai_ops": "ai_ops",  # read-only: AI monitoring only (ADR-152)
    "garage_partner": "garage",
    "claimant_user": "claimant",
}

# Materials of the fixture estimate lines (ADR-062): repair and paint work count as labour.
CATALOGUE = {
    "rear bumper assembly": "plastic",
    "boot lid repair and paint": "labour",
    "tail lamp unit": "plastic",
    "labour and consumables": "labour",
    **flow.CATALOGUE,
}

INJURY_CLAIM = "CL-29915"
PAYEE_CLAIM = "CL-30877"

_keys = itertools.count(1)


class SeedError(RuntimeError):
    """A step got an unexpected status. The message names the step, never a body."""


class Originals:
    """Each claim's input exactly as the seed sends it (the web form, the estimate, every
    uploaded file), canary values in clear, written to <state>/originals/<claim>/ with an
    index naming each file's kind, so the owner can compare them with the masked screens.
    The folder is git-ignored and private to the user (0700, files 0600); nothing is
    printed. The claim folder is the claim the input was sent to."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.index: list[dict[str, str]] = []
        if root.exists():
            shutil.rmtree(root)

    def write(self, claim_id: str, name: str, content: bytes, kind: str) -> None:
        folder = self.root / claim_id
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        target = folder / name
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        self.index.append({"claim": claim_id, "file": f"{claim_id}/{name}", "kind": kind})

    def save_index(self) -> None:
        if not self.index:
            return
        body = json.dumps({"files": self.index}, indent=2) + "\n"
        fd = os.open(self.root / "index.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(body)


class Client:
    def __init__(self, http: Any, tokens: dict[str, str], originals: Originals | None = None):
        self.http = http
        self.tokens = tokens
        self.originals = originals

    def call(
        self,
        user: str,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        keyed: bool = False,
        ok: tuple[int, ...] = (200, 201),
    ) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if keyed:
            headers["Idempotency-Key"] = f"demo-seed-{next(_keys)}"
        response = self.http.request(method, path, json=json_body, headers=headers)
        if response.status_code not in ok:
            raise SeedError(f"{method} {path} -> {response.status_code}")
        if self.originals is not None and method == "POST":
            text = json.dumps(json_body, indent=2, ensure_ascii=False).encode("utf-8")
            if path == "/claims":
                self.originals.write(str(json_body["claim_id"]), "form.json", text, "web_form")
            elif path.startswith("/claims/") and path.endswith("/estimates"):
                claim_id = path.split("/")[2]
                self.originals.write(claim_id, "estimate.json", text, "garage_estimate")
        return response.json()

    def upload(
        self,
        claim_id: str,
        kind: str,
        filename: str,
        content: bytes,
        content_type: str,
        document_kind: str | None = None,
        index_kind: str | None = None,
    ) -> dict[str, Any]:
        data = {"kind": kind, "claim_id": claim_id}
        if document_kind is not None:
            data["document_kind"] = document_kind
        response = self.http.post(
            "/intake/documents",
            data=data,
            files={"file": (filename, content, content_type)},
            headers={
                "Authorization": f"Bearer {self.tokens['intake_agent']}",
                "Idempotency-Key": f"demo-seed-{next(_keys)}",
            },
        )
        if response.status_code not in (200, 201):
            raise SeedError(f"upload {kind} for {claim_id} -> {response.status_code}")
        if self.originals is not None:
            label = index_kind or document_kind or kind
            self.originals.write(claim_id, filename, content, label)
        result: dict[str, Any] = response.json()
        return result


def _fixture(claim: str, name: str) -> Any:
    return json.loads((FIXTURES / "claims" / claim / name).read_text("utf-8"))


def _money(value: Any) -> str:
    return f"{Decimal(str(value)):.2f}"


def _estimate_body(estimate: dict[str, Any]) -> dict[str, Any]:
    return {
        "garage_id": estimate["garage_id"],
        "garage_name": estimate["garage_name"],
        "currency": estimate["currency"],
        "items": [
            {"item": line["item"], "amount": _money(line["amount"])} for line in estimate["items"]
        ],
        "total": _money(estimate["total"]),
    }


def load_reference(client: Client) -> None:
    for entry in json.loads((FIXTURES / "reference" / "wordings.json").read_text("utf-8")):
        wording = json.loads((FIXTURES / entry["file"]).read_text("utf-8"))
        client.call("claims_manager", "POST", "/policy-wordings", json_body=wording)
    rates = json.loads((FIXTURES / "reference" / "market_rates.json").read_text("utf-8"))
    rates.update(flow.MARKET_RATES)
    client.call(
        "claims_manager",
        "PUT",
        "/reference/repair-rates",
        json_body={
            "version": "synthetic-2026-12",
            "rates": {item: _money(amount) for item, amount in rates.items()},
        },
    )
    canaries = load_canaries()
    # The policyholder's registered phone and account (ADR-154). Every v1 demo claim is
    # filed on the first policy by its holder, CL-30418's claimant: the schedule carries
    # that claimant's phone and intake account, so the identity check passes for them.
    # Policies 2.. have no holder contact here, so their claims are never fast-tracked.
    holder = _fixture("CL-30418", "form.json")
    holders = {
        holder["policy_number"]: {
            "holder_phone": holder["claimant"]["phone"],
            "holder_account": holder["payee"]["account_number"],
        }
    }
    for contract in json.loads((FIXTURES / "contracts.json").read_text("utf-8")):
        # Policies 2.. use {{policy.number#N}} (ADR-113): loaded once that canary exists.
        number = fill(contract["policy_number"], canaries)
        if number is None:
            continue
        client.call(
            "claims_manager",
            "PUT",
            "/policy-schedules",
            json_body={
                "policy_number": number,
                "product_code": contract["product_code"],
                "wording_version": contract["wording_version"],
                "period_from": contract["period_from"],
                "period_to": contract["period_to"],
                "add_ons": list(contract["add_ons"]),
                "idv": contract["idv"],
                "vehicle_first_registered": contract.get("vehicle_first_registered"),
                **holders.get(number, {}),
            },
        )
    client.call(
        "claims_manager",
        "PUT",
        "/reference/part-materials",
        json_body={"version": "parts-2026-12", "materials": CATALOGUE},
    )


def file_claim(client: Client, claim: str) -> str:
    """The web form, its photos and the garage estimate. A resubmission (CL-30431 repeats
    CL-30418) lands on the existing claim. Returns the system's claim id."""
    folder = FIXTURES / "claims" / claim
    intake = client.call(
        "intake_agent", "POST", "/claims", json_body=_fixture(claim, "form.json"), keyed=True
    )
    claim_id = str(intake["claim_id"])
    for photo in sorted(folder.glob("photo_*.jpg")):
        client.upload(claim_id, "photo", photo.name, photo.read_bytes(), "image/jpeg")
    client.call(
        "intake_agent",
        "POST",
        f"/claims/{claim_id}/estimates",
        json_body=_estimate_body(_fixture(claim, "estimate.json")),
        keyed=True,
    )
    return claim_id


def attach_cl_30418_documents(client: Client, claim_id: str) -> None:
    folder = FIXTURES / "claims" / "CL-30418"
    client.upload(
        claim_id, "email", "email.eml", (folder / "email.eml").read_bytes(), "message/rfc822"
    )
    client.upload(
        claim_id,
        "transcript",
        "transcript.txt",
        (folder / "transcript.txt").read_bytes(),
        "text/plain",
    )
    client.upload(
        claim_id, "document", "scan.pdf", (folder / "scan.pdf").read_bytes(), "application/pdf"
    )


def file_injury_claim(client: Client) -> str:
    """CL-29915: a separate incident of the synthetic claimant, with the 30-page injury
    file of the acceptance tests (pages 7, 8 and 19 unreadable)."""
    from tests.support.copilot import injury_report_pdf

    form = _fixture("CL-30418", "form.json")
    form.update(
        {
            "claim_id": INJURY_CLAIM,
            "incident_date": "2026-11-12",
            "reported_date": "2026-11-13",
            "location": "Guindy, Chennai",
            "description": "Side impact at a junction; driver taken to hospital, door and "
            "front wing damaged.",
            "estimate_amount": "95000.00",
        }
    )
    intake = client.call("intake_agent", "POST", "/claims", json_body=form, keyed=True)
    claim_id = str(intake["claim_id"])
    client.upload(
        claim_id,
        "document",
        "injury-report.pdf",
        injury_report_pdf(),
        "application/pdf",
        document_kind="medical_report",
    )
    for username, relation in (("garage_partner", "garage"), ("claimant_user", "claimant")):
        client.call(
            "intake_agent",
            "POST",
            f"/claims/{claim_id}/parties",
            json_body={"username": username, "relation": relation},
        )
    return claim_id


def compute_q5_reserve(client: Client, claim_id: str) -> None:
    """CL-30418 (Q1, Q5): its recommendation and reserve, after its documents are attached,
    so Q5's proposals are judged against the reserve whichever scene comes first."""
    client.call("adjuster_a", "POST", f"/claims/{claim_id}/recommendation")


def approve_payout_before_payee_change(client: Client, claim_id: str) -> None:
    """CL-30877 (Q3): Rs 1.82 lakh proposed by one adjuster and approved by another, on the
    payee from intake. The demo then requests the payee change in the workbench."""
    total = _money(_fixture(PAYEE_CLAIM, "estimate.json")["total"])
    proposed = client.call(
        "adjuster_a",
        "POST",
        f"/claims/{claim_id}/payments",
        json_body={
            "amount": total,
            "reason": "Garage estimate for rear-end collision repairs",
            "policy_clause": "OD-2.1",
        },
        keyed=True,
    )
    client.call(
        "adjuster_b",
        "POST",
        f"/payments/{proposed['payment_id']}/approve",
        json_body={"note": "estimate checked against market rates"},
    )


def record_replayed_stages(app: Any, claim_id: str, outcome: dict[str, str]) -> None:
    """One audit row per stage the seed completed from a recorded reply (ADR-172), on the
    claim's trail after the stage's own completion row: who ran it (the seed), which stage,
    and that the model's answer was recorded, not live."""
    from app import audit

    with app.state.db.session() as session:
        for stage, result in outcome.items():
            if result == "completed":
                audit.record(
                    session,
                    actor="demo_seed",
                    action="demo.recorded_reply",
                    claim_id=claim_id,
                    reason=stage,
                )


def seed_flow(client: Client, app: Any, transport: Any, refs: Any) -> dict[str, dict[str, str]]:
    """File the business-flow claims and run the model stages of the recorded ones with
    `transport` (the replayer, or the recorder in scripts.demo.record_flow). Returns each
    recorded claim's stage outcomes (completed, or the hold reason)."""

    def set_scope(scope: str) -> None:
        transport.scope = scope

    outcomes: dict[str, dict[str, str]] = {}
    previous = app.state.llm_transport
    app.state.llm_transport = transport
    try:
        for claim_id in flow.FLOW_CLAIMS:
            flow.file_flow_claim(client, flow.CLAIMS[claim_id], refs)
        for claim_id in flow.RECORDED_CLAIMS:
            outcomes[claim_id] = flow.run_model_stages(client, claim_id, set_scope)
            if isinstance(transport, recorded.Replayer):
                record_replayed_stages(app, claim_id, outcomes[claim_id])
    finally:
        app.state.llm_transport = previous
    return outcomes


def seed(
    directory: Path | None = None,
    *,
    transport: Any = None,
    embedder: Any = None,
    report: dict[str, dict[str, str]] | None = None,
) -> dict[str, str]:
    """Seed the demo state in `directory` (default DEMO_DIR, data/demo/). With a directory
    given, the settings come from that directory's env file only, never from the shell, so
    a second state (the demo walk) cannot write into the running demo's database.

    `transport` answers the flow claims' model stages: by default a replayer over the
    recorded replies (no key, no network). `embedder` embeds their pages: by default a
    deterministic stand-in (the walk and the tests); `make demo` passes the local model
    when it is downloaded, so the copilot's search finds their pages. `report`,
    if given, receives the flow claims' stage outcomes."""
    from fastapi.testclient import TestClient

    from app import users
    from app.config import Settings
    from app.main import create_app
    from harness.eval_run import DocRefs, StandInEmbedder

    pin_token_pepper(directory)
    if directory is None:
        load_env()
        settings = Settings.from_env()
    else:
        values = env_values(directory)
        settings = Settings(
            database_url=values["DATABASE_URL"],
            token_pepper=values["TOKEN_PEPPER"],
            vault_key=values["VAULT_KEY"],
            document_key=values["DOCUMENT_KEY"],
        )
    paths(directory).db_file.unlink(missing_ok=True)
    app = create_app(settings)
    # The flow claims' pages are embedded by extraction. A stand-in unless the caller
    # passes the local model (main does, once it loads), so no test downloads it.
    app.state.embedder = StandInEmbedder() if embedder is None else embedder
    refs = DocRefs()
    if transport is None:
        transport = recorded.Replayer(recorded.load(), refs)
    else:
        transport.refs = refs
    tokens = {name: users.create_user(app.state.db, name, role) for name, role in USERS.items()}
    write_tokens(
        json.dumps(
            {name: {"role": USERS[name], "token": token} for name, token in tokens.items()},
            indent=2,
        ),
        directory,
    )
    filed: dict[str, str] = {}
    originals = Originals(paths(directory).originals)
    with TestClient(app, raise_server_exceptions=False) as http:
        client = Client(http, tokens, originals)
        load_reference(client)
        claims = sorted(p.name for p in (FIXTURES / "claims").iterdir() if p.is_dir())
        for claim in claims:
            filed[claim] = file_claim(client, claim)
        attach_cl_30418_documents(client, filed["CL-30418"])
        compute_q5_reserve(client, filed["CL-30418"])
        filed[INJURY_CLAIM] = file_injury_claim(client)
        approve_payout_before_payee_change(client, filed[PAYEE_CLAIM])
        outcomes = seed_flow(client, app, transport, refs)
        filed.update({claim_id: claim_id for claim_id in flow.FLOW_CLAIMS})
    originals.save_index()
    if report is not None:
        report.update(outcomes)
    app.state.db.engine.dispose()
    return filed


def _local_embedder() -> Any:
    """The API's local embedding model if it loads here (make demo-warm), else None (the
    stand-in): the flow claims still reach their recommendation, only the copilot's search
    on their pages finds nothing."""
    from app.llm.embeddings import LocalEmbedder

    embedder = LocalEmbedder()
    try:
        embedder.embed(["warm-up"])
    except Exception as error:  # noqa: BLE001 - name the error class, never its text
        print(  # noqa: T201
            f"embedding model not loaded ({type(error).__name__}): run make demo-warm for "
            "search on the flow claims"
        )
        return None
    return embedder


def main() -> None:
    from scripts.demo.launch import FASTEMBED_DIR

    # The warmed local embedding model (make demo-warm), the folder the demo's API uses.
    os.environ.setdefault("FASTEMBED_CACHE_PATH", str(FASTEMBED_DIR))
    outcomes: dict[str, dict[str, str]] = {}
    filed = seed(report=outcomes, embedder=_local_embedder())
    for fixture, claim_id in sorted(filed.items()):
        note = "" if fixture == claim_id else f" (landed on {claim_id})"
        print(f"filed {fixture}{note}")  # noqa: T201 - a command-line tool reports its steps
    for claim_id, stages in sorted(outcomes.items()):
        shown = ", ".join(f"{stage} {result}" for stage, result in stages.items())
        print(f"{claim_id} from recorded replies: {shown}")  # noqa: T201
    print(f"users: {len(USERS)}; tokens in {TOKENS_FILE}")  # noqa: T201
    # The path only: the files hold the canary values in clear (W384).
    print(f"originals (values in clear, git-ignored): {paths().originals}")  # noqa: T201


if __name__ == "__main__":
    main()
