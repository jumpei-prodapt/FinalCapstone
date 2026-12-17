"""Web UI checks on the demo seed (ADR-169): what the removed workbench's sweep checked.

The loaders of scripts/demo/seed.py run once on a fresh app for this module (the `demo`
fixture), so the screens show the demo's own claims, fraud checks, recommendations and the
open investigation on CL-30502:

- every web screen as every role the demo seed creates: no clear value, no rejection
  wording, every refusal or hold shown with its code, no server error;
- the reveals: an entitled photo or bank-detail reveal writes an audit row, an investigator
  with no open case on the claim is refused with `entitlement` and the refusal is audited;
- fraud signals: each investigation reason is listed once, with every stage it came from.

Only tests that use `demo` belong in this module. On PostgreSQL the `demo` fixture and the
function-scoped `app` fixture of tests/conftest.py use the same database (TEST_DATABASE_URL),
and `app` drops and recreates every table: a test using it here would wipe the demo's data
for the tests after it. The other web checks of ADR-169 are in
tests/integration/test_web_replaces_workbench.py.

Against the real API in process, as the other web tests.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import audit, users
from app.db import Database
from tests.integration.test_web_hardening import body_text
from tests.integration.test_web_ui import Web, no_clear_values
from tests.support.llm import FakeLLM
from tests.support.recommendation import REJECTION
from web import claim_screens
from web.main import create_app

CASE_CLAIM = "CL-30502"  # the seeded demo's open investigation (photo reuse with CL-30418)
SERVER_ERROR = "Something went wrong"


# --- the demo seed on a fresh app ---


@dataclass
class Demo:
    http: TestClient
    tokens: dict[str, str]
    db: Database

    def web(self) -> Web:
        from scripts.demo import seed

        roles = seed.USERS.items()
        users_ = {name: {"role": role, "token": self.tokens[name]} for name, role in roles}
        return Web(create_app(api_http=self.http, users=users_))

    def audit_rows(self, claim_id: str) -> list[Any]:
        return audit.events(self.db, claim_id)


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Demo]:
    """The loaders of scripts/demo/seed.py on a fresh app, then fraud checks, an open
    investigation on CL-30502 and the recommendations, so the screens show filled tables.
    No model: every model stage is held."""
    from app.config import Settings
    from app.main import create_app as create_api
    from app.models import Base
    from scripts.demo import seed
    from tests.support.llm import FakeEmbedder

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("OPENAI_API_KEY", raising=False)
        url = os.environ.get("TEST_DATABASE_URL") or (
            f"sqlite:///{tmp_path_factory.mktemp('web-sweep') / 'sweep.db'}"
        )
        settings = Settings(
            database_url=url,
            token_pepper=secrets.token_urlsafe(32),
            vault_key=Fernet.generate_key().decode(),
        )
        application = create_api(settings)
        db = application.state.db
        Base.metadata.drop_all(db.engine)
        Base.metadata.create_all(db.engine)
        application.state.llm_transport = FakeLLM()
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
            yield Demo(http, tokens, db)
        db.engine.dispose()


# --- every screen as every role ---

ALERT = re.compile(r'<div class="msg (?:error|warn)" role="alert"( data-code="[^"]*")?')


def check_page(html: str, where: str) -> None:
    no_clear_values(html)
    found = REJECTION.search(body_text(html).lower())
    assert found is None, f"{where}: rejection wording {found and found.group(0)!r}"
    assert SERVER_ERROR not in html and "Traceback" not in html, f"{where}: a server error"
    for match in ALERT.finditer(html):
        assert match.group(1) and match.group(1) != ' data-code=""', f"{where}: alert w/o code"


def _seed_users() -> list[str]:
    from scripts.demo import seed

    return sorted(seed.USERS)


@pytest.mark.parametrize("user", _seed_users())
def test_every_web_screen_as_every_demo_role(demo: Demo, user: str) -> None:
    web = demo.web()
    web.act_as(user)
    claim = "CL-30418"
    gets = ["/", "/claims", "/approvals", "/investigations", "/intake", "/fraud", "/security"]
    gets += ["/monitoring", f"/claims/{claim}", f"/claims/{claim}/trace?reads=1"]
    gets += [f"/claims/{claim}/tab/{tab}" for tab in claim_screens.TABS]
    gets += [f"/claims/{CASE_CLAIM}", f"/claims/{CASE_CLAIM}/tab/investigation"]
    for path in gets:
        reply = web.client.get(path)
        assert reply.status_code < 500, f"{user} {path}: HTTP {reply.status_code}"
        check_page(reply.text, f"{user} {path}")
    asked = web.post(f"/claims/{claim}/copilot", question="What is missing for this claim?")
    assert asked.status_code < 500
    check_page(asked.text, f"{user} copilot")
    assert "data-code=" in asked.text, "no model here: the answer is held or refused, with a code"


# --- the reveals are the API's, and audited ---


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
    web = demo.web()
    web.act_as(user)
    [photo, *_] = [
        d["document_id"]
        for d in demo.http.get(
            f"/claims/{claim_id}/documents",
            headers={"Authorization": f"Bearer {demo.tokens['claims_manager']}"},
        ).json()
        if d["kind"] == "photo"
    ]
    before = len(demo.audit_rows(claim_id))
    reply = web.post(
        f"/claims/{claim_id}/photos/original", document_id=photo, purpose="payment_dispute"
    )
    assert reply.status_code == 200
    assert 'data-code="entitlement"' not in reply.text, "the reveal was not refused"
    no_clear_values(reply.text)
    after = demo.audit_rows(claim_id)
    assert len(after) > before
    assert any(
        r.action == "photo.original_viewed" and r.actor == user and r.outcome == audit.ALLOWED
        for r in after
    )


def test_an_investigator_without_an_open_case_is_refused_and_the_refusal_is_audited(
    demo: Demo,
) -> None:
    web = demo.web()
    web.act_as("investigator")
    [photo, *_] = [
        d["document_id"]
        for d in demo.http.get(
            "/claims/CL-30418/documents",
            headers={"Authorization": f"Bearer {demo.tokens['claims_manager']}"},
        ).json()
        if d["kind"] == "photo"
    ]
    reply = web.post(
        "/claims/CL-30418/photos/original", document_id=photo, purpose="payment_dispute"
    )
    assert 'data-code="entitlement"' in reply.text and "HTTP 403" in reply.text
    assert any(
        r.action == "photo.original" and r.actor == "investigator" and r.reason == "entitlement"
        for r in demo.audit_rows("CL-30418")
    )


def test_a_bank_detail_reveal_by_the_claims_manager_is_audited(demo: Demo) -> None:
    from scripts.demo import seed

    claim_id = seed.PAYEE_CLAIM
    web = demo.web()
    web.act_as("claims_manager")
    before = len(demo.audit_rows(claim_id))
    reply = web.post(f"/claims/{claim_id}/payee/unmask", version="1", purpose="payment_dispute")
    assert 'data-code="revealed"' in reply.text, "the entitled reveal is the API's answer"
    assert reply.headers["cache-control"] == "no-store"
    after = demo.audit_rows(claim_id)
    assert len(after) > before
    assert any(r.action == "payee.unmasked" and r.actor == "claims_manager" for r in after)


CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def test_each_investigation_reason_is_listed_once_with_its_stages(demo: Demo) -> None:
    web = demo.web()
    web.act_as("adjuster_a")
    html = web.client.get("/fraud").text
    start = html.index('data-testid="candidates"')
    table = html[start : html.index("</table>", start)]
    rows = [CELL.findall(row) for row in re.findall(r"<tr>(.*?)</tr>", table, re.S)]
    rows = [cells for cells in rows if len(cells) == 4]
    assert rows, "no investigation candidates on the demo data"
    for claim, _signals, _recommendation, reasons in rows:
        rec = demo.http.get(
            f"/claims/{claim}/recommendation",
            headers={"Authorization": f"Bearer {demo.tokens['adjuster_a']}"},
        ).json()
        assert rec["reasons"], claim
        for reason in rec["reasons"]:  # every reason and its stage is shown, each code once
            assert reasons.count(reason["code"]) == 1, f"{claim}: {reasons}"
            assert reason["stage"] in reasons, f"{claim}: {reasons}"
