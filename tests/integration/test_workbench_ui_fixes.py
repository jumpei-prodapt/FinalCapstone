"""Defects found in the browser walk of 2026-12-16 (evidence/ui-review.md), each pinned by
an AppTest through the real shell against the real API with the demo seed.

1. After a payee-change action the approval screen jumped back to the Payouts tab.
2. The coverage screen showed its empty state twice ("No facts..." and "None.").
3. The fraud screen's investigation candidates repeated `stage_not_checked` per stage,
   so the reasons were long and cut off.
4. After the sidebar identity was switched, an action must go out with the new user's
   token (reported: a proposal recorded as made by the previous user).

AppTest renders no HTML: it sees which tab the server tracks, not what the browser paints.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from tests.integration.test_workbench_ui_sweep import (
    DEMO_USERS,
    TIMEOUT,
    UI,
    Demo,
    ok,
    open_screen,
    seeded_demo,
)


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Demo]:
    """Its own seeded app: these cases propose payouts, so they do not share the sweep's."""
    yield from seeded_demo(tmp_path_factory)


@pytest.fixture(autouse=True)
def _workbench_on_path() -> Iterator[None]:
    sys.path.insert(0, str(UI))
    yield
    sys.path.remove(str(UI))


PAYEE_TABS = "approvals_tab"


def _blocks(node: Any) -> list[Any]:
    found = [node]
    for child in getattr(node, "children", {}).values():
        found += _blocks(child)
    return found


def tab_containers(at: AppTest) -> list[Any]:
    return [
        b.proto.tab_container
        for b in _blocks(at._tree)
        if getattr(b, "type", None) == "tab_container"
    ]


# --- 1. the payee-change tab stays selected after an action ---


def test_payee_change_action_keeps_the_payee_tab(demo: Demo) -> None:
    at = open_screen(demo, "approvals", "claims_manager", claim_id="CL-30877")
    at.session_state[PAYEE_TABS] = "Payee change"  # the user picked the tab
    at.run()
    ok(at)
    [tabs] = tab_containers(at)
    assert tabs.id, "the tabs do not track state, so a rerun can reset them to Payouts"

    at.button(key="approve_payee").click().run()  # an action that redraws the screen
    ok(at)
    assert at.session_state[PAYEE_TABS] == "Payee change"
    [tabs] = tab_containers(at)
    assert tabs.id


# --- 2. one empty state on the coverage screen ---


def test_coverage_without_facts_says_so_once(demo: Demo) -> None:
    at = open_screen(demo, "coverage", "adjuster_a", claim_id="CL-30418")
    infos = [str(i.value) for i in at.info]
    assert any(i.startswith("No facts extracted yet") for i in infos)  # no model: no facts
    nones = [c.value for c in at.caption if c.value == "None."]
    assert not nones, "the empty facts table adds a second empty state"


# --- 3. each investigation reason once ---


def test_investigation_reasons_are_listed_once_each(demo: Demo) -> None:
    at = open_screen(demo, "fraud", "adjuster_a")
    frames = [t.value for t in at.dataframe if {"claim", "recommendation"} <= set(t.value)]
    assert frames, "no investigation candidates table"
    cells = list(frames[0]["reasons"])
    assert cells
    for cell in cells:
        for code in {part.split(" (")[0] for part in cell.split("; ")}:
            assert cell.count(code) == 1, f"{code} repeats: {cell}"
    claim = str(frames[0]["claim"].iloc[0])
    rec = demo.call("adjuster_a", "GET", f"/claims/{claim}/recommendation").json()
    for reason in rec["reasons"]:  # every reason and its stage is still shown, in full
        assert reason["code"] in cells[0]
        assert reason["stage"] in cells[0]


# --- 4. a switched identity acts as the new user ---


class Recorder:
    """The API client the workbench uses, recording each call's bearer token."""

    def __init__(self, http: Any) -> None:
        self.http = http
        self.calls: list[tuple[str, str, str]] = []

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        auth = (kwargs.get("headers") or {}).get("Authorization", "")
        self.calls.append((method, path, auth))
        return self.http.request(method, path, **kwargs)


def _two_users(demo: Demo) -> AppTest:
    at = AppTest.from_file(str(UI / "app.py"), default_timeout=TIMEOUT)
    recorder = Recorder(demo.http)
    at.session_state["api_http"] = recorder
    at.session_state["demo_users"] = {
        user: {"role": DEMO_USERS[user], "token": demo.tokens[user]}
        for user in ("senior_a", "adjuster_a")
    }
    at.session_state["claim_id"] = "CL-30418"
    return at


def _propose(at: AppTest, amount: str) -> None:
    [field] = [t for t in at.text_input if t.label == "Amount (INR)"]
    field.set_value(amount)
    [submit] = [b for b in at.button if b.label == "Propose payout"]
    submit.click().run()
    ok(at)


def _proposals_by(demo: Demo, amount: str) -> list[str]:
    pays = demo.call("claims_manager", "GET", "/claims/CL-30418/payments").json()
    return [p["requested_by"] for p in pays if p["amount"] == amount]


def test_switched_identity_on_the_same_screen_acts_as_the_new_user(demo: Demo) -> None:
    at = _two_users(demo)
    at.switch_page("screens/approvals.py").run()
    ok(at)
    assert at.session_state["username"] == "senior_a"
    at.selectbox(key="identity_picker").set_value("adjuster_a").run()
    ok(at)
    recorder: Recorder = at.session_state["api_http"]
    recorder.calls.clear()

    _propose(at, "1001.00")

    posts = [c for c in recorder.calls if c[0] == "POST" and c[1].endswith("/payments")]
    assert posts, "the proposal was not sent"
    assert {auth for _, _, auth in posts} == {f"Bearer {demo.tokens['adjuster_a']}"}
    assert _proposals_by(demo, "1001.00") == ["adjuster_a"]


def test_switched_identity_then_another_screen_acts_as_the_new_user(demo: Demo) -> None:
    at = _two_users(demo)
    at.switch_page("screens/claim.py").run()
    ok(at)
    at.selectbox(key="identity_picker").set_value("adjuster_a").run()
    ok(at)
    at.switch_page("screens/approvals.py").run()
    ok(at)
    assert at.selectbox(key="identity_picker").value == "adjuster_a"
    recorder: Recorder = at.session_state["api_http"]
    recorder.calls.clear()

    _propose(at, "1002.00")

    tokens = {auth for _, _, auth in recorder.calls}
    assert tokens == {f"Bearer {demo.tokens['adjuster_a']}"}, "a call went out as another user"
    assert _proposals_by(demo, "1002.00") == ["adjuster_a"]
