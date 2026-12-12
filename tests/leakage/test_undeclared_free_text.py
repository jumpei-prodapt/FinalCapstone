"""Leakage of values that no form field declares, typed into free text.

A caller or an email mentions an Aadhaar number, a PAN, a diagnosis or a UPI id that the
submission never declares. Masking of declared values cannot catch these; recognisers
must (docs/adr/ADR-024-free-text-recogniser-scope.md).

LEAK-UNDECLARED-FREE-TEXT: every free-text channel (an email, a call transcript, a
document's text layer, the claim description, a payment reason, an upload's file name)
is tokenised before it is stored or returned. The documents carry every canary with no
claim to borrow declared values from, so only recognisers can pass. The sinks scanned
here are the API responses, every database row, every file under the test's directory
(the working directory during the test), logs and audit details. Prompts and vectors are
built from what intake stores; LEAK-LLM-PROMPT and LEAK-VECTOR scan those sinks and should
feed the same texts (tests/support/free_text.py).

LEAK-LOGS and LEAK-ERRORS below cover the sinks that existed before slice 1.

Each zero-hit scan has a positive control: the input really carries the canaries, the
storage scan really sees a planted value, and the text is kept as tokens, not dropped.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Column, LargeBinary, MetaData, Table, Text, insert, select

from app import audit
from app.config import Settings
from app.db import Database
from harness.leak_scan import CANARY_FILE, LeakScanner
from tests.conftest import LogCapture
from tests.support import documents, free_text
from tests.support.api import Api, new_key
from tests.support.forms import canary, cl_30418_form

SCANNER = LeakScanner.from_file()
REQUIRED_CLASSES = set(json.loads(CANARY_FILE.read_text(encoding="utf-8"))["required_data_classes"])
UNDECLARED = {"personal.aadhaar", "personal.pan", "health.diagnosis", "financial.upi"}
TOKEN = re.compile(r"\btok_[a-z]+_[a-z0-9]+")
APP_DIR = Path(__file__).resolve().parents[2] / "app"


@pytest.fixture
def settings(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Run the app from the test's directory, so a file it writes by a relative path lands
    where the storage scan looks (the database itself lives there on SQLite)."""
    monkeypatch.chdir(tmp_path)
    return settings


def _undeclared_text() -> str:
    return (
        f"Caller gave Aadhaar {canary('personal.aadhaar')} and PAN {canary('personal.pan')}; "
        f"the driver was treated for {canary('health.diagnosis')}. "
        f"Refund any excess to {canary('financial.upi')}."
    )


def _form_with_undeclared_values(**overrides: Any) -> dict[str, Any]:
    form = cl_30418_form(**overrides)
    form["description"] = "Rear-end collision at a signal. " + _undeclared_text()
    return form


def _cell_text(value: object) -> str:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("latin-1")  # raw bytes, so clear text inside is seen
    return repr(value)


def _storage_texts(db: Database, root: Path) -> list[tuple[str, str]]:
    """Every row of every table, and every file under root (SQLite keeps the database
    there, so even freed pages are read)."""
    texts = []
    metadata = MetaData()
    metadata.reflect(db.engine)
    with db.engine.connect() as connection:
        for table in metadata.sorted_tables:
            for row in connection.execute(select(table)):
                texts.append((f"db:{table.name}", " ".join(_cell_text(v) for v in row)))
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        texts.append((f"file:{path.relative_to(root)}", path.read_bytes().decode("latin-1")))
    return texts


def _assert_tokenised_not_dropped(text: object, values: int, kept: tuple[str, ...]) -> None:
    assert isinstance(text, str) and text, "the text is kept (tokenised), not dropped"
    tokens = set(TOKEN.findall(text))
    assert len(tokens) >= values, (
        f"each of the {values} sensitive values becomes a token; {len(tokens)} distinct found"
    )
    lost = [phrase for phrase in kept if phrase not in text]
    assert lost == [], f"the rest of the text survives; missing {lost}"


def _assert_no_hits(*sinks: list[tuple[str, str]]) -> None:
    hits = SCANNER.scan_many(item for sink in sinks for item in sink)
    assert hits == [], "\n".join(map(str, hits))


# --- the documents: every canary, no declaring field, no claim to link to ---

SENSITIVE_NAME = f"{canary('vehicle.plate')} {canary('personal.name')}"  # file names are typed

Channel = tuple[str, str, Callable[[], bytes], str, Callable[[bytes], str]]
CHANNELS: dict[str, Channel] = {
    "email": (
        "email",
        f"{SENSITIVE_NAME}.eml",
        free_text.every_canary_email,
        documents.EML,
        documents.email_text,
    ),
    "transcript": (
        "transcript",
        f"{SENSITIVE_NAME}.txt",
        free_text.every_canary_transcript,
        documents.TEXT,
        lambda raw: raw.decode("utf-8"),
    ),
    "document-text-layer": (
        "document",
        f"{SENSITIVE_NAME}.pdf",
        free_text.every_canary_report_pdf,
        documents.PDF,
        lambda raw: raw.decode("latin-1"),
    ),
}
KEPT_PHRASES = ("rear bumper", "Chassis number", "IFSC", "UPI id")


@pytest.mark.parametrize("channel", sorted(CHANNELS))
def test_each_document_carries_every_required_class(channel: str) -> None:
    """Positive control for the scans below: the input (read back as a reader would) holds
    a value of every required class, and its file name holds values too."""
    _kind, filename, build, _content_type, readable = CHANNELS[channel]
    found = {hit.data_class for hit in SCANNER.scan(readable(build()))}
    assert found == REQUIRED_CLASSES, sorted(REQUIRED_CLASSES - found)
    assert {hit.data_class for hit in SCANNER.scan(filename)} == {"vehicle.plate", "personal.name"}


def test_the_input_carries_every_undeclared_canary() -> None:
    """Positive control for the form scans, and proof that no form field declares them."""
    form = _form_with_undeclared_values()
    assert {hit.data_class for hit in SCANNER.scan(form["description"])} == UNDECLARED
    declared = {k: v for k, v in form.items() if k != "description"}
    assert not {hit.data_class for hit in SCANNER.scan(repr(declared))} & UNDECLARED


def test_the_form_and_reason_text_carry_values_the_form_does_not_declare() -> None:
    """Positive control for the claim-form and payment-reason tests below."""
    text, declared = free_text.undeclared_in_cl_30418(), repr(cl_30418_form())
    values = [canary(data_class, nth) for data_class, nth in free_text.UNDECLARED_IN_CL_30418]
    assert [value for value in values if value not in text] == []
    assert [value for value in values if value in declared] == []


def test_the_storage_scan_sees_a_planted_value(db: Database, tmp_path: Path) -> None:
    """Positive control: a clear value in a text column, in a binary column and in a file
    under the test's directory is each found."""
    probe = Table("leak_probe", MetaData(), Column("note", Text), Column("blob", LargeBinary))
    probe.create(db.engine)
    try:
        with db.engine.begin() as connection:
            connection.execute(
                insert(probe).values(
                    note=f"plate {canary('vehicle.plate')}",
                    blob=f"upi {canary('financial.upi')}".encode(),
                )
            )
        (tmp_path / "stray").mkdir()
        (tmp_path / "stray" / "original.bin").write_bytes(canary("personal.pan").encode())

        hits = SCANNER.scan_many(_storage_texts(db, tmp_path))
    finally:
        probe.drop(db.engine)

    found = {(hit.where.split(":")[0], hit.data_class) for hit in hits}
    assert {("db", "vehicle.plate"), ("db", "financial.upi"), ("file", "personal.pan")} <= found


# --- LEAK-UNDECLARED-FREE-TEXT ---


@pytest.mark.req("LEAK-UNDECLARED-FREE-TEXT")
@pytest.mark.parametrize("channel", sorted(CHANNELS))
def test_free_text_in_a_document_is_tokenised_before_storage_and_responses(
    api: Api, db: Database, log_capture: LogCapture, tmp_path: Path, channel: str
) -> None:
    kind, filename, build, content_type, _readable = CHANNELS[channel]

    uploaded = api.upload(kind, filename, build(), content_type)

    assert uploaded.status_code == 201, f"POST /intake/documents -> {uploaded.status_code}"
    body = uploaded.json()
    assert body["link"] == "needs_review", "no claim exists, so nothing may be linked"
    view = api.document(body["document_id"])
    stored = _storage_texts(db, tmp_path)
    assert any("Chassis number" in text for _where, text in stored), (
        "the document's text is stored where this scan looks"
    )

    _assert_no_hits(api.responses, stored, log_capture.texts())
    _assert_tokenised_not_dropped(view["text"], free_text.EVERY_CANARY_COUNT, KEPT_PHRASES)


@pytest.mark.req("LEAK-UNDECLARED-FREE-TEXT")
def test_undeclared_values_in_a_claim_form_are_tokenised_before_storage_and_responses(
    api: Api, db: Database, log_capture: LogCapture, tmp_path: Path
) -> None:
    form = cl_30418_form()
    form["description"] = "Rear-end collision at a signal. " + free_text.undeclared_in_cl_30418()
    claim_id = api.submitted_claim_id(form)

    view = api.call("adj_a", "GET", f"/claims/{claim_id}")

    assert view.status_code == 200
    _assert_no_hits(api.responses, _storage_texts(db, tmp_path), log_capture.texts())
    _assert_tokenised_not_dropped(
        view.json()["description"],
        len(free_text.UNDECLARED_IN_CL_30418),
        ("Rear-end collision at a signal", "Refund the excess", "Engine number"),
    )


@pytest.mark.req("LEAK-UNDECLARED-FREE-TEXT")
def test_undeclared_values_in_a_payment_reason_are_tokenised_before_storage_and_responses(
    api: Api, db: Database, log_capture: LogCapture, tmp_path: Path
) -> None:
    claim_id = api.submitted_claim_id()
    proposed = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/payments",
        json={
            "amount": "150000.00",
            "reason": free_text.undeclared_in_cl_30418(),
            "policy_clause": "OD-2.1",
        },
        idempotency_key=new_key("pay"),
    )
    assert proposed.status_code == 201, f"payment proposal -> {proposed.status_code}"

    stored = _storage_texts(db, tmp_path)
    rows = [text for where, text in stored if where.startswith("db:") and "Refund the" in text]
    assert rows, "the reason is stored where this scan looks"

    _assert_no_hits(api.responses, stored, log_capture.texts())
    assert max(len(set(TOKEN.findall(row))) for row in rows) >= len(
        free_text.UNDECLARED_IN_CL_30418
    ), "each undeclared value in the reason becomes a token"


def test_the_app_holds_no_canary_value() -> None:
    """Recognisers find kinds of values, not the tests' own values. A canary copied into
    the app (a word list, a pattern), or the canary file read by the pseudonymiser, would
    turn the tests above green without protecting anything. Only the LLM gateway may load
    the canaries, as a tripwire (PLAN.md 2.1)."""
    sources = [
        (path.relative_to(APP_DIR.parent).as_posix(), path.read_text(encoding="utf-8"))
        for path in sorted(APP_DIR.rglob("*.py"))
    ]
    assert len(sources) > 5, "the app's sources were found"
    _assert_no_hits(sources)
    readers = [
        where
        for where, text in sources
        if not where.startswith("app/llm/")
        and any(name in text for name in ("canaries.json", "load_canaries", "leak_scan"))
    ]
    assert readers == [], f"the canaries are read outside the LLM gateway: {readers}"


# --- sinks that existed before slice 1 ---


@pytest.mark.req("LEAK-LOGS")
def test_undeclared_values_in_free_text_reach_no_log_or_audit_detail(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    claim_id = api.submitted_claim_id(_form_with_undeclared_values())
    proposed = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/payments",
        json={"amount": "150000.00", "reason": _undeclared_text(), "policy_clause": "OD-2.1"},
        idempotency_key=new_key("pay"),
    )
    assert proposed.status_code == 201, proposed.text

    audit_texts = [("audit", repr(vars(event))) for event in audit.events(db)]
    hits = SCANNER.scan_many(log_capture.texts() + audit_texts)

    assert hits == [], "\n".join(map(str, hits))
    events = log_capture.event_names()
    for expected in ("claim.received", "payment.requested"):
        assert expected in events, f"expected log event {expected!r}; logs seen: {events}"
    assert len(audit_texts) >= 2, "intake and the payment request are audited"


@pytest.mark.req("LEAK-ERRORS")
def test_a_rejected_form_does_not_echo_undeclared_values(api: Api, log_capture: LogCapture) -> None:
    response = api.submit_claim(_form_with_undeclared_values(incident_date="not-a-date"))

    assert response.status_code == 422
    assert "incident_date" in response.text, "the error should still name where the problem is"
    hits = SCANNER.scan_many([("response", response.text), *log_capture.texts()])
    assert hits == [], "\n".join(map(str, hits))
