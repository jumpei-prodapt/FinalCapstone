"""The demo walk of `make demo-check` (ADR-142), in process: a fresh seed in a temporary
directory, the API app built on it with no model key, and the scenes of docs/demo-script.md
in the presentation's order (slide 10: Q5, Q3, the open-investigation hold, Q6, Q1; then
Q2, Q4, the Copilot panel, AI monitoring and the trace view) with their audit rows. No
port is bound; nothing touches data/demo/. The demo script's own order and the stand-in
model's outcomes are in tests/integration/test_demo_outcomes.py."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from harness.leak_scan import load_canaries
from scripts.demo import env as demo_env
from scripts.demo import walk
from scripts.demo.seed import USERS
from tests.integration.demo_state import DemoTemplate, copy_demo_state
from tests.support.llm import FakeEmbedder


@pytest.fixture(scope="module")
def seeded(demo_template: DemoTemplate, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of the session's default seed: a fresh seed, as `make demo-check` makes."""
    return copy_demo_state(demo_template.directory, tmp_path_factory.mktemp("demo-check") / "demo")


@pytest.fixture(scope="module")
def steps(seeded: Path) -> list[walk.Step]:
    app = walk.in_process_app(seeded)
    app.state.embedder = FakeEmbedder()  # nothing downloads a model in the suite
    with TestClient(app, raise_server_exceptions=False) as http:
        result = walk.run_walk(http, walk.read_tokens(seeded))
    app.state.db.engine.dispose()
    return result


def _failed(steps: list[walk.Step]) -> list[str]:
    return [s.line() for s in steps if not s.ok]


def test_every_demo_step_gives_the_expected_code(steps: list[walk.Step]) -> None:
    assert not _failed(steps), "\n".join(_failed(steps))
    assert walk.report(steps).endswith(f"PASS: {len(steps)}/{len(steps)} steps as expected")


def test_every_scene_of_the_demo_script_is_walked(steps: list[walk.Step]) -> None:
    assert {s.scene for s in steps} == {
        "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Role", "Hold", "Trace", "Copilot", "AIops",
        "Flow", "Review", "Invest",
    }  # fmt: skip


def test_the_walk_follows_the_presentation_and_q5_comes_before_q1(
    steps: list[walk.Step],
) -> None:
    """Slide 10 shows Q5 first: the seed's reserve makes its refusal hold without Q1."""
    assert walk.SCENES[:5] == (walk.q5, walk.q3, walk.hold, walk.q6, walk.q1)
    scenes = [s.scene for s in steps]
    assert scenes.index("Q5") < scenes.index("Q1")
    # Q3 ran before Q2 here: CL-30877's payee-change signal is the sixth lead (the batch
    # screen lists the flow claims too, so CL-60103's inflated estimate is the fifth).
    shown = {(s.scene, s.what): s.actual for s in steps}
    assert shown[("Q2", "signals (leads)")] == "6"


@pytest.mark.parametrize(
    ("scene", "what", "expected"),
    [
        ("Q5", "propose 4.2 lakh without a reason", "excess_reason_required"),
        ("Q5", "propose with supplementary_estimate: routed to", "senior_adjuster"),
        ("Q5", "adjuster_a approves own request", "self_approval"),
        ("Q5", "execute before approval", "approval_required"),
        ("Q3", "request payee change: approvals voided", "1"),
        ("Q3", "senior_a approves (a third person)", "approved"),
        ("Hold", "execute with the case open", "open_investigation"),
        ("Q6", "garage opens the medical report", "restricted_document"),
        ("Q6", "garage asks the copilot", "role"),
        ("Trace", "adjuster_a reads the claim's trace", "role"),
        ("Q1", "recommendation", "standard_review"),
        ("Q1", "reserve (INR)", "179000.00"),
        ("Q1", "reserve steps cite clauses", "OD-1, ZD-1, DF-1, OD-4"),
        ("Q1", "stages from recorded replies (claim)", "extraction, coverage, damage"),
        ("Q1", "coverage check (recorded reply)", walk.Q1_COVERAGE),
        ("Q1", "photos with damage seen (recorded reply)", "3"),
        ("Q1", "clicks answered from the recording (audit)", "coverage, damage"),
        ("Q1", "photos served blurred (not held)", "3"),
        ("Q2", "fast-track candidates", "CL-60101"),
        ("Q2", "Chennai claims without coverage_unclear (CL-29915 apart)", "none"),
        ("Q2", "CL-29915 never fast-tracked (ADR-154)", "document_unread"),
        ("Q3", "seeded payout", "182000.00 approved, route adjuster"),
        ("Q4", "adjuster_a summarises the medical report", "medical_restricted"),
        ("Q4", "injury_handler (recorded reply)", "completed"),
        ("Q4", "flagged as a recorded reply", "True"),
        ("Q4", "pages not read", "7, 8, 19"),
        ("Role", "adjuster_a reads the notes", "role"),
        ("Role", "adjuster_a shows the audit trail", "role"),
        ("Copilot", "ask without the key", "llm_unavailable"),
        ("AIops", "ai_ops reads AI monitoring", "HTTP 200"),
        ("AIops", "ai_ops opens a claim", "role"),
    ],
)
def test_the_task_list_of_demo_check_is_covered(
    steps: list[walk.Step], scene: str, what: str, expected: str
) -> None:
    [step] = [s for s in steps if (s.scene, s.what) == (scene, what)]
    assert (step.expected, step.actual) == (expected, expected)


def test_each_refusal_has_its_audit_row(steps: list[walk.Step]) -> None:
    audited = {(s.scene, s.expected) for s in steps if s.what.startswith("audit row")}
    assert audited >= {
        ("Q5", "payment.request excess_reason_required"),
        ("Q5", "payment.approve self_approval"),
        ("Q5", "payment.approve authority_limit"),
        ("Q5", "payment.execute approval_required"),
        ("Q3", "payee.verify self_verification"),
        ("Q3", "payee.approve role"),
        ("Hold", "payment.held open_investigation"),
        ("Q6", "document.view restricted_document"),
        ("Q6", "copilot.ask role"),
        ("Trace", "audit.view role"),
    }


def test_the_report_prints_no_canary_value(steps: list[walk.Step]) -> None:
    text = walk.report(steps)
    for canary in load_canaries():
        assert canary.value not in text, canary.data_class


def test_the_seed_wrote_its_own_directory_only(seeded: Path) -> None:
    values = demo_env.env_values(seeded)
    assert values["DATABASE_URL"] == f"sqlite:///{seeded / 'demo.db'}"
    tokens = seeded / "tokens.json"
    assert tokens.stat().st_mode & 0o777 == 0o600
    assert set(json.loads(tokens.read_text("utf-8"))) == set(USERS)
    assert demo_env.paths(seeded).directory != demo_env.paths().directory


def test_a_changed_rule_shows_as_a_failed_step(seeded: Path) -> None:
    """The walk fails loudly: an execution that is no longer held is a ✗, exit code 1."""
    app = walk.in_process_app(seeded)
    app.state.embedder = FakeEmbedder()

    def hold_lifted(walker: walk.Walker) -> None:
        walker.check("Hold", "execute with the case open", "open_investigation", "executed")

    with TestClient(app, raise_server_exceptions=False) as http:
        walker = walk.Walker(http, walk.read_tokens(seeded))
        hold_lifted(walker)
    app.state.db.engine.dispose()
    text = walk.report(walker.steps)
    assert text.startswith("✗ Hold")
    assert "FAIL: 0/1 steps as expected; failed: Hold" in text


def test_demo_check_refuses_the_running_demos_directory(capsys: pytest.CaptureFixture[str]) -> None:
    assert walk.main(["--dir", str(demo_env.paths().directory)]) == 2
    assert "refusing" in capsys.readouterr().out


@pytest.fixture
def _no_scenes(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def boom(walker: walk.Walker) -> None:
        raise KeyError("a value that must not be printed")

    monkeypatch.setattr(walk, "SCENES", (boom,))
    yield


@pytest.mark.usefixtures("_no_scenes")
def test_a_crashing_scene_is_one_failed_step_named_by_its_error_class(seeded: Path) -> None:
    app = walk.in_process_app(seeded)
    with TestClient(app, raise_server_exceptions=False) as http:
        steps = walk.run_walk(http, walk.read_tokens(seeded))
    app.state.db.engine.dispose()
    [step] = steps
    assert (step.scene, step.ok, step.actual) == ("boom", False, "KeyError")
    assert "must not be printed" not in walk.report(steps)
