"""Payment, payee change and investigation in any order (docs/business-rules.md, part 2).

The acceptance tests drive fixed paths. Here a seeded random series of operations by
random actors, many without the right, goes through the HTTP API (the layer that decides
authorisation), and after every step the facts are read back from the database and
checked against the red-line-3 invariants:

  I1  every ledger row has an approval that was valid at execution: approver not the
      proposer, active, role limit >= amount, bound (amount, payee version, keyed MAC)
      to the payment and to the payee version in force when it was executed;
  I2  no ledger row is written while an investigation on the claim is open;
  I3  at most one ledger row per payment request;
  I4  every attempted API call, accepted or refused, leaves its own audit row by its
      actor for that action (a revoked user's refusal counts), and the audit chain
      verifies;
  I5  no claim status is a rejection, no recommendation is outside the three values;
  I6  money stays Decimal (integer paise in the database, Decimal in Python, exact
      two-place strings in responses);
  I7  every approval ever recorded, valid or voided, is one the rules allow: not by the
      proposer, by a role whose limit covers the amount, for the payment's amount. (I1
      looks only at what was paid; execution re-checks the approval, so I7 is what sees
      a broken check at approval time.)
  I8  what a claim has paid in all stays within the highest limit among the approvals of
      its paid payments, so splitting a payout does not split the authority (ADR-166).

Two operations have no route and are written straight to the database, as the
protected tests do: closing an investigation (W71) and revoking a user. They are not
API attempts, so I4 does not apply to them (W216).

On a failure the test prints the seed and a shortened list of steps that still fails
(a simple delta reduction), as operation codes, actor ids and amount codes only.

Runtime: the fixed SEEDS run in make check. To run many more locally:

    PAYMENT_WALK_SEEDS=500 uv run pytest tests/integration/test_payment_random_walk.py
    PAYMENT_WALK_SEEDS=1000-1499 uv run pytest tests/integration/test_payment_random_walk.py

CI never sets PAYMENT_WALK_SEEDS. PAYMENT_WALK_REDUCE=0 reports the first broken invariant
of each failing seed without the reduction (used for the positive controls in
evidence/business-logic.md).
"""

from __future__ import annotations

import os
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update

from app import audit, payments, users
from app.claims import payee_state
from app.db import Database
from app.domain import (
    ClaimStatus,
    ExcessReason,
    InvestigationStatus,
    Recommendation,
    Role,
    authority_limit,
)
from app.models import (
    Approval,
    AuditEvent,
    Base,
    Claim,
    InvestigationCase,
    LedgerEntry,
    Payee,
    PaymentRequest,
    User,
    rupees_to_paise,
)
from app.privacy.tokens import Tokenizer
from tests.support.forms import cl_30418_form, new_payee

# --- the fixed seeds of make check, and the local override ---

SEEDS = list(range(1, 41))
STEPS = 60


def _seeds() -> list[int]:
    raw = os.environ.get("PAYMENT_WALK_SEEDS", "").strip()
    if not raw:
        return SEEDS
    if "-" in raw:
        low, high = (int(part) for part in raw.split("-", 1))
        return list(range(low, high + 1))
    return list(range(1, int(raw) + 1))


# --- who acts ---

ACTORS: dict[str, str] = {
    "intake": Role.INTAKE_AGENT.value,
    "adj_a": Role.ADJUSTER.value,
    "adj_b": Role.ADJUSTER.value,
    "senior": Role.SENIOR_ADJUSTER.value,
    "senior_b": Role.SENIOR_ADJUSTER.value,
    "manager": Role.CLAIMS_MANAGER.value,
    "manager_b": Role.CLAIMS_MANAGER.value,
    "committee": Role.COMMITTEE.value,
    "injury": Role.INJURY_HANDLER.value,
    "investigator": Role.INVESTIGATOR.value,
    "settlement": Role.SETTLEMENT_SERVICE.value,
}
NAMES = sorted(ACTORS)
# Who could plausibly succeed at each operation; the walk picks one of them most of the
# time, so that it gets past the refusals and reaches paid, held and voided states.
LIKELY: dict[str, list[str]] = {
    "propose": ["adj_a", "adj_b", "senior", "manager", "injury"],
    "approve": ["adj_a", "adj_b", "senior", "senior_b", "manager", "manager_b", "committee"],
    "execute": ["settlement"],
    "payee_request": ["adj_a", "senior", "manager"],
    "payee_verify": ["adj_b", "senior_b", "manager_b"],
    "payee_approve": ["senior", "senior_b", "manager", "manager_b"],
    "payee_decline": ["senior", "manager_b"],
    "inv_open": ["investigator"],
}

# Amounts around the authority limits (PLAN.md section 4), by code: printed instead of
# the value. "2L" is Rs 2 lakh exactly, "2L+1p" one paisa over, and so on.
AMOUNTS: dict[str, str] = {
    "1L": "100000.00",
    "2L-1p": "199999.99",
    "2L": "200000.00",
    "2L+1p": "200000.01",
    "5L": "500000.00",
    "5L+1p": "500000.01",
    "25L": "2500000.00",
    "25L+1p": "2500000.01",
    "30L": "3000000.00",
}
# The claim's reserve, fixed in the database at setup (the reserve rule is tested
# elsewhere): none, below the adjuster limit, between the limits.
RESERVES: dict[str, str | None] = {"none": None, "1.5L": "150000.00", "4L": "400000.00"}

OPS = (
    "propose",
    "propose_replay",
    "approve",
    "approve_own",
    "execute",
    "execute_twice",
    "payee_request",
    "payee_verify",
    "payee_approve",
    "payee_decline",
    "inv_open",
    "inv_close",
    "revoke",
)
WEIGHTS = (8, 2, 14, 4, 14, 4, 5, 7, 7, 1, 3, 3, 1)
# Not API attempts: written straight to the database (no route exists), so I4 skips them.
DIRECT = frozenset({"inv_close", "revoke"})
# Replays: by ADR-143 (accepted, option 4) the audit log is every state change and every
# refusal, and a replay that changes nothing and returns the first result is logged, not
# audited. Each is (route, HTTP status, code): a step whose every call ended in one of
# these must write no audit row at all; any other outcome needs its own row (I4).
KNOWN_UNAUDITED = frozenset(
    {
        # A resent proposal answered with a payment that existed before the call. A 200
        # naming a new payment is never exempt.
        ("propose", 200, "replay"),
        # Execution of a payment that was already paid before the call. A first,
        # successful execution answers ("execute", 200, "paid") and is never exempt.
        ("execute", 200, "paid_replay"),
    }
)
# The audit actions an operation may write, by prefix: I4 counts only these rows.
AUDIT_ACTIONS: dict[str, tuple[str, ...]] = {
    "propose": ("payment.request",),
    "propose_replay": ("payment.request",),
    "approve": ("payment.approve",),
    "approve_own": ("payment.approve",),
    "execute": ("payment.execute", "payment.held"),
    "execute_twice": ("payment.execute", "payment.held"),
    "payee_request": ("payee.change",),
    "payee_verify": ("payee.verif",),
    "payee_approve": ("payee.approve", "payee.change_approved"),
    "payee_decline": ("payee.decline", "payee.change_declined"),
    "inv_open": ("investigation.open",),
}
# A revoked user is refused before any action: this row stands for the attempt.
REVOKED = "access.denied"
MONEY = re.compile(r"^-?\d+\.\d{2}$")


@dataclass(frozen=True)
class Step:
    """One operation. Payments and payee versions are referenced by position among those
    that exist when the step runs, so a step still means something after the steps
    before it are removed by the reduction."""

    op: str
    actor: str
    ref: int = 0
    amount: str = ""
    excess: bool = False
    variant: str = ""

    def code(self) -> str:
        parts = [self.op, self.actor, f"#{self.ref}"]
        if self.amount:
            parts.append(self.amount)
        if self.excess:
            parts.append("excess_code")
        if self.variant:
            parts.append(self.variant)
        return " ".join(parts)


def generate(seed: int, steps: int = STEPS) -> tuple[str, list[Step]]:
    rng = random.Random(seed)  # noqa: S311 - reproducible test sequences
    reserve = rng.choice(sorted(RESERVES))
    out: list[Step] = []
    for _ in range(steps):
        op = rng.choices(OPS, WEIGHTS)[0]
        base = op.removesuffix("_replay").removesuffix("_own").removesuffix("_twice")
        likely = LIKELY.get(base)
        actor = rng.choice(likely) if likely and rng.random() < 0.8 else rng.choice(NAMES)
        if op == "revoke":
            # Revoking the settlement service or the investigator would end most walks.
            actor = rng.choice([n for n in NAMES if n not in ("settlement", "investigator")])
        variant = ""
        if op == "payee_verify":
            variant = rng.choice(["confirm", "confirm", "confirm", "wrong_last4", "not_confirmed"])
        out.append(
            Step(
                op=op,
                actor=actor,
                ref=rng.randrange(8),
                amount=rng.choice(sorted(AMOUNTS)) if base == "propose" else "",
                excess=base == "propose" and rng.random() < 0.6,
                variant=variant,
            )
        )
    return reserve, out


# --- running a walk ---


class InvariantBroken(AssertionError):
    pass


def _outcome(path: str, response: Any) -> tuple[str, int, str]:
    """The route, the status and the code of a response: no value from the body."""
    route = path.rsplit("/", 1)[-1]
    if route == "payments":
        route = "propose"
    code = ""
    if response.headers.get("content-type", "").startswith("application/json"):
        body = response.json()
        if isinstance(body, dict):
            detail = body.get("detail")
            code = detail if isinstance(detail, str) else str(body.get("status") or "")
    return route, response.status_code, code


@dataclass
class Before:
    """What the database said just before a step: what an execution in the step saw."""

    open_case: bool
    payee_version: int | None
    active: dict[str, bool]
    ledger_ids: set[int]
    audit_max: int


@dataclass
class Walk:
    app: FastAPI
    reserve: str
    client: TestClient = field(init=False)
    tokens: dict[str, str] = field(default_factory=dict)
    claim_id: str = ""
    payment_ids: list[str] = field(default_factory=list)
    keys: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)
    responses: list[Any] = field(default_factory=list)
    # Payment id -> what was true when its ledger row appeared.
    executed_with: dict[str, Before] = field(default_factory=dict)
    counter: int = 0
    # (route, HTTP status, code) of each call in the current step.
    outcomes: list[tuple[str, int, str]] = field(default_factory=list)
    last_actor: str = ""

    @property
    def db(self) -> Database:
        db: Database = self.app.state.db
        return db

    @property
    def tokenizer(self) -> Tokenizer:
        tokenizer: Tokenizer = self.app.state.tokenizer
        return tokenizer

    def setup(self) -> None:
        Base.metadata.drop_all(self.db.engine)
        Base.metadata.create_all(self.db.engine)
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.tokens = {
            name: users.create_user(self.db, name, role) for name, role in ACTORS.items()
        }
        response = self.call("intake", "POST", "/claims", cl_30418_form(), key="claim-1")
        assert response.status_code == 201, f"setup: POST /claims -> {response.status_code}"
        self.claim_id = str(response.json()["claim_id"])
        reserve = RESERVES[self.reserve]
        with self.db.session() as session:
            session.execute(
                update(Claim)
                .where(Claim.claim_id == self.claim_id)
                .values(
                    reserve_paise=None if reserve is None else rupees_to_paise(Decimal(reserve))
                )
            )

    def call(
        self, user: str, method: str, path: str, body: Any = None, key: str | None = None
    ) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if key is not None:
            headers["Idempotency-Key"] = key
        response = self.client.request(method, path, json=body, headers=headers)
        self.responses.append(response)
        self.outcomes.append(_outcome(path, response))
        return response

    def _payment(self, ref: int) -> str | None:
        return self.payment_ids[ref % len(self.payment_ids)] if self.payment_ids else None

    def _paid(self, payment_id: str) -> bool:
        with self.db.session() as session:
            found = session.scalars(
                select(LedgerEntry.id).where(LedgerEntry.payment_id == payment_id)
            ).first()
        return found is not None

    def _versions(self) -> list[Payee]:
        with self.db.session() as session:
            return [p for p in payee_state(session, self.claim_id).versions if p.version > 1]

    def run_step(self, step: Step) -> bool:
        """Run one step; returns False if it had nothing to act on (skipped)."""
        op, user = step.op, step.actor
        if op in ("propose", "propose_replay"):
            if op == "propose_replay" and self.keys:
                user, key, body = self.keys[step.ref % len(self.keys)]
            else:
                self.counter += 1
                key = f"pay-{self.counter}"
                body = {
                    "amount": AMOUNTS[step.amount],
                    "reason": "Garage estimate plus supplementary invoice",
                    "policy_clause": "OD-2.1",
                }
                if step.excess:
                    body["excess_reason_code"] = ExcessReason.SUPPLEMENTARY_ESTIMATE.value
                self.keys.append((user, key, body))
            existed = set(self.payment_ids)
            response = self.call(user, "POST", f"/claims/{self.claim_id}/payments", body, key)
            if response.status_code in (200, 201):
                payment_id = str(response.json()["payment_id"])
                if response.status_code == 200 and payment_id in existed:
                    self.outcomes[-1] = ("propose", 200, "replay")
                if payment_id not in self.payment_ids:
                    self.payment_ids.append(payment_id)
            return True
        if op in ("approve", "approve_own"):
            target = self._payment(step.ref)
            if target is None:
                return False
            if op == "approve_own":
                with self.db.session() as session:
                    user = payments._get_payment(session, target).requested_by
            self.call(user, "POST", f"/payments/{target}/approve", {"note": "checked"})
            return True
        if op in ("execute", "execute_twice"):
            target = self._payment(step.ref)
            if target is None:
                return False
            for _ in range(2 if op == "execute_twice" else 1):
                paid_before = self._paid(target)
                self.call(user, "POST", f"/payments/{target}/execute")
                if paid_before and self.outcomes[-1] == ("execute", 200, "paid"):
                    self.outcomes[-1] = ("execute", 200, "paid_replay")
            return True
        if op == "payee_request":
            self.call(user, "POST", f"/claims/{self.claim_id}/payee", new_payee())
            return True
        if op in ("payee_verify", "payee_approve", "payee_decline"):
            versions = self._versions()
            if not versions:
                return False
            # Mostly the latest version (the one a step can act on), sometimes an older one.
            chosen = versions[-1] if step.ref < 6 else versions[step.ref % len(versions)]
            version = chosen.version
            base = f"/claims/{self.claim_id}/payee/{version}"
            if op == "payee_verify":
                digits = "".join(ch for ch in new_payee()["account_number"] if ch.isdigit())
                last4 = digits[-4:]
                if step.variant == "wrong_last4":
                    last4 = f"{(int(last4) + 1) % 10000:04d}"
                outcome = "not_confirmed" if step.variant == "not_confirmed" else "confirmed"
                body = {"channel": "phone_on_file", "outcome": outcome}
                if outcome == "confirmed":
                    body["account_last4"] = last4
                self.call(user, "POST", f"{base}/verification", body)
            else:
                self.call(user, "POST", f"{base}/{op.removeprefix('payee_')}", {})
            return True
        if op == "inv_open":
            self.call(
                user,
                "POST",
                f"/claims/{self.claim_id}/investigations",
                {"reason_code": "photo_reuse"},
            )
            return True
        if op == "inv_close":
            # No route closes a case (W71): the test closes it, as the protected tests do.
            with self.db.session() as session:
                session.execute(
                    update(InvestigationCase)
                    .where(InvestigationCase.claim_id == self.claim_id)
                    .values(status=InvestigationStatus.CLOSED.value)
                )
            return True
        if op == "revoke":
            users.revoke_user(self.db, user)
            return True
        raise AssertionError(f"unknown op {op}")

    # --- invariants ---

    def before(self) -> Before:
        with self.db.session() as session:
            open_case = payments.open_investigation(session, self.claim_id)
            in_force = payee_state(session, self.claim_id).in_force
            active = {u.username: u.active for u in session.scalars(select(User))}
            ledger = set(session.scalars(select(LedgerEntry.id)))
            audit_max = int(session.scalar(select(func.max(AuditEvent.id))) or 0)
        return Before(
            open_case=open_case,
            payee_version=None if in_force is None else in_force.version,
            active=active,
            ledger_ids=ledger,
            audit_max=audit_max,
        )

    def check(self, step: Step, before: Before, first_response: int) -> None:
        def fail(code: str) -> None:
            raise InvariantBroken(code)

        with self.db.session() as session:
            ledger = list(session.scalars(select(LedgerEntry).order_by(LedgerEntry.id)))
            # I3: one ledger row per payment request.
            per_payment = [entry.payment_id for entry in ledger]
            if len(per_payment) != len(set(per_payment)):
                fail("I3 two ledger rows for one payment")
            for entry in ledger:
                if entry.id not in before.ledger_ids:
                    self.executed_with[entry.payment_id] = before
                    # I2: nothing paid while an investigation was open.
                    if before.open_case or payments.open_investigation(session, entry.claim_id):
                        fail("I2 paid while an investigation was open")
                seen = self.executed_with.get(entry.payment_id)
                self._check_ledger_row(session, entry, seen, fail)
            # I7: no approval the rules forbid was ever recorded.
            for approval in session.scalars(select(Approval)):
                payment = payments._get_payment(session, approval.payment_id)
                limit = authority_limit(Role(approval.approver_role))
                if approval.approver == payment.requested_by:
                    fail("I7 an approval by the proposer was recorded")
                if limit is not None and limit < payment.amount:
                    fail("I7 an approval above the approver's limit was recorded")
                if approval.amount_paise != payment.amount_paise:
                    fail("I7 an approval for another amount was recorded")
                if approval.approver_role != ACTORS.get(approval.approver):
                    fail("I7 an approval with a role the approver does not hold")
            # I8 (ADR-166): what a claim has paid stays within the highest limit among the
            # approvals of its paid payments, however the payout was split.
            paid_by_claim: dict[str, int] = {}
            for entry in ledger:
                paid_by_claim[entry.claim_id] = (
                    paid_by_claim.get(entry.claim_id, 0) + entry.amount_paise
                )
            for claim_id, paid in paid_by_claim.items():
                limits = [
                    authority_limit(Role(role))
                    for role in session.scalars(
                        select(Approval.approver_role)
                        .join(LedgerEntry, LedgerEntry.payment_id == Approval.payment_id)
                        .where(LedgerEntry.claim_id == claim_id, Approval.valid.is_(True))
                    )
                ]
                if None in limits:
                    continue
                highest = max((limit for limit in limits if limit is not None), default=None)
                if highest is None or paid > rupees_to_paise(highest):
                    fail("I8 a claim paid more than its highest approver's limit")
            # I5: no rejection anywhere, read raw so an enum cannot hide a stored value.
            for (status,) in session.execute(text("SELECT status FROM claims")):
                if status not in {s.value for s in ClaimStatus} or "reject" in str(status):
                    fail("I5 claim status outside the enum")
            for (value,) in session.execute(text("SELECT recommendation FROM recommendations")):
                if value not in {r.value for r in Recommendation}:
                    fail("I5 recommendation outside the three values")
            # I6: money as integer paise, Decimal in Python.
            for payment in session.scalars(select(PaymentRequest)):
                if not isinstance(payment.amount_paise, int) or not isinstance(
                    payment.amount, Decimal
                ):
                    fail("I6 payment amount not exact")
            for entry in ledger:
                if not isinstance(entry.amount_paise, int) or not isinstance(entry.amount, Decimal):
                    fail("I6 ledger amount not exact")
            # I4: every API call leaves its own row, by its actor, for its action.
            if step.op not in DIRECT and first_response != -1:
                prefixes = (*AUDIT_ACTIONS[step.op], REVOKED)
                new_rows = list(
                    session.scalars(select(AuditEvent).where(AuditEvent.id > before.audit_max))
                )
                rows = sum(
                    1
                    for e in new_rows
                    if e.actor == self.last_actor and e.action.startswith(prefixes)
                )
                needed = sum(1 for o in self.outcomes if o not in KNOWN_UNAUDITED)
                if rows < needed:
                    fail("I4 attempt left no audit row")
                # A step whose every call was an exempt outcome changed nothing: no row.
                if self.outcomes and needed == 0 and new_rows:
                    fail("I4 an exempt outcome wrote an audit row")
        if not isinstance(payments.total_paid(self.db, self.claim_id), Decimal):
            fail("I6 total paid not Decimal")
        for response in self.responses:
            body = (
                response.json()
                if response.headers.get("content-type", "").startswith("application/json")
                else None
            )
            if isinstance(body, dict) and "amount" in body and not MONEY.match(str(body["amount"])):
                fail("I6 response amount not an exact two-place string")
        self.responses.clear()
        if not audit.verify_chain(self.db):
            fail("I4 audit chain does not verify")

    def _check_ledger_row(
        self,
        session: Any,
        entry: LedgerEntry,
        seen: Before | None,
        fail: Callable[[str], None],
    ) -> None:
        payment = payments._get_payment(session, entry.payment_id)
        if entry.amount_paise != payment.amount_paise or entry.claim_id != payment.claim_id:
            fail("I1 ledger row differs from the payment")
        if seen is not None and seen.payee_version != entry.payee_version:
            fail("I1 paid a payee version not in force at execution")
        payee = session.scalars(
            select(Payee).where(
                Payee.claim_id == entry.claim_id, Payee.version == entry.payee_version
            )
        ).one()
        if payee.account_token != entry.payee_token:
            fail("I1 ledger payee differs from the version")
        good = False
        for approval in session.scalars(
            select(Approval).where(
                Approval.payment_id == entry.payment_id, Approval.valid.is_(True)
            )
        ):
            limit = authority_limit(Role(approval.approver_role))
            mac = payments.approval_mac(
                self.tokenizer, payment, payee, approval.approver, approval.approver_role
            )
            if (
                approval.approver != payment.requested_by
                and (limit is None or limit >= payment.amount)
                and approval.amount_paise == payment.amount_paise
                and approval.payee_version == entry.payee_version
                and approval.terms_mac == mac
                and approval.approver_role == ACTORS.get(approval.approver)
                and (seen is None or seen.active.get(approval.approver, False))
            ):
                good = True
        if not good:
            fail("I1 ledger row without an approval valid at execution")

    def play(self, steps: list[Step]) -> tuple[int, str] | None:
        """Run the steps from a fresh database. Returns (index, invariant) of the first
        broken invariant, or None."""
        self.setup()
        self.payment_ids, self.keys, self.executed_with, self.counter = [], [], {}, 0
        for index, step in enumerate(steps):
            before = self.before()
            self.outcomes = []
            self.last_actor = step.actor
            if step.op == "propose_replay" and self.keys:
                self.last_actor = self.keys[step.ref % len(self.keys)][0]
            if step.op == "approve_own" and self.payment_ids:
                with self.db.session() as session:
                    self.last_actor = payments._get_payment(
                        session, self.payment_ids[step.ref % len(self.payment_ids)]
                    ).requested_by
            ran = self.run_step(step)
            try:
                self.check(step, before, 0 if ran else -1)
            except InvariantBroken as broken:
                return index, str(broken)
        return None


def reduce(walk: Walk, steps: list[Step], invariant: str) -> list[Step]:
    """Delta reduction: drop chunks of steps, halving the chunk size, while the same
    invariant still breaks. Cheap and good enough to read; not minimal."""
    current = list(steps)
    chunk = max(len(current) // 2, 1)
    while chunk >= 1:
        start, changed = 0, False
        while start < len(current):
            candidate = current[:start] + current[start + chunk :]
            result = walk.play(candidate) if candidate else None
            if result is not None and result[1] == invariant:
                current = candidate[: result[0] + 1]
                changed = True
            else:
                start += chunk
        if not changed:
            chunk //= 2
    return current


@pytest.mark.parametrize("seed", _seeds())
def test_payment_rules_hold_in_any_order(app: FastAPI, seed: int) -> None:
    reserve, steps = generate(seed)
    walk = Walk(app, reserve)
    result = walk.play(steps)
    if result is None:
        return
    index, invariant = result
    # PAYMENT_WALK_REDUCE=0 skips the reduction (to count failing seeds quickly).
    if os.environ.get("PAYMENT_WALK_REDUCE", "1") == "0":
        pytest.fail(f"seed {seed} (reserve {reserve}): {invariant} at step {index + 1}")
    shortened = reduce(walk, steps[: index + 1], invariant)
    listing = "\n".join(f"  {n + 1:>2}. {s.code()}" for n, s in enumerate(shortened))
    pytest.fail(
        f"seed {seed} (reserve {reserve}): {invariant} at step {index + 1}; "
        f"{len(shortened)} steps still fail:\n{listing}",
        pytrace=False,
    )
