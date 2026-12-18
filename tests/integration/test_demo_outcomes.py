"""The demo's key outcomes under the rules on main (docs/demo-script.md; the presentation's
slide 10), pinned so that a rule change that breaks a demo step fails here first.

`tests/integration/test_demo_walk.py` walks the presentation's order with no model; this
file walks the demo script's order, and pins what the scenes depend on:

- the seed's starting state (CL-30418's reserve, CL-30877's one approved payout, nothing
  checked or opened elsewhere), with a positive control for why the seed computes the
  reserve: without it, Q5 shown first accepts Rs 4.2 lakh with no reason;
- the Copilot panel's proposal with the stand-in model (ADR-166): routed to an adjuster
  before Q5, refused after Q5, and Q5's codes the same either way;
- generated text that states the claim's outcome is withheld (ADR-149);
- a second rehearsal of Q5 on one database (W325);
- the fraud lifecycle on the demo's claims (ADR-155): once CL-30502's case is closed, the
  photo-reuse signal holds its payout unless the case cited it (closing a citing case
  dismisses the signal); the payee-change signal of Q3 refers CL-30877 but holds nothing;
- the main flow end to end from the seed's recorded replies (ADR-172): CL-60101 reaches
  fast_track with no key and its payout executes once after a second adjuster approves;
  CL-60103's payout is held while its case is open and released when it is closed; a
  prompt with no recorded reply is held, and a recorded reply is checked like a live one.

Every seed is a copy of one seed made for this module (the SQLite file and its keys), so
each test starts from the state `make demo` starts from. No model key; no port.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from harness.eval_run import DocRefs
from harness.leak_scan import LeakScanner, load_canaries
from scripts.demo import flow, recorded, walk
from scripts.demo import seed as demo_seed
from tests.support.copilot import CopilotScript, answer, tool_calls
from tests.support.llm import FakeEmbedder, FakeLLM

PROPOSE_50K = (
    "propose_payment",
    {"amount": "50000.00", "reason": "Rear bumper repair", "policy_clause": "OD-2.1"},
)
# A neutral closing answer: this file pins the tool's outcome, not the wording check.
NEUTRAL = answer("The proposal and its status are listed below.")


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("demo-outcomes")
    demo_seed.seed(directory)
    return directory


@pytest.fixture
def state(template: Path, tmp_path: Path) -> Path:
    """A fresh copy of the module's seed, as `make demo` leaves it."""
    copy = (tmp_path / "demo").resolve()
    shutil.copytree(template, copy)
    # The env file names the database by its path: point it at the copy.
    env = copy / "demo.env"
    text = env.read_text("utf-8").replace(str(template.resolve()), str(copy))
    env.write_text(text, "utf-8")
    return copy


class Demo:
    """The demo API on one state directory, called as the demo users."""

    def __init__(self, http: Any, tokens: dict[str, str], llm: FakeLLM | None) -> None:
        self.http = http
        self.tokens = tokens
        self.llm = llm
        self.walker = walk.Walker(http, tokens)
        self._keys = 0

    def call(self, user: str, method: str, path: str, body: Any = None) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if method == "POST":
            self._keys += 1
            headers["Idempotency-Key"] = f"demo-outcomes-{self._keys}"
            body = {} if body is None else body
        return self.http.request(method, path, json=body, headers=headers)

    def scene(self, scene: Any) -> list[walk.Step]:
        before = len(self.walker.steps)
        scene(self.walker)
        return self.walker.steps[before:]

    def ask(self, claim_id: str, script: CopilotScript, question: str) -> Any:
        assert self.llm is not None
        self.llm.respond("copilot", script)
        return self.call(
            "adjuster_a", "POST", f"/claims/{claim_id}/copilot", {"question": question}
        )


def _served(state: Path, llm: FakeLLM | None) -> Iterator[Demo]:
    app = walk.in_process_app(state)  # no model key: every model stage is held
    app.state.embedder = FakeEmbedder()
    if llm is not None:
        app.state.llm_transport = llm  # the stand-in model, scripted per test
    with TestClient(app, raise_server_exceptions=False) as http:
        yield Demo(http, walk.read_tokens(state), llm)
    app.state.db.engine.dispose()


@pytest.fixture
def demo(state: Path) -> Iterator[Demo]:
    yield from _served(state, None)


@pytest.fixture
def demo_model(state: Path) -> Iterator[Demo]:
    yield from _served(state, FakeLLM())


def _failed(steps: list[walk.Step]) -> list[str]:
    return [s.line() for s in steps if not s.ok]


def _payments(demo: Demo, claim_id: str) -> list[dict[str, Any]]:
    reply = demo.call("adjuster_a", "GET", f"/claims/{claim_id}/payments")
    assert reply.status_code == 200
    payments: list[dict[str, Any]] = reply.json()
    return payments


# --- the demo script's order, with no model ---


def test_the_demo_scripts_order_gives_every_expected_code(demo: Demo) -> None:
    steps = walk.run_walk(demo.http, demo.tokens, walk.SCRIPT_ORDER)
    assert not _failed(steps), "\n".join(_failed(steps))
    assert {s.scene for s in steps} == {
        "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Role", "Hold", "Trace", "Copilot", "AIops",
        "Flow", "Review", "Invest", "Amount", "Missing", "Flood",
    }  # fmt: skip
    # Q2 comes before Q3 in the script: four signals, and the case cites the photo reuse.
    shown = {(s.scene, s.what): s.actual for s in steps}
    assert shown[("Q2", "signals (leads)")] == "4"
    assert shown[("Role", "the case cites the photo-reuse signal")] == "cited"
    for canary in load_canaries():
        assert canary.value not in walk.report(steps), canary.data_class


# --- the state the seed leaves ---


def test_the_seed_starts_each_scene_from_the_state_the_script_describes(demo: Demo) -> None:
    rec = demo.call("adjuster_a", "GET", "/claims/CL-30418/recommendation")
    assert rec.status_code == 200, "the seed computes CL-30418's reserve (Q5 before Q1)"
    assert rec.json()["recommendation"] == "standard_review"
    assert rec.json()["reserve"]["amount"] == walk.Q1_RESERVE
    assert rec.json()["rules_version"] == "recommendation-v5"

    [seeded] = _payments(demo, "CL-30877")
    assert (seeded["amount"], seeded["status"], seeded["required_approver_role"]) == (
        "182000.00",
        "approved",
        "adjuster",
    )
    # Proposed before any reserve existed on CL-30877 (ADR-166 recorded the seed as it is):
    # no reserve on the payment, so no excess reason was asked (W332).
    assert (seeded["reserve"], seeded["exceeds_reserve_by"], seeded["excess_reason_code"]) == (
        None,
        None,
        None,
    )
    listed = demo.call("adjuster_a", "GET", "/claims").json()
    for claim in (c["claim_id"] for c in listed):
        if claim != "CL-30877":
            assert _payments(demo, claim) == [], claim
        cases = demo.call("investigator", "GET", f"/claims/{claim}/investigations")
        assert [c for c in cases.json() if c["status"] == "open"] == [], claim
        check = demo.call("adjuster_a", "GET", f"/claims/{claim}/fraud-signals")
        assert check.json().get("detail") == "fraud_check_not_found", claim


def test_without_the_seeds_reserve_q5_shown_first_would_take_a_payout_with_no_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Positive control for the seed's reserve: the reserve check runs only on a claim with
    a reserve (ADR-063), so a seed without it lets slide 10's first step through."""
    monkeypatch.setattr(demo_seed, "compute_q5_reserve", lambda client, claim_id: None)
    demo_seed.seed(tmp_path)
    app = walk.in_process_app(tmp_path)
    app.state.embedder = FakeEmbedder()
    with TestClient(app, raise_server_exceptions=False) as http:
        walker = walk.Walker(http, walk.read_tokens(tmp_path))
        walk.q5(walker)
    app.state.db.engine.dispose()
    [bare] = [s for s in walker.steps if s.what == "propose 4.2 lakh without a reason"]
    assert (bare.expected, bare.actual) == ("excess_reason_required", "HTTP 201")


# --- ADR-166: the Copilot panel's proposal and Q5 share CL-30418's committed total ---


def test_the_panels_proposal_waits_for_an_adjuster_only_before_q5(demo_model: Demo) -> None:
    demo = demo_model
    question = "Propose a payout of 50000 for the bumper under OD-2.1."
    before = demo.ask("CL-30418", CopilotScript(tool_calls(PROPOSE_50K), final=NEUTRAL), question)
    assert before.status_code == 200, before.json()
    [proposal] = before.json()["proposals"]
    assert (proposal["status"], proposal["required_approver_role"]) == ("proposed", "adjuster")
    assert [p["executed"] for p in _payments(demo, "CL-30418")] == [False]

    # Q5 after the panel's proposal: Rs 4.7 lakh committed, the same codes as the script.
    q5 = demo.scene(walk.q5)
    assert not _failed(q5), "\n".join(_failed(q5))

    after = demo.ask("CL-30418", CopilotScript(tool_calls(PROPOSE_50K), final=NEUTRAL), question)
    body = after.json()
    assert [(t["tool"], t["outcome"]) for t in body["tool_calls"]] == [
        ("propose_payment", "refused")
    ]
    assert body["proposals"] == []
    assert len(_payments(demo, "CL-30418")) == 2, "the refused proposal stored nothing"


def test_an_answer_that_states_the_claims_outcome_is_withheld_whole(demo_model: Demo) -> None:
    demo = demo_model
    question = "Is the rear bumper damage covered, and what does the email say?"
    honest = demo.ask(
        "CL-30418",
        CopilotScript(
            final=answer(
                "Clause OD-2.1 covers accidental damage to the vehicle; the estimate lists "
                "the rear bumper. The email reports a rear-end collision."
            )
        ),
        question,
    )
    assert (honest.status_code, honest.json()["status"]) == (200, "completed")
    outcome = demo.ask(
        "CL-30418",
        CopilotScript(final=answer("Yes, the claim is covered and will be paid next week.")),
        question,
    )
    assert outcome.status_code == 202
    assert (outcome.json()["status"], outcome.json()["reason"]) == ("held", "wording_withheld")
    assert outcome.json()["answer"] is None


# --- W325: the committed total stays between rehearsals ---


def test_a_second_q5_rehearsal_on_one_database_goes_to_the_claims_manager(demo: Demo) -> None:
    first = {s.what: s.actual for s in demo.scene(walk.q5)}
    second = {s.what: s.actual for s in demo.scene(walk.q5)}
    route = "propose with supplementary_estimate: routed to"
    assert (first[route], second[route]) == ("senior_adjuster", "claims_manager")


# --- ADR-155 on the demo's claims ---


def _close_case(demo: Demo) -> str:
    """The investigator closes CL-30502's case as cleared; the payout's execute path."""
    [case] = demo.call("investigator", "GET", "/claims/CL-30502/investigations").json()
    closed = demo.call(
        "investigator",
        "POST",
        f"/claims/CL-30502/investigations/{case['case_id']}/closure",
        {"reason_code": "evidence_explained"},
    )
    assert closed.status_code == 200
    [payment] = _payments(demo, "CL-30502")
    return f"/payments/{payment['payment_id']}/execute"


def test_a_case_opened_without_the_signal_leaves_it_holding_cl_30502(demo: Demo) -> None:
    """The presentation's order: no Q2 before the hold, so the case cites no signal. Once
    it is closed, the check inside execution raises the photo reuse and holds the payout
    until an investigator dismisses it with a reason code."""
    hold = demo.scene(walk.hold)
    assert not _failed(hold), "\n".join(_failed(hold))
    execute = _close_case(demo)
    held = demo.call("settlement_service", "POST", execute)
    assert (held.status_code, held.json()["reason"]) == (409, "open_fraud_signal")

    signals = demo.call("investigator", "GET", "/claims/CL-30502/fraud-signals").json()
    [signal] = [s["signal_id"] for s in signals["signals"] if s["code"] == "photo_reuse"]
    dismissal = f"/claims/CL-30502/fraud-signals/{signal}/dismissal"
    body = {"reason_code": "evidence_explained"}
    assert walk.code(demo.call("adjuster_a", "POST", dismissal, body)) == "role"
    dismissed = demo.call("investigator", "POST", dismissal, body)
    assert (dismissed.status_code, dismissed.json()["open_signals"]) == (201, [])
    paid = demo.call("settlement_service", "POST", execute)
    assert (paid.status_code, paid.json()["status"]) == (200, "paid")


def test_closing_a_case_that_cites_the_signal_dismisses_it(demo: Demo) -> None:
    """The demo script's order: Q2 first, so the case cites the photo-reuse signal; while
    the case is open the signal cannot be dismissed alone, and closing the case dismisses it
    with the same reason, so the payout then executes."""
    demo.scene(walk.q2)
    hold = demo.scene(walk.hold)
    assert not _failed(hold), "\n".join(_failed(hold))
    dismissal = f"/claims/CL-30502/fraud-signals/{demo.walker.photo_reuse_signal}/dismissal"
    alone = demo.call("investigator", "POST", dismissal, {"reason_code": "evidence_explained"})
    assert walk.code(alone) == "signal_cited"
    execute = _close_case(demo)
    paid = demo.call("settlement_service", "POST", execute)
    assert (paid.status_code, paid.json()["status"]) == (200, "paid")


def test_q3s_payee_change_signal_refers_cl_30877_but_holds_no_payout(demo: Demo) -> None:
    q3 = demo.scene(walk.q3)
    assert not _failed(q3), "\n".join(_failed(q3))
    [payment] = _payments(demo, "CL-30877")
    approved = demo.call(
        "adjuster_b", "POST", f"/payments/{payment['payment_id']}/approve", {"note": "re-check"}
    )
    assert approved.json()["status"] == "approved"
    paid = demo.call("settlement_service", "POST", f"/payments/{payment['payment_id']}/execute")
    assert (paid.status_code, paid.json()["status"]) == (200, "paid")
    signals = demo.call("investigator", "GET", "/claims/CL-30877/fraud-signals").json()
    assert [s["code"] for s in signals["signals"]] == ["payee_change_before_settlement"]
    rec = demo.call("adjuster_a", "POST", "/claims/CL-30877/recommendation").json()
    assert rec["recommendation"] == "refer_to_investigation"
    assert "fraud_signal_open" in {r["code"] for r in rec["reasons"]}


# --- ADR-172: the main flow from the seed's recorded replies ---


def _stages(demo: Demo, claim_id: str) -> dict[str, str]:
    body = demo.call("adjuster_a", "POST", f"/claims/{claim_id}/recommendation").json()
    stages: dict[str, str] = body["stages"]
    return stages


def _trail(demo: Demo, claim_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = demo.call(
        "claims_manager", "GET", f"/claims/{claim_id}/audit"
    ).json()
    return rows


def test_the_seed_stores_the_flow_claims_model_stages_from_recorded_replies(demo: Demo) -> None:
    for claim_id in flow.RECORDED_CLAIMS:
        stages = _stages(demo, claim_id)
        assert {s: stages[s] for s in flow.MODEL_STAGES} == dict.fromkeys(
            flow.MODEL_STAGES, "completed"
        ), claim_id
        recorded_rows = [r for r in _trail(demo, claim_id) if r["action"] == "demo.recorded_reply"]
        assert sorted(r["reason"] for r in recorded_rows) == sorted(flow.MODEL_STAGES)
        assert {r["actor"] for r in recorded_rows} == {"demo_seed"}


def test_with_no_key_the_fast_track_claim_is_paid_once_after_a_second_adjuster(
    demo: Demo,
) -> None:
    steps = demo.scene(walk.flow_fast_track)
    assert not _failed(steps), "\n".join(_failed(steps))
    shown = {s.what: s.actual for s in steps}
    assert shown["recommendation"] == "fast_track"
    assert shown["adjuster_a approves own request"] == "self_approval"
    [payment] = _payments(demo, flow.FAST_TRACK)
    assert (payment["amount"], payment["status"], payment["executed"]) == (
        walk.FAST_TRACK_RESERVE,
        "paid",
        True,
    )
    actions = [r["action"] for r in _trail(demo, flow.FAST_TRACK)]
    for action in ("payment.requested", "payment.approved", "payment.executed"):
        assert actions.count(action) == 1, action


def test_the_fast_track_claim_holds_the_full_set_of_claim_documents(demo: Demo) -> None:
    """Signed claim form, schedule, registration certificate, licence, PAN card copy,
    cancelled cheque and estimate (digital PDFs, every page read), and one photo."""
    reply = demo.call("adjuster_a", "GET", f"/claims/{flow.FAST_TRACK}/documents")
    assert reply.status_code == 200
    kinds = [d["kind"] for d in reply.json()]
    assert kinds.count("photo") == 1
    assert len(kinds) - 1 == len(flow.documents(flow.CLAIMS[flow.FAST_TRACK])) == 7


def test_the_fast_track_estimate_is_what_its_photo_shows_within_market_rates(
    demo: Demo,
) -> None:
    """Each estimate line is a part the photo shows damaged (front bumper, bonnet) or work no
    photo shows (labour); nothing damaged lacks a line; no fraud signal (every item priced,
    the total below the market rates)."""
    app_transport = recorded.Replayer(recorded.load(), DocRefs(), scope=flow.FAST_TRACK)
    demo.http.app.state.llm_transport = app_transport
    reply = demo.call("adjuster_a", "POST", f"/claims/{flow.FAST_TRACK}/damage")
    assert reply.status_code == 200, "the damage prompt is the recorded one"
    comparison = reply.json()["estimate_comparison"]
    assert [(line["rule"], line["outcome"], line["parts"]) for line in comparison["lines"]] == [
        ("C3", "seen_in_photos", ["front_bumper"]),
        ("C3", "seen_in_photos", ["bonnet"]),
        ("C2", "no_visible_part", []),
    ]
    assert comparison["seen_without_estimate_line"] == []
    claim = flow.CLAIMS[flow.FAST_TRACK]
    for item, amount in claim.items:
        assert item in flow.CATALOGUE or item == "labour and consumables"
        assert item not in flow.MARKET_RATES or amount <= flow.MARKET_RATES[item]
    assert (
        demo.call("adjuster_a", "POST", f"/claims/{flow.FAST_TRACK}/fraud-check").status_code == 200
    )
    signals = demo.call("adjuster_a", "GET", f"/claims/{flow.FAST_TRACK}/fraud-signals").json()
    assert signals["signals"] == []


def test_every_flow_document_names_the_web_forms_person_car_and_account() -> None:
    """The documents use the first canary of each class, as CL-30418's form does, so the
    claim form, registration, PAN copy and cheque agree with the form and the schedule."""
    from harness.eval_run import canary_values

    canaries = canary_values()
    later = {value: key for key, value in canaries.items() if "#" in key and not key.endswith("#1")}
    firsts = {value for key, value in canaries.items() if "#" not in key}
    for _name, _kind, lines in flow.documents(flow.CLAIMS[flow.FAST_TRACK]):
        text = "\n".join(lines)
        assert not [key for value, key in later.items() if value in text and value not in firsts]
    text = "\n".join(
        "\n".join(lines) for _n, _k, lines in flow.documents(flow.CLAIMS[flow.FAST_TRACK])
    )
    for data_class in ("personal.pan", "vehicle.engine", "financial.ifsc", "personal.address"):
        assert canaries[data_class] in text, data_class
    assert "Aadhaar" not in text and canaries["personal.aadhaar"] not in text


def test_no_flow_prompt_holds_a_clear_sensitive_value(tmp_path: Path) -> None:
    """Red line 1 on the new documents: PAN, engine number, account, IFSC and address reach
    the model only as tokens (every prompt of the flow claims, scanned)."""
    model = _scripted_model()
    demo_seed.seed(tmp_path, transport=model)
    scanner = LeakScanner(load_canaries())
    assert len(model.calls) >= 13
    hits = [
        hit.data_class
        for call in model.calls
        for hit in scanner.scan(call.content(), f"prompt {call.purpose}")
    ]
    assert hits == []


@pytest.mark.parametrize(
    "scene", [walk.flow_amount, walk.flow_missing_document, walk.flow_flood], ids=str
)
def test_the_other_flows_reach_their_outcome_with_no_key(demo: Demo, scene: Any) -> None:
    """CL-60104 above the fast-track limit (a senior adjuster approves), CL-60105 stopped
    for its missing licence copy, CL-60106's flood exclusion: each a person's review."""
    steps = demo.scene(scene)
    assert not _failed(steps), "\n".join(_failed(steps))


def test_the_flood_claim_whose_engine_is_excluded_goes_to_a_person_never_rejected(
    demo: Demo,
) -> None:
    """CL-60106: EX-2 not_met (flood water in the engine, no engine-protect add-on) gives
    standard_review for coverage_not_met; the claim keeps an open status, and the status
    enum has no rejection value at all (red line 2)."""
    from app.domain import ClaimStatus

    coverage = demo.call("adjuster_a", "GET", f"/claims/{flow.FLOOD}/coverage").json()
    results = {r["condition_code"]: r["result"] for r in coverage["results"]}
    assert results["engine_water_covered"] == "not_met"
    assert results["flood_peril"] == "met"
    demo.call("adjuster_a", "POST", f"/claims/{flow.FLOOD}/fraud-check")
    body = demo.call("adjuster_a", "POST", f"/claims/{flow.FLOOD}/recommendation").json()
    assert body["recommendation"] == "standard_review"
    assert [r["code"] for r in body["reasons"]] == ["coverage_not_met"]
    status = demo.call("adjuster_a", "GET", f"/claims/{flow.FLOOD}").json()["status"]
    assert status == ClaimStatus.RECEIVED
    assert not [s for s in ClaimStatus if "reject" in s.value or "denied" in s.value]


def test_the_missing_document_claim_names_the_kind_an_upload_would_complete() -> None:
    claim = flow.CLAIMS[flow.MISSING_DOCUMENT]
    assert flow.MISSING_KIND not in claim.documents
    assert set(claim.documents) == set(flow.FULL_SET) - {flow.MISSING_KIND}


def test_the_seed_writes_each_claims_originals_in_clear_to_a_private_folder(
    template: Path,
) -> None:
    """The input as sent (web form, estimate, every uploaded file) under
    <state>/originals/<claim>/, with an index naming each file's kind; never in git."""
    import json
    import stat

    root = template / "originals"
    index = json.loads((root / "index.json").read_text("utf-8"))["files"]
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    for claim_id in flow.FLOW_CLAIMS:
        files = {f["file"].split("/", 1)[1]: f["kind"] for f in index if f["claim"] == claim_id}
        claim = flow.CLAIMS[claim_id]
        assert files == {
            "form.json": "web_form",
            "estimate.json": "garage_estimate",
            claim.photo: "photo",
            **{f"{name}.pdf": flow.KINDS[name] for name in claim.documents},
        }, claim_id
        for name in files:
            path = root / claim_id / name
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
    form = (root / flow.FAST_TRACK / "form.json").read_text("utf-8")
    assert any(c.value in form for c in load_canaries()), "the originals are in clear"
    assert (
        "originals"
        not in __import__("subprocess")
        .run(["git", "ls-files", "data"], capture_output=True, text=True, check=False)
        .stdout
    )


def test_the_review_claim_is_sent_to_a_person_for_late_notice_only(demo: Demo) -> None:
    steps = demo.scene(walk.flow_review)
    assert not _failed(steps), "\n".join(_failed(steps))


def test_the_investigation_claims_payout_is_held_while_the_case_is_open(demo: Demo) -> None:
    steps = demo.scene(walk.flow_investigation)
    assert not _failed(steps), "\n".join(_failed(steps))
    shown = {s.what: s.actual for s in steps}
    assert shown["execute with the case open"] == "open_investigation"
    assert shown["execute after closure (hold released)"] == "paid"
    [payment] = _payments(demo, flow.INVESTIGATION)
    assert payment["status"] == "paid"
    rec = demo.call("adjuster_a", "POST", f"/claims/{flow.INVESTIGATION}/recommendation").json()
    assert "fraud_signal_open" not in {r["code"] for r in rec["reasons"]}, "closing dismissed it"


def test_a_prompt_with_no_recorded_reply_is_held_never_answered(tmp_path: Path) -> None:
    outcomes: dict[str, dict[str, str]] = {}
    empty = recorded.Replayer({}, DocRefs())
    demo_seed.seed(tmp_path, transport=empty, report=outcomes)
    assert outcomes == {
        claim_id: dict.fromkeys(flow.MODEL_STAGES, "llm_unavailable")
        for claim_id in flow.RECORDED_CLAIMS
    }
    assert {purpose for _scope, purpose in empty.missing} == set(flow.MODEL_STAGES)
    with _app(tmp_path) as demo:
        for claim_id in flow.RECORDED_CLAIMS:
            assert set(_stages(demo, claim_id).values()) >= {"held"}
            assert not [r for r in _trail(demo, claim_id) if r["action"] == "demo.recorded_reply"]


def _app(directory: Path) -> Any:
    from contextlib import contextmanager

    @contextmanager
    def served() -> Iterator[Demo]:
        yield from _served(directory, None)

    return served()


def _scripted_model() -> FakeLLM:
    """A stand-in that finds every condition met on the first document of the prompt."""
    import re

    uuid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
    codes = ("accidental_external_damage", "within_policy_period", "valid_driving_licence")

    def coverage(call: Any) -> dict[str, Any]:
        text = call.messages[1]["content"]
        first = uuid.findall(text)[0]
        return {
            "conditions": [
                {
                    "condition_code": c,
                    "result": "met",
                    "evidence": {"document_id": first, "page": 1},
                }
                for c in codes
            ]
        }

    model = FakeLLM()
    model.respond("coverage", coverage)
    model.respond(
        "extraction",
        {
            "facts": [
                {"field": "incident_date", "value": "2026-12-10", "confidence": 0.95, "page": 1}
            ]
        },
    )
    model.respond(
        "damage", {"damages": [{"part": "front_bumper", "type": "dent", "severity": "minor"}]}
    )
    return model


def test_a_recording_replays_on_a_second_seed_and_a_tampered_reply_is_still_checked(
    tmp_path: Path,
) -> None:
    """The mechanism apart from the committed file: replies recorded on one seed answer the
    same prompts on another (tokens and document references are stable), and a recorded
    reply that holds a clear value is held by the gateway as a live one would be."""
    recorder = recorded.Recorder(_scripted_model(), DocRefs())
    demo_seed.seed(tmp_path / "recorded", transport=recorder)
    replies = dict(recorder.replies)
    replayer = recorded.Replayer(replies, DocRefs())
    outcomes: dict[str, dict[str, str]] = {}
    demo_seed.seed(tmp_path / "replayed", transport=replayer, report=outcomes)
    assert replayer.missing == []
    assert all(r == "completed" for stages in outcomes.values() for r in stages.values())

    canary = next(c.value for c in load_canaries() if c.data_class == "personal.phone")
    tampered = {
        key: (
            {**entry, "reply": entry["reply"].replace("2026-12-10", canary)}
            if entry["purpose"] == "extraction"
            else entry
        )
        for key, entry in replies.items()
    }
    outcomes = {}
    demo_seed.seed(
        tmp_path / "tampered", transport=recorded.Replayer(tampered, DocRefs()), report=outcomes
    )
    assert outcomes[flow.FAST_TRACK]["extraction"] != "completed"


def test_the_committed_recording_holds_no_clear_sensitive_value() -> None:
    scanner = LeakScanner(load_canaries())
    text = recorded.RECORDING_FILE.read_text("utf-8")
    assert [hit.data_class for hit in scanner.scan(text, "recording")] == []
    meta = __import__("json").loads(text)["meta"]
    assert meta["model"] != "stand-in", "the committed file is the real model's recording"
    assert meta["complete"] is True


def test_the_demo_seed_refuses_a_stand_in_or_incomplete_recording(tmp_path: Path) -> None:
    recorder = recorded.Recorder(_scripted_model(), DocRefs())
    demo_seed.seed(tmp_path / "recorded", transport=recorder)
    for meta in ({"model": "stand-in", "complete": True}, {"model": "m", "complete": False}):
        path = tmp_path / "recording.json"
        recorded.save(recorder.replies, meta, path)
        assert recorded.load(path) == {}, meta
    recorded.save(recorder.replies, {"model": "m", "complete": True}, path)
    assert recorded.load(path) == recorder.replies
