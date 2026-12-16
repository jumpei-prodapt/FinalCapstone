"""Every workbench screen as every demo role (ADR-097, red lines 1 and 2), through the
real shell (`ui/app.py`, sidebar included) against the real API in process.

The data is the demo's own: the loaders of `scripts/demo/seed.py` run once per module
against a fresh app, then fraud checks and recommendations are computed and an
investigation is opened on CL-30502, so the screens show filled tables, not empty ones.
Each case opens one screen as one role, presses the screen's read-only buttons and checks:

1. no uncaught exception;
2. no canary value (eval/canaries.json) anywhere: text, tables, metrics, json, inputs,
   options, labels, the sidebar;
3. every refusal or hold carries its code (`**code** (HTTP nnn)` or `**held: code**`),
   never a traceback, a raw HTTP error or a missing code;
4. money shows as ₹ with Indian grouping and two decimals (or ₹x.xx lakh), never a bare
   decimal string;
5. no wording that rejects a claim;
6. the reveal controls appear only for the roles that can be entitled (claims manager,
   investigator); a reveal writes an audit row.

AppTest renders no HTML: layout, overflow and console errors are checked by the browser
walk (evidence/ui-review.md, W220).
"""

from __future__ import annotations

import os
import re
import secrets
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from tests.support.forms import CANARIES

UI = Path(__file__).resolve().parents[2] / "ui"
TIMEOUT = 60

SCREENS = ["claim", "coverage", "photos", "fraud", "approvals", "chat", "trace", "monitoring"]
# One demo user per role the seed creates (scripts/demo/seed.py USERS).
DEMO_USERS = {
    "intake_agent": "intake_agent",
    "adjuster_a": "adjuster",
    "senior_a": "senior_adjuster",
    "claims_manager": "claims_manager",
    "committee": "committee",
    "injury_handler": "injury_handler",
    "investigator": "investigator",
    "settlement_service": "settlement_service",
    "garage_partner": "garage",
    "claimant_user": "claimant",
    "ai_ops": "ai_ops",  # read-only: the monitoring screen shows, every other one refuses
}
REVEAL_ROLES = {"claims_manager", "investigator"}  # app/reveals.py _REVEAL_ROLES
REVEAL_KEYS = {"photos": "reveal_original", "approvals": "reveal_payee"}
# Buttons that only read (or recompute what the seed already computed) per screen.
READ_BUTTONS = {
    "claim": ["Show investigation cases", "Show audit trail"],
    "trace": ["Show the claim's trace", "Show security events"],
    "monitoring": ["Show the report"],
}
CASE_CLAIM = "CL-30502"  # the investigation the sweep opens (photo reuse with CL-30418)


@dataclass
class Demo:
    http: TestClient
    tokens: dict[str, str]

    def call(self, user: str, method: str, path: str, **kwargs: Any) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        return self.http.request(method, path, headers=headers, **kwargs)


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Demo]:
    """A fresh app with the demo seed, shared by the module's read-only cases."""
    yield from seeded_demo(tmp_path_factory)


def seeded_demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Demo]:
    """The demo seed on a fresh app (a generator, so other modules can make their own)."""
    from app import users
    from app.config import Settings
    from app.main import create_app
    from app.models import Base
    from scripts.demo import seed
    from tests.support.llm import FakeEmbedder, FakeLLM

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("OPENAI_API_KEY", raising=False)
        url = os.environ.get("TEST_DATABASE_URL") or (
            f"sqlite:///{tmp_path_factory.mktemp('sweep') / 'sweep.db'}"
        )
        settings = Settings(
            database_url=url,
            token_pepper=secrets.token_urlsafe(32),
            vault_key=Fernet.generate_key().decode(),
        )
        application = create_app(settings)
        db = application.state.db
        Base.metadata.drop_all(db.engine)
        Base.metadata.create_all(db.engine)
        application.state.llm_transport = FakeLLM()  # no script: every model stage is held
        application.state.embedder = FakeEmbedder()
        tokens = {name: users.create_user(db, name, role) for name, role in seed.USERS.items()}
        with TestClient(application, raise_server_exceptions=False) as http:
            client = seed.Client(http, tokens)
            seed.load_reference(client)
            claims = sorted(p.name for p in (seed.FIXTURES / "claims").iterdir() if p.is_dir())
            filed = {claim: seed.file_claim(client, claim) for claim in claims}
            seed.attach_cl_30418_documents(client, filed["CL-30418"])
            filed[seed.INJURY_CLAIM] = seed.file_injury_claim(client)
            seed.approve_payout_before_payee_change(client, filed[seed.PAYEE_CLAIM])
            for claim_id in sorted(set(filed.values())):
                client.call("adjuster_a", "POST", f"/claims/{claim_id}/fraud-check")
            client.call(
                "investigator",
                "POST",
                f"/claims/{CASE_CLAIM}/investigations",
                json_body={"reason_code": "photo_reuse"},
            )
            for claim_id in sorted(set(filed.values())):
                client.call("adjuster_a", "POST", f"/claims/{claim_id}/recommendation")
            yield Demo(http, tokens)
        db.engine.dispose()


@pytest.fixture(autouse=True)
def _workbench_on_path() -> Iterator[None]:
    sys.path.insert(0, str(UI))
    yield
    sys.path.remove(str(UI))


def open_screen(
    demo: Demo, screen: str, user: str, *, claim_id: str = "CL-30418", **state: Any
) -> AppTest:
    """The shell as `user`, switched to `screen`: sidebar, navigation and page together."""
    at = AppTest.from_file(str(UI / "app.py"), default_timeout=TIMEOUT)
    at.session_state["api_http"] = demo.http
    at.session_state["demo_users"] = {user: {"role": DEMO_USERS[user], "token": demo.tokens[user]}}
    at.session_state["claim_id"] = claim_id
    for key, value in state.items():
        at.session_state[key] = value
    at.switch_page(f"screens/{screen}.py").run()
    ok(at)
    assert at.title, f"{screen} rendered nothing"
    return at


def ok(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]


def press(at: AppTest, label: str) -> None:
    found = [b for b in at.button if b.label == label]
    if found:  # a role the screen stops early for has no such button
        found[0].click().run()
        ok(at)


# --- what the screen shows ---


def shown(at: AppTest) -> str:
    """What a viewer reads: text elements, alerts, tables, metrics and json, sidebar
    included (AppTest's element lists cover the sidebar and every tab and expander)."""
    parts: list[str] = []
    for kind in ("title", "header", "subheader", "markdown", "caption", "code", "text"):
        parts += [str(e.value) for e in getattr(at, kind)]
    for kind in ("error", "warning", "info", "success", "exception"):
        parts += [str(e.value) for e in getattr(at, kind)]
    parts += [t.value.to_string() for t in at.dataframe]
    parts += [f"{m.label} {m.value}" for m in at.metric]
    parts += [str(j.value) for j in at.json]
    return "\n".join(parts)


def everything(at: AppTest) -> str:
    """`shown` plus what sits in controls: labels, options and input values."""
    parts = [shown(at)]
    parts += [str(b.label) for b in at.button]
    for kind in ("text_input", "text_area", "number_input"):
        parts += [f"{w.label} {w.value}" for w in getattr(at, kind)]
    parts += [f"{w.placeholder} {w.value}" for w in at.chat_input]
    for kind in ("selectbox", "radio", "multiselect"):
        parts += [f"{w.label} {' '.join(map(str, w.options))}" for w in getattr(at, kind)]
    parts += [str(t.label) for t in at.tabs]
    parts += [str(e.label) for e in at.expander]
    return "\n".join(parts)


CODED = re.compile(r"\*\*(?:held: )?[a-z][a-z0-9_]*\*\*")
RAW = ("Traceback", "Exception", "HTTPError", "httpx", "status_code", "Internal Server Error")
MONEY = re.compile(r"₹(-?[0-9][0-9,]*(?:\.[0-9]+)?)( lakh)?")
INDIAN = re.compile(r"^-?(?:\d{1,3}|\d{1,2}(?:,\d{2})*,\d{3})\.\d{2}$")
BARE_AMOUNT = re.compile(r"(?<![₹\d.,:-])\d{4,}\.\d{2}\b")
CLAIM_REJECTED = re.compile(r"reject|repudiat|claim (?:is |was )?(?:declined|denied)", re.I)


def check_screen(at: AppTest) -> None:
    ok(at)
    everything_text = everything(at)
    leaked = [c.data_class for c in CANARIES if c.value in everything_text]
    assert not leaked, f"clear values on screen: {leaked}"

    for kind in ("error", "warning"):
        for element in getattr(at, kind):
            text = str(element.value)
            assert not any(raw in text for raw in RAW), f"raw error in a {kind}: {text[:120]}"
            assert "no_detail" not in text and "HTTP 0)" not in text, text[:120]
            if "(HTTP " in text or kind == "error":
                assert CODED.search(text) or "scripts.demo.seed" in text, (
                    f"a {kind} without its code: {text[:120]}"
                )

    text = shown(at)
    for amount, lakh in MONEY.findall(text):
        if lakh:
            assert re.fullmatch(r"-?\d+\.\d{2}", amount), f"₹{amount} lakh"
        else:
            assert INDIAN.match(amount), f"₹{amount} is not Indian-grouped with paise"
    assert not BARE_AMOUNT.findall(text), f"amounts without ₹: {BARE_AMOUNT.findall(text)[:3]}"

    assert not CLAIM_REJECTED.search(everything_text), CLAIM_REJECTED.search(everything_text)


def reveal_buttons(at: AppTest) -> set[str]:
    return {str(b.key) for b in at.button if b.key in REVEAL_KEYS.values()}


# --- the sweep ---

CASES = [
    pytest.param(screen, user, id=f"{screen}-{DEMO_USERS[user]}")
    for screen in SCREENS
    for user in DEMO_USERS
]


@pytest.mark.parametrize(("screen", "user"), CASES)
def test_every_screen_as_every_role(demo: Demo, screen: str, user: str) -> None:
    at = open_screen(demo, screen, user)
    check_screen(at)
    for label in READ_BUTTONS.get(screen, []):
        press(at, label)
        check_screen(at)

    role = DEMO_USERS[user]
    if screen in REVEAL_KEYS:
        offered = REVEAL_KEYS[screen] in reveal_buttons(at)
        assert offered == (role in REVEAL_ROLES), (
            f"reveal control {'shown' if offered else 'hidden'} for {role}"
        )
    else:
        assert not reveal_buttons(at)


@pytest.mark.parametrize("pinned", [True, False], ids=["pinned", "dialog"])
@pytest.mark.parametrize("user", list(DEMO_USERS), ids=[DEMO_USERS[u] for u in DEMO_USERS])
def test_the_copilot_panel_as_every_role(demo: Demo, user: str, pinned: bool) -> None:
    """The panel open beside the claim (or as the dialog) and one question asked. With no
    model script every answer is held or refused, each with its code."""
    at = open_screen(demo, "claim", user, copilot_pinned=pinned)
    if DEMO_USERS[user] == "settlement_service":  # lists no claims, so no claim to ask about
        assert "No claims are visible to this user." in [str(i.value) for i in at.info]
        assert not [b for b in at.button if b.label == "Ask Copilot about this claim"]
        return
    if DEMO_USERS[user] == "ai_ops":  # refused the claim list (ADR-152): no claim to ask about
        check_screen(at)
        assert not [b for b in at.button if b.label == "Ask Copilot about this claim"]
        return
    [open_button] = [b for b in at.button if b.label == "Ask Copilot about this claim"]
    open_button.click().run()
    check_screen(at)
    assert at.session_state["copilot_open"] is True
    at.text_area(key="copilot_question").input("What does this claim still need?")
    [ask] = [b for b in at.button if b.label == "Ask"]
    ask.click().run()
    check_screen(at)
    alerts = "\n".join(str(e.value) for kind in ("error", "warning") for e in getattr(at, kind))
    assert re.search(r"\*\*(?:held: llm_[a-z_]+|role|not_a_party)\*\*", alerts), alerts[:200]


# --- reveals: entitled roles only, each one audited ---


def audit_rows(demo: Demo, claim_id: str) -> list[dict[str, Any]]:
    reply = demo.call("claims_manager", "GET", f"/claims/{claim_id}/audit")
    assert reply.status_code == 200
    rows: list[dict[str, Any]] = reply.json()
    return rows


@pytest.mark.parametrize(
    ("user", "claim_id"),
    [
        pytest.param("claims_manager", "CL-30418", id="claims_manager-any-claim"),
        pytest.param("investigator", CASE_CLAIM, id="investigator-open-case"),
    ],
)
def test_a_photo_reveal_by_an_entitled_role_is_audited(
    demo: Demo, user: str, claim_id: str
) -> None:
    before = len(audit_rows(demo, claim_id))
    at = open_screen(demo, "photos", user, claim_id=claim_id)
    [reveal] = [b for b in at.button if b.key == "reveal_original"]
    reveal.click().run()
    ok(at)
    assert not at.error, "the reveal was not refused"
    after = audit_rows(demo, claim_id)
    assert len(after) > before
    assert any(
        r["action"] == "photo.original_viewed" and r["actor"] == user and r["outcome"] == "allowed"
        for r in after
    )


def test_an_investigator_without_an_open_case_is_refused_and_the_refusal_is_audited(
    demo: Demo,
) -> None:
    at = open_screen(demo, "photos", "investigator", claim_id="CL-30418")
    [reveal] = [b for b in at.button if b.key == "reveal_original"]
    reveal.click().run()
    check_screen(at)
    assert "**entitlement** (HTTP 403)" in "\n".join(str(e.value) for e in at.error)
    assert any(
        r["action"] == "photo.original"
        and r["actor"] == "investigator"
        and r["reason"] == "entitlement"
        for r in audit_rows(demo, "CL-30418")
    )


def test_a_bank_detail_reveal_by_the_claims_manager_is_audited(demo: Demo) -> None:
    at = open_screen(demo, "approvals", "claims_manager", claim_id=seed_payee_claim())
    [reveal] = [b for b in at.button if b.key == "reveal_payee"]
    reveal.click().run()
    ok(at)
    assert "this reveal is in the audit log" in "\n".join(str(w.value) for w in at.warning)
    assert any(
        r["action"] == "payee.unmasked" and r["actor"] == "claims_manager"
        for r in audit_rows(demo, seed_payee_claim())
    )


def seed_payee_claim() -> str:
    from scripts.demo import seed

    return seed.PAYEE_CLAIM
