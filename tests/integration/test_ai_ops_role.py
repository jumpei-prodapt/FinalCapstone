"""The read-only `ai_ops` role (ADR-152) where it is allowed: the AI monitoring report and
the security events through the API, and the two workbench screens it is shown.

Each read is audited, and nothing it reads holds a clear canary value (eval/canaries.json):
the claim is filed with the canary form, the claims manager reveals its bank details, and
the investigator writes a note that names the claimant. Canary values are never printed,
only their data class. The refusals everywhere else: tests/access_negative/test_ai_ops_role.py.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from app import audit, users
from app.db import Database
from tests.integration.test_workbench_ui_sweep import (
    Demo,
    check_screen,
    everything,
    ok,
    seeded_demo,
)
from tests.support.api import Api
from tests.support.forms import CANARIES, canary

USER = "ai_ops"
UI = Path(__file__).resolve().parents[2] / "ui"


def _leaked(text: str) -> list[str]:
    return [c.data_class for c in CANARIES if c.value in text]


@pytest.fixture
def ops(api: Api, db: Database) -> Api:
    api.tokens[USER] = users.create_user(db, USER, "ai_ops")
    return api


def _allowed(db: Database, action: str) -> list[str]:
    return [e.outcome for e in audit.events(db) if e.action == action and e.actor == USER]


def test_ai_ops_reads_the_monitoring_report_and_the_read_is_audited(ops: Api, db: Database) -> None:
    ops.submitted_claim_id()
    response = ops.call(USER, "GET", "/monitoring/ai")
    assert response.status_code == 200, response.status_code
    assert response.json()["summary"]["status"] in ("green", "amber", "red")
    assert not _leaked(response.text)
    assert _allowed(db, "monitoring.viewed") == [audit.ALLOWED]


def test_the_claims_manager_keeps_the_monitoring_report(ops: Api) -> None:
    assert ops.call("manager", "GET", "/monitoring/ai").status_code == 200


def test_ai_ops_reads_the_security_events_without_clear_values_or_notes(
    ops: Api, db: Database
) -> None:
    claim_id = ops.submitted_claim_id()
    revealed = ops.call(
        "manager", "POST", f"/claims/{claim_id}/payee/1/unmask", json={"purpose": "payment_dispute"}
    )
    assert revealed.status_code == 200, revealed.status_code
    refused = ops.call(
        "adj_a", "POST", f"/claims/{claim_id}/payee/1/unmask", json={"purpose": "payment_dispute"}
    )
    assert refused.status_code == 403
    opened = ops.open_investigation(claim_id)
    assert opened.status_code == 201, opened.status_code
    note = ops.call(
        "investigator",
        "POST",
        f"/investigations/{opened.json()['case_id']}/notes",
        json={"text": f"Called {canary('personal.name')} on {canary('personal.phone')}."},
    )
    assert note.status_code == 201, note.status_code

    response = ops.call(USER, "GET", "/audit/security-events")
    assert response.status_code == 200, response.status_code
    rows: list[dict[str, Any]] = response.json()
    actions = {row["action"] for row in rows}
    assert {"payee.unmasked", "payee.unmask", "investigation.opened"} <= actions, actions
    assert not [a for a in actions if a.startswith(audit.INVESTIGATION_NOTE_PREFIX)]
    assert not _leaked(response.text)
    assert _allowed(db, "audit.viewed") == [audit.ALLOWED]


# --- the workbench as ai_ops ---


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Demo]:
    yield from seeded_demo(tmp_path_factory)


@pytest.fixture(autouse=True)
def _workbench_on_path() -> Iterator[None]:
    sys.path.insert(0, str(UI))
    yield
    sys.path.remove(str(UI))


def _shell(demo: Demo) -> AppTest:
    """ui/app.py as the seeded ai_ops user, on its default page."""
    at = AppTest.from_file(str(UI / "app.py"), default_timeout=60)
    at.session_state["api_http"] = demo.http
    at.session_state["demo_users"] = {USER: {"role": "ai_ops", "token": demo.tokens[USER]}}
    at.run()
    ok(at)
    return at


def _press(at: AppTest, label: str) -> None:
    [button] = [b for b in at.button if b.label == label]
    button.click().run()
    ok(at)


def test_the_seed_creates_the_ai_ops_user() -> None:
    from scripts.demo import seed

    assert seed.USERS[USER] == "ai_ops"


def test_ai_ops_lands_on_monitoring_and_sees_the_report(demo: Demo) -> None:
    at = _shell(demo)
    assert [t.value for t in at.title] == ["AI monitoring AI監視"]
    _press(at, "Show the report")
    check_screen(at)
    assert not at.error, [e.value for e in at.error]
    assert at.dataframe, "the report shows its tables"


def test_ai_ops_sees_the_security_events_and_no_claim_picker(demo: Demo) -> None:
    at = _shell(demo)
    at.switch_page("screens/trace.py").run()
    ok(at)
    assert [t.value for t in at.title] == ["Security events セキュリティイベント"]
    assert "Show the claim's trace" not in everything(at)
    assert not at.selectbox or all(s.key == "identity_picker" for s in at.selectbox)
    _press(at, "Show security events")
    check_screen(at)
    assert not at.error, [e.value for e in at.error]
    assert at.dataframe, "the security events table"


@pytest.mark.parametrize("screen", ["claim", "coverage", "photos", "fraud", "approvals", "chat"])
def test_ai_ops_has_no_claim_screen(demo: Demo, screen: str) -> None:
    at = _shell(demo)
    with pytest.raises(ValueError, match="Could not find a navigation page"):
        at.switch_page(f"screens/{screen}.py")
