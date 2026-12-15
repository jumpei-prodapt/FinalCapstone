"""LEAK-TRACES: no canary value in any trace span (red line 1, ADR-079).

The tracer is in-house (`app/tracing.py`): `Tracer(exporter).span(name, **attributes)`
as a context manager; attributes pass an allow-list like `log_event` (names in
`ALLOWED_ATTRIBUTES`, scalars only, strings cut to 80 characters); only the number of
dropped attributes is kept (a name could itself be a value), and an error records its
type only. The app hands every
finished span to `app.state.span_exporter.export(span)`, read when the span ends; the
tests put a recorder there (tests/support/tracing.py) that renders every field of every
span for the scanner.

The end-to-end test runs a claim with every canary through intake, extraction, coverage,
search, a copilot conversation (every tool, a held answer, the model down) and two
summaries, plus a request whose raw path is an account number. Positive controls: the
spans exist for each step, are nested under their request, and the canary values really
went through the system.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.copilot import (
    READ_TOOLS,
    CopilotScript,
    answer,
    ask,
    echo_data,
    sign_in_others,
    summarise,
    summary_reply,
    tool_calls,
    upload_injury_report,
)
from tests.support.forms import canary
from tests.support.fraud import fixture
from tests.support.llm import FakeLLM
from tests.support.tracing import SpanRecorder

SCANNER = LeakScanner.from_file()
SENSITIVE_NAME = f"{canary('vehicle.plate')} {canary('personal.name')}"
# Attribute names that would carry content. None of them may be allow-listed.
CONTENT_NAMES = {
    "text",
    "query",
    "question",
    "answer",
    "prompt",
    "messages",
    "reply",
    "content",
    "body",
    "url",
    "path",
    "raw_path",
    "args",
    "arguments",
    "result",
    "note",
    "exception",
    "message",
    "traceback",
    "stack",
    "filename",
    "payee",
    "account",
    "name",
    "email",
    "phone",
}
SPAN_NAMES = {"http.request", "llm.complete", "llm.embed", "copilot.run", "copilot.tool"}


def _no_hits(recorder: SpanRecorder) -> None:
    hits = SCANNER.scan_many(recorder.texts())
    assert hits == [], "\n".join(map(str, hits))


# --- the tracer itself ---


@pytest.mark.req("LEAK-TRACES")
def test_the_tracer_keeps_only_allow_listed_scalar_attributes() -> None:
    from app.tracing import ALLOWED_ATTRIBUTES, Tracer

    assert not CONTENT_NAMES & set(ALLOWED_ATTRIBUTES), sorted(
        CONTENT_NAMES & set(ALLOWED_ATTRIBUTES)
    )
    recorder = SpanRecorder()
    tracer = Tracer(recorder)
    secret = canary("financial.account")

    with tracer.span(
        "copilot.tool",
        tool="document_search",
        claim_id="CL-30418",
        query=secret,
        text=f"pay {secret}",
        result={"account": secret},
        stage={"account": secret},  # an allowed name with a value that is not a scalar
        **{canary("personal.email"): "a value passed as a name"},
    ) as span:
        span.set(outcome="ok", answer=secret, reason="x" * 200)

    [finished] = recorder.spans
    assert finished.name == "copilot.tool"
    attributes = recorder.attributes(finished)
    assert {k: attributes[k] for k in ("tool", "claim_id", "outcome")} == {
        "tool": "document_search",
        "claim_id": "CL-30418",
        "outcome": "ok",
    }, attributes
    assert len(attributes["reason"]) <= 80, "strings are cut"
    assert set(attributes) <= set(ALLOWED_ATTRIBUTES), sorted(attributes)
    assert finished.dropped_attributes == 6, "only the count of dropped attributes is kept"
    _no_hits(recorder)


@pytest.mark.req("LEAK-TRACES")
def test_an_error_in_a_span_records_its_type_only() -> None:
    from app.tracing import Tracer

    recorder = SpanRecorder()
    tracer = Tracer(recorder)
    secret = canary("personal.phone")

    with pytest.raises(RuntimeError), tracer.span("llm.complete", stage="copilot"):
        raise RuntimeError(f"upstream echoed the caller {secret}")

    [finished] = recorder.spans
    assert finished.status == "error"
    assert recorder.attributes(finished).get("error_type") == "RuntimeError"
    _no_hits(recorder)


@pytest.mark.req("LEAK-TRACES")
def test_nested_spans_share_a_trace_and_point_to_their_parent() -> None:
    from app.tracing import Tracer

    recorder = SpanRecorder()
    tracer = Tracer(recorder)
    with tracer.span("http.request", method="POST"), tracer.span("llm.complete", stage="copilot"):
        pass

    child, parent = recorder.spans  # a span is exported when it ends
    assert (child.name, parent.name) == ("llm.complete", "http.request")
    assert child.trace_id == parent.trace_id and child.span_id != parent.span_id
    assert child.parent_span_id == parent.span_id and parent.parent_span_id is None


# --- the whole system ---


@pytest.fixture
def spans(app: FastAPI) -> SpanRecorder:
    recorder = SpanRecorder()
    app.state.span_exporter = recorder
    return recorder


def _every_canary_claim(api: Api) -> tuple[str, list[str]]:
    claim_id = api.submitted_claim_id()
    ids = []
    for kind, suffix, build, content_type in [
        ("email", "eml", free_text.every_canary_email, documents.EML),
        ("transcript", "txt", free_text.every_canary_transcript, documents.TEXT),
        ("document", "pdf", free_text.every_canary_report_pdf, documents.PDF),
    ]:
        uploaded = api.uploaded(kind, f"{SENSITIVE_NAME}.{suffix}", build(), content_type, claim_id)
        ids.append(str(uploaded["document_id"]))
    return claim_id, ids


def _copilot_conversation(api: Api, fake_llm: FakeLLM, claim_id: str) -> None:
    """Every tool, a question carrying values the adjuster pasted in, a reply that repeats
    a clear value (held by the gateway) and the model down with a value in its error."""
    # Every tool, the question carrying values the adjuster pasted in.
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(*[(tool, {}) for tool in READ_TOOLS if tool != "document_search"]),
            tool_calls(
                ("document_search", {"query": "where should the claim be paid"}),
                (
                    "propose_payment",
                    {"amount": "150000.00", "reason": "Garage estimate", "policy_clause": "OD-2.1"},
                ),
            ),
            echo_data,
        ),
    )
    question = (
        f"Is {canary('vehicle.plate')} covered, and can we pay account "
        f"{canary('financial.account')} for {canary('personal.name')}?"
    )
    assert ask(api, claim_id, question).status_code == 200
    # A reply that repeats a clear value: the gateway holds it.
    fake_llm.respond(
        "copilot", CopilotScript(answer(f"Call the claimant on {canary('personal.phone')}."))
    )
    assert ask(api, claim_id, "How do I reach the claimant?").status_code == 202
    # The model down, its error quoting a value.
    fake_llm.respond("copilot", RuntimeError(f"upstream echoed {canary('personal.email')}"))
    assert ask(api, claim_id, "Anything else?").status_code == 202


@pytest.mark.req("LEAK-TRACES")
def test_no_canary_in_any_span_of_requests_llm_calls_copilot_tools_and_summaries(
    api: Api, db: Database, fake_llm: FakeLLM, spans: SpanRecorder, log_capture: LogCapture
) -> None:
    from app.tracing import ALLOWED_ATTRIBUTES

    sign_in_others(api, db)
    claim_id, document_ids = _every_canary_claim(api)
    api.load_wording()
    assert api.load_repair_rates().status_code in (200, 201)
    api.submit_estimate(claim_id, fixture("CL-30418", "estimate.json"))
    api.extract(claim_id)
    api.assess_coverage(claim_id)
    api.search(claim_id, f"payment to account {canary('financial.account')}")
    _copilot_conversation(api, fake_llm, claim_id)
    fake_llm.respond("summary", summary_reply(("A rear-end collision is reported.", [1])))
    assert summarise(api, document_ids[2], "adj_a").status_code == 200
    report = upload_injury_report(api, claim_id)
    assert summarise(api, str(report["document_id"]), "injury").status_code == 200
    raw_path = api.call("adj_a", "GET", f"/claims/{canary('financial.account')}")
    assert raw_path.status_code in (404, 422)

    # Controls: the values went through the system, and the spans cover each step.
    assert SCANNER.scan(free_text.every_canary_letter(), "control"), "the scanner sees canaries"
    assert any("tok_" in call.content() for call in fake_llm.of("copilot"))
    assert SPAN_NAMES | {"summary.run"} <= set(spans.names()), sorted(set(spans.names()))
    tools = {spans.attributes(s).get("tool") for s in spans.named("copilot.tool")}
    assert tools == {*READ_TOOLS, "propose_payment"}, tools
    stages = {spans.attributes(s).get("stage") for s in spans.named("llm.complete")}
    assert {"extraction", "coverage", "copilot", "summary"} <= stages, stages
    routes = {spans.attributes(s).get("route") for s in spans.named("http.request")}
    assert "/claims/{claim_id}/copilot" in routes and "/documents/{document_id}/summary" in routes
    requests = spans.named("http.request")
    route_of = {s.trace_id: spans.attributes(s).get("route") for s in requests}
    assert len(route_of) == len(requests), "each request has its own trace"
    expected_route = {
        ("llm.complete", "copilot"): "/claims/{claim_id}/copilot",
        ("llm.complete", "summary"): "/documents/{document_id}/summary",
        ("copilot.tool", None): "/claims/{claim_id}/copilot",
        ("copilot.run", None): "/claims/{claim_id}/copilot",
        ("summary.run", None): "/documents/{document_id}/summary",
    }
    for span in spans.spans:
        assert span.trace_id in route_of, f"{span.name} is not under a request"
        stage = spans.attributes(span).get("stage") if span.name == "llm.complete" else None
        if (span.name, stage) in expected_route:
            assert route_of[span.trace_id] == expected_route[(span.name, stage)], span.name
        assert set(spans.attributes(span)) <= set(ALLOWED_ATTRIBUTES), (
            span.name,
            sorted(spans.attributes(span)),
        )
    down = [
        spans.attributes(s)
        for s in spans.named("llm.complete")
        if s.status == "error" and spans.attributes(s).get("stage") == "copilot"
    ]
    assert any(a.get("error_type") for a in down), "control: the model-down call is in a span"

    _no_hits(spans)
    # The same run leaves no value in the copilot's prompts, the API's answers or the logs.
    copilot_prompts = [(w, text) for w, text in fake_llm.prompts() if ":copilot:" in w]
    hits = SCANNER.scan_many([*copilot_prompts, *api.responses, *log_capture.texts()])
    assert hits == [], "\n".join(map(str, hits))


@pytest.mark.req("LEAK-TRACES")
def test_a_span_never_holds_the_raw_path(api: Api, spans: SpanRecorder) -> None:
    calls = (
        ("GET", f"/claims/{canary('vehicle.plate')}"),
        ("POST", f"/claims/{canary('financial.account')}/copilot"),
        ("POST", f"/documents/{canary('personal.aadhaar')}/summary"),
        ("GET", f"/investigations/{canary('personal.pan')}/notes"),
        ("GET", f"/no-such-route/{canary('personal.phone')}"),
    )
    for method, path in calls:
        api.call("adj_a", method, path, json={"question": "x"} if method == "POST" else None)
    requests: list[Any] = spans.named("http.request")
    assert len(requests) == len(calls), "control: each request has its span"
    routes = [spans.attributes(s).get("route") for s in requests]
    assert all(r == "unmatched" or (isinstance(r, str) and "{" in r) for r in routes), routes
    _no_hits(spans)


@pytest.mark.req("LEAK-TRACES")
def test_no_canary_in_the_stored_spans_or_the_trace_views(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    """The default exporter writes spans to the database (ADR-115): neither the rows nor
    what the trace views return hold a value."""
    sign_in_others(api, db)
    claim_id, document_ids = _every_canary_claim(api)
    api.load_wording()
    api.extract(claim_id)
    api.assess_coverage(claim_id)
    api.search(claim_id, f"payment to account {canary('financial.account')}")
    _copilot_conversation(api, fake_llm, claim_id)
    fake_llm.respond("summary", summary_reply(("A rear-end collision is reported.", [1])))
    assert summarise(api, document_ids[2], "adj_a").status_code == 200
    api.call("adj_a", "GET", f"/claims/{canary('financial.account')}")
    api.call("adj_a", canary("personal.phone").replace(" ", ""), f"/claims/{claim_id}")

    with db.engine.connect() as connection:
        stored = [
            (f"row:{table}", repr(tuple(row)))
            for table in ("trace_spans", "trace_claims")
            for row in connection.execute(text(f"SELECT * FROM {table}"))  # noqa: S608
        ]
    views = [
        api.call("manager", "GET", f"/claims/{claim_id}/trace"),
        api.call("manager", "GET", "/audit/security-events"),
    ]
    assert [v.status_code for v in views] == [200, 200]
    names = {s["name"] for s in views[0].json()["spans"]}
    assert {"http.request", "llm.complete", "copilot.tool", "summary.run"} <= names, names
    assert len(stored) > len(views[0].json()["spans"]) > 0, "control: rows were written"

    hits = SCANNER.scan_many([*stored, *((f"view:{v.url}", v.text) for v in views)])
    assert hits == [], "\n".join(map(str, hits))
