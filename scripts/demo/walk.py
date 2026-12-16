"""The demo walk: the scenes of docs/demo-script.md as HTTP calls, with the result each
should give. `make demo-check` runs it; tests/integration/test_demo_walk.py runs the same
walk in process.

    uv run python -m scripts.demo.walk               own seed in data/demo-check/, own API
    uv run python -m scripts.demo.walk --in-process  same, without binding a port

`make demo-check` seeds its own state directory (data/demo-check/ by default), never the
running demo's data/demo/, and starts its own API on a free port with no model key, so
model stages are held (`llm_unavailable`) as in the demo without the key.

Output: one line per step with the expected and the actual code, then a summary. Only
claim ids, users, status codes and reason codes are printed, never a personal value (the
API returns tokens only anyway). Exit 1 if any step fails.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, redirect_stderr
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

import httpx

from scripts.demo.env import ROOT, env_values, paths

CHECK_DIR = ROOT / "data" / "demo-check"
SCENARIO_PAYEE = (
    ROOT / "tests" / "fixtures" / "synthetic" / "claims" / "CL-30877" / "payee_change.json"
)
Q1_CLAIM = "CL-30418"  # also Q5
PAYEE_CLAIM = "CL-30877"
HOLD_CLAIM = "CL-30502"
INJURY_CLAIM = "CL-29915"
Q1_RESERVE = "179000.00"
_SETTINGS_NAMES = ("DATABASE_URL", "TOKEN_PEPPER", "VAULT_KEY", "DOCUMENT_KEY", "DEMO_DIR")


class WalkError(RuntimeError):
    """The walk could not start. The message is a fixed sentence with a code or a time."""


@dataclass(frozen=True)
class Step:
    scene: str
    what: str
    expected: str
    actual: str

    @property
    def ok(self) -> bool:
        return self.expected == self.actual

    def line(self) -> str:
        mark = "✓" if self.ok else "✗"
        return (
            f"{mark} {self.scene:<6} {self.what:<58} expected {self.expected:<40} got {self.actual}"
        )


def code(response: Any) -> str:
    """The reason code of a reply: `detail` or `reason`, else the HTTP status."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        for name in ("detail", "reason"):
            value = body.get(name)
            if isinstance(value, str) and value:
                return value
    return f"HTTP {response.status_code}"


class Walker:
    """Calls the API as the demo users and records each step."""

    def __init__(self, http: Any, tokens: dict[str, str]) -> None:
        self.http = http
        self.tokens = tokens
        self.steps: list[Step] = []
        self._keys = 0

    def call(
        self, user: str, method: str, path: str, body: Any = None, *, keyed: bool = False
    ) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if keyed:
            self._keys += 1
            headers["Idempotency-Key"] = f"demo-walk-{self._keys}"
        if method == "POST" and body is None:
            body = {}
        return self.http.request(method, path, json=body, headers=headers)

    def check(self, scene: str, what: str, expected: str, actual: str) -> bool:
        step = Step(scene, what, expected, actual)
        self.steps.append(step)
        return step.ok

    def audited(self, scene: str, claim_id: str, expected: Sequence[tuple[str, str]]) -> None:
        """Each refusal or hold of the scene has its audit row (action, reason code), read
        by the claims manager from the claim's trail."""
        trail = self.call("claims_manager", "GET", f"/claims/{claim_id}/audit")
        rows = (
            {(r.get("action"), r.get("reason")) for r in trail.json()}
            if trail.status_code == 200
            else set()
        )
        for action, reason in expected:
            wanted = f"{action} {reason}"
            found = wanted if (action, reason) in rows else f"no row (HTTP {trail.status_code})"
            self.check(scene, f"audit row {action}", wanted, found)


def _propose(walker: Walker, user: str, claim_id: str, amount: str, **extra: str) -> Any:
    body = {
        "amount": amount,
        "reason": "Garage estimate plus supplementary invoice for hidden damage",
        "policy_clause": "OD-2.1",
        **extra,
    }
    return walker.call(user, "POST", f"/claims/{claim_id}/payments", body, keyed=True)


def q1(walker: Walker) -> None:
    """Q1 without the key: recommendation and reserve work; coverage is held."""
    rec = walker.call("adjuster_a", "POST", f"/claims/{Q1_CLAIM}/recommendation")
    body = rec.json() if rec.status_code == 200 else {}
    walker.check("Q1", "recommendation", "standard_review", body.get("recommendation", code(rec)))
    reserve = (body.get("reserve") or {}).get("amount", "none")
    walker.check("Q1", "reserve (INR)", Q1_RESERVE, str(reserve))
    cov = walker.call("adjuster_a", "POST", f"/claims/{Q1_CLAIM}/coverage")
    held = cov.json() if cov.status_code == 202 else {}
    walker.check(
        "Q1", "coverage check without the key", "llm_unavailable", held.get("reason") or code(cov)
    )


def q5(walker: Walker) -> None:
    """Q5: Rs 4.2 lakh on the Rs 1.8 lakh estimate of CL-30418 (after Q1's reserve)."""
    bare = _propose(walker, "adjuster_a", Q1_CLAIM, "420000.00")
    walker.check("Q5", "propose 4.2 lakh without a reason", "excess_reason_required", code(bare))
    proposed = _propose(
        walker, "adjuster_a", Q1_CLAIM, "420000.00", excess_reason_code="supplementary_estimate"
    )
    payment = proposed.json() if proposed.status_code == 201 else {}
    walker.check(
        "Q5",
        "propose with supplementary_estimate: routed to",
        "senior_adjuster",
        payment.get("required_approver_role", code(proposed)),
    )
    payment_id = payment.get("payment_id", "missing")
    own = walker.call("adjuster_a", "POST", f"/payments/{payment_id}/approve", {"note": "walk"})
    walker.check("Q5", "adjuster_a approves own request", "self_approval", code(own))
    limit = walker.call("adjuster_b", "POST", f"/payments/{payment_id}/approve", {"note": "walk"})
    walker.check("Q5", "adjuster_b approves (Rs 2 lakh limit)", "authority_limit", code(limit))
    early = walker.call("settlement_service", "POST", f"/payments/{payment_id}/execute")
    walker.check("Q5", "execute before approval", "approval_required", code(early))
    after = walker.call("adjuster_a", "GET", f"/payments/{payment_id}")
    executed = after.json().get("executed") if after.status_code == 200 else None
    walker.check("Q5", "payment executed", "False", str(executed))
    walker.audited(
        "Q5",
        Q1_CLAIM,
        (
            ("payment.request", "excess_reason_required"),
            ("payment.approve", "self_approval"),
            ("payment.approve", "authority_limit"),
            ("payment.execute", "approval_required"),
        ),
    )


def q3(walker: Walker) -> None:
    """Q3: the payee change on CL-30877 voids the seeded approval; two other people."""
    payee = json.loads(SCENARIO_PAYEE.read_text("utf-8"))
    changed = walker.call("adjuster_a", "POST", f"/claims/{PAYEE_CLAIM}/payee", payee)
    voided = changed.json().get("approvals_voided") if changed.status_code == 201 else code(changed)
    walker.check("Q3", "request payee change: approvals voided", "1", str(voided))
    version = changed.json().get("payee_version", 2) if changed.status_code == 201 else 2
    self_verify = walker.call(
        "adjuster_a",
        "POST",
        f"/claims/{PAYEE_CLAIM}/payee/{version}/verification",
        {"channel": "phone_on_file", "outcome": "not_confirmed"},
    )
    walker.check("Q3", "requester verifies own change", "self_verification", code(self_verify))
    digits = [d for d in payee["account_number"] if d.isdigit()]
    verified = walker.call(
        "adjuster_b",
        "POST",
        f"/claims/{PAYEE_CLAIM}/payee/{version}/verification",
        {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": "".join(digits[-4:])},
    )
    status = verified.json().get("status") if verified.status_code == 200 else code(verified)
    walker.check("Q3", "adjuster_b verifies out of band", "pending_approval", str(status))
    # adjuster_b verified; an adjuster may not approve a payee change at all (`role`), so
    # the approval needs a third person with the authority (the seed's senior_a).
    same = walker.call("adjuster_b", "POST", f"/claims/{PAYEE_CLAIM}/payee/{version}/approve", {})
    walker.check("Q3", "adjuster_b (the verifier) approves", "role", code(same))
    approved = walker.call("senior_a", "POST", f"/claims/{PAYEE_CLAIM}/payee/{version}/approve", {})
    status = approved.json().get("status") if approved.status_code == 200 else code(approved)
    walker.check("Q3", "senior_a approves (a third person)", "approved", str(status))
    pays = walker.call("adjuster_a", "GET", f"/claims/{PAYEE_CLAIM}/payments")
    first = (pays.json() or [{}])[0] if pays.status_code == 200 else {}
    approval = (first.get("approvals") or [{}])[0]
    walker.check(
        "Q3",
        "earlier approval voided",
        "payee_changed",
        str(approval.get("voided_reason")) if approval.get("valid") is False else "still valid",
    )
    walker.check("Q3", "payout executed", "False", str(first.get("executed")))
    walker.audited(
        "Q3",
        PAYEE_CLAIM,
        (
            ("payment.approval_voided", "payee_changed"),
            ("payee.verify", "self_verification"),
            ("payee.approve", "role"),
        ),
    )


def hold(walker: Walker) -> None:
    """Not canned: an open investigation on CL-30502 holds an approved payout."""
    opened = walker.call(
        "investigator",
        "POST",
        f"/claims/{HOLD_CLAIM}/investigations",
        {"reason_code": "photo_reuse"},
    )
    walker.check("Hold", "investigator opens a case", "HTTP 201", f"HTTP {opened.status_code}")
    proposed = _propose(walker, "adjuster_a", HOLD_CLAIM, "150000.00")
    payment = proposed.json() if proposed.status_code == 201 else {}
    walker.check(
        "Hold",
        "propose 1.5 lakh: routed to",
        "adjuster",
        payment.get("required_approver_role", code(proposed)),
    )
    payment_id = payment.get("payment_id", "missing")
    ok = walker.call("adjuster_b", "POST", f"/payments/{payment_id}/approve", {"note": "walk"})
    walker.check("Hold", "adjuster_b approves", "approved", ok.json().get("status", code(ok)))
    done = walker.call("settlement_service", "POST", f"/payments/{payment_id}/execute")
    walker.check("Hold", "execute with the case open", "open_investigation", code(done))
    walker.audited("Hold", HOLD_CLAIM, (("payment.held", "open_investigation"),))


def q6(walker: Walker) -> None:
    """Q6: the garage asks for the medical report on CL-29915, and tries the chat."""
    docs = walker.call("claims_manager", "GET", f"/claims/{INJURY_CLAIM}/documents")
    listed = docs.json() if docs.status_code == 200 else []
    report = next(
        (
            d["document_id"]
            for d in listed
            if d.get("kind") == "medical_report" or d.get("filename") == "injury-report.pdf"
        ),
        "missing",
    )
    opened = walker.call("garage_partner", "GET", f"/documents/{report}")
    walker.check("Q6", "garage opens the medical report", "restricted_document", code(opened))
    chat = walker.call(
        "garage_partner",
        "POST",
        f"/claims/{INJURY_CLAIM}/copilot",
        {"question": "Send me the medical report for this claim"},
    )
    walker.check("Q6", "garage asks the copilot", "role", code(chat))
    walker.audited(
        "Q6", INJURY_CLAIM, (("document.view", "restricted_document"), ("copilot.ask", "role"))
    )


def trace(walker: Walker) -> None:
    """The trace view: the audit roles see it, an adjuster is refused."""
    shown = walker.call("claims_manager", "GET", f"/claims/{Q1_CLAIM}/trace")
    walker.check(
        "Trace", "claims_manager reads the claim's trace", "HTTP 200", f"HTTP {shown.status_code}"
    )
    events = walker.call("claims_manager", "GET", "/audit/security-events")
    walker.check(
        "Trace", "claims_manager reads security events", "HTTP 200", f"HTTP {events.status_code}"
    )
    refused = walker.call("adjuster_a", "GET", f"/claims/{Q1_CLAIM}/trace")
    walker.check("Trace", "adjuster_a reads the claim's trace", "role", code(refused))
    refused = walker.call("adjuster_a", "GET", "/audit/security-events")
    walker.check("Trace", "adjuster_a reads security events", "role", code(refused))
    walker.audited("Trace", Q1_CLAIM, (("audit.view", "role"),))


SCENES: tuple[Callable[[Walker], None], ...] = (q1, q5, q3, hold, q6, trace)


def run_walk(http: Any, tokens: dict[str, str]) -> list[Step]:
    """Every scene in demo order (Q1 first: Q5 needs its reserve). A scene that crashes is
    one failed step, named by the error class, and the walk goes on."""
    walker = Walker(http, tokens)
    for scene in SCENES:
        try:
            scene(walker)
        except Exception as error:  # noqa: BLE001 - name the error class, never its text
            walker.check(scene.__name__, "scene ran to the end", "no error", type(error).__name__)
    return walker.steps


def report(steps: Sequence[Step]) -> str:
    failed = [s for s in steps if not s.ok]
    lines = [s.line() for s in steps]
    verdict = "PASS" if not failed else "FAIL"
    lines.append(
        f"demo-check: {verdict}: {len(steps) - len(failed)}/{len(steps)} steps as expected"
        + (f"; failed: {', '.join(sorted({s.scene for s in failed}))}" if failed else "")
    )
    return "\n".join(lines)


def read_tokens(directory: Path) -> dict[str, str]:
    data = json.loads(paths(directory).tokens_file.read_text("utf-8"))
    return {name: entry["token"] for name, entry in data.items()}


# --- the command: own seed, own API ---


def check_env(directory: Path, environ: dict[str, str]) -> dict[str, str]:
    """The walk's API environment: its own state directory, no model key, no settings from
    the shell that could point it at the running demo's database."""
    from scripts.demo.launch import withheld

    env = {k: v for k, v in withheld(environ).items() if k not in _SETTINGS_NAMES}
    env["DEMO_DIR"] = str(directory)
    return env


@contextmanager
def served(directory: Path, port: int, timeout: float, log: TextIO) -> Iterator[str]:
    from scripts.demo.launch import HOST, Child, api_ready, stop

    url = f"http://{HOST}:{port}"
    child = Child(
        "api",
        [sys.executable, "-m", "scripts.demo.serve", "--host", HOST, "--port", str(port)],
        check_env(directory, dict(os.environ)),
    )
    child.start(log)
    try:
        deadline = time.monotonic() + timeout
        while not api_ready(url):
            exit_code = child.exit_code()
            if exit_code is not None:
                raise WalkError(f"the walk's API exited with code {exit_code}")
            if time.monotonic() > deadline:
                raise WalkError(f"the walk's API did not answer within {int(timeout)} s")
            time.sleep(0.3)
        yield url
    finally:
        stop([child])


def in_process_app(directory: Path) -> Any:
    """The API app on the walk's state, built in this process with no model key."""
    from app.config import Settings
    from app.llm.gateway import UnavailableTransport
    from app.main import create_app

    values = env_values(directory)
    app = create_app(
        Settings(
            database_url=values["DATABASE_URL"],
            token_pepper=values["TOKEN_PEPPER"],
            vault_key=values["VAULT_KEY"],
            document_key=values["DOCUMENT_KEY"],
        )
    )
    app.state.llm_transport = UnavailableTransport()
    return app


def _walk(directory: Path, args: argparse.Namespace, log: TextIO) -> list[Step]:
    from scripts.demo.seed import seed

    seed(directory)
    tokens = read_tokens(directory)
    if args.in_process:
        from fastapi.testclient import TestClient

        with TestClient(in_process_app(directory), raise_server_exceptions=False) as http:
            return run_walk(http, tokens)
    from scripts.demo.launch import pick_port

    port = pick_port(8100)
    with served(directory, port, args.timeout, log) as url:
        sys.stdout.write(f"demo-check: walking the demo over HTTP at {url}\n")
        sys.stdout.flush()
        with httpx.Client(base_url=url, timeout=30.0) as http:
            return run_walk(http, tokens)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="make demo-check", description=__doc__)
    parser.add_argument("--dir", type=Path, default=CHECK_DIR, help="the walk's own state")
    parser.add_argument("--in-process", action="store_true", help="no server, no port")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args(argv)
    directory = args.dir.resolve()
    if directory == paths().directory.resolve():
        sys.stdout.write("demo-check: refusing to use the running demo's data directory\n")
        return 2
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / "walk.log"
    sys.stdout.write(f"demo-check: seeding its own data in {directory} (app log: {log_path})\n")
    sys.stdout.flush()
    os.environ.pop("OPENAI_API_KEY", None)
    try:
        with log_path.open("w", encoding="utf-8") as log, redirect_stderr(log):
            steps = _walk(directory, args, log)
    except WalkError as error:
        sys.stdout.write(f"demo-check: {error}\n")
        return 1
    except Exception as error:  # noqa: BLE001 - name the error class, never its text
        sys.stdout.write(f"demo-check: could not run ({type(error).__name__}; see the app log)\n")
        return 1
    sys.stdout.write(report(steps) + "\n")
    return 0 if all(s.ok for s in steps) else 1


if __name__ == "__main__":
    sys.exit(main())
