"""The damage seen in the photos compared with the repair estimate (Requirement 1, Q1).

The contract is docs/adr/ADR-146-damage-compared-with-estimate.md (owner, 2026-12-16). A
completed damage run compares the damage the model read from the redacted photos with the
claim's latest itemised estimate, line by line, through a fixed item-to-part table:

- C1 unclear: the item is not in the table;
- C2 no_visible_part: labour, or a part a photo of the outside cannot show;
- C3 seen_in_photos: a photo shows damage on one of the line's parts;
- C4 unclear: nothing on the line's parts, but damage on part `other`;
- C5 not_seen_in_photos: otherwise (the model reports damage, not which parts a photo
  shows, so a part out of frame is not seen either);
- S1 replace_for_minor_damage: a replacement line whose parts show minor damage only (a
  rule of thumb, unmeasured: a question for the adjuster).

Each line names the parts the table looked for (`expected_parts`).

Damage on a part no line covers is listed apart. The comparison is evidence for the
adjuster: it never changes the claim's status, never rejects, carries line numbers and
codes rather than the garage's item names, and a held run returns no comparison at all.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI

from app import audit
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.api import Api
from tests.support.fraud import file_claim, fixture
from tests.support.images import ScriptedDetector, plate_box
from tests.support.llm import FakeLLM

CLAIM = "CL-30418"
# CL-30418's estimate: 1 rear bumper assembly, 2 boot lid repair and paint, 3 tail lamp
# unit, 4 labour and consumables (tests/fixtures/synthetic/claims/CL-30418/estimate.json).
REJECTION_WORDS = ("reject", "repudiat", "declin", "denied", "fraud", "inflat", "suspic")


def _script(app: FastAPI, fake_llm: FakeLLM, damages: list[dict[str, str]]) -> None:
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")])
    app.state.face_detector = ScriptedDetector()
    fake_llm.respond("damage", {"damages": damages})


def _by_line(body: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {line["line_no"]: line for line in body["estimate_comparison"]["lines"]}


@pytest.mark.req("DAMAGE-COMPARED-WITH-ESTIMATE")
def test_each_estimate_line_is_compared_with_the_damage_in_the_photos(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id = file_claim(api, CLAIM)
    _script(
        app,
        fake_llm,
        [
            {"part": "rear_bumper", "type": "dent", "severity": "moderate"},
            {"part": "tail_lamp_left", "type": "scratch", "severity": "minor"},
            {"part": "number_plate", "type": "scratch", "severity": "minor"},
        ],
    )
    status_before = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"]

    response = api.assess_damage(claim_id)

    assert response.status_code == 200, response.text
    body = response.json()
    comparison = body["estimate_comparison"]
    assert comparison["status"] == "compared"
    assert comparison["estimate_id"], "names the estimate it compared"
    assert comparison["table_version"] == "items-v1"
    lines = _by_line(body)
    assert sorted(lines) == [1, 2, 3, 4], "every estimate line is compared"
    assert (lines[1]["rule"], lines[1]["outcome"]) == ("C3", "seen_in_photos")
    assert (lines[1]["parts"], lines[1]["severity_seen"]) == (["rear_bumper"], "moderate")
    assert lines[1]["check"] is None, "moderate damage on a replaced part asks nothing"
    assert (lines[2]["rule"], lines[2]["outcome"]) == ("C5", "not_seen_in_photos")
    # What the table looked for, so an unseen line can be checked against the photos.
    assert (lines[2]["expected_parts"], lines[2]["parts"]) == (["boot_lid", "tailgate"], [])
    assert (lines[3]["rule"], lines[3]["outcome"]) == ("C3", "seen_in_photos")
    assert lines[3]["check"] == "replace_for_minor_damage"
    assert (lines[4]["rule"], lines[4]["outcome"]) == ("C2", "no_visible_part")
    assert lines[4]["expected_parts"] == []
    assert [str(line["amount"]) for line in lines.values()] == [
        f"{line['amount']}.00" for line in fixture(CLAIM, "estimate.json")["items"]
    ]
    assert comparison["seen_without_estimate_line"] == [
        {"part": "number_plate", "severity": "minor"}
    ]
    # Evidence only: the status stays, no item name (the garage's text) comes back, and
    # no code says reject, fraud or inflated.
    assert api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"] == status_before
    text = response.text.lower()
    for line in fixture(CLAIM, "estimate.json")["items"]:
        assert line["item"].lower() not in text
    assert not [word for word in REJECTION_WORDS if word in text]
    assert [e.action for e in audit.events(db, claim_id)][-1] == "damage.completed"


@pytest.mark.req("DAMAGE-COMPARED-WITH-ESTIMATE")
def test_damage_on_an_unplaceable_part_makes_an_unseen_line_unclear(
    app: FastAPI, api: Api, fake_llm: FakeLLM
) -> None:
    claim_id = file_claim(api, CLAIM)
    _script(app, fake_llm, [{"part": "spoiler", "type": "crack", "severity": "minor"}])

    body = api.assess_damage(claim_id).json()

    lines = _by_line(body)
    assert {n: (lines[n]["rule"], lines[n]["outcome"]) for n in lines} == {
        1: ("C4", "unclear"),
        2: ("C4", "unclear"),
        3: ("C4", "unclear"),
        4: ("C2", "no_visible_part"),
    }
    assert body["estimate_comparison"]["seen_without_estimate_line"] == []


@pytest.mark.req("DAMAGE-COMPARED-WITH-ESTIMATE")
def test_a_held_run_gives_no_comparison_at_all(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM, log_capture: LogCapture
) -> None:
    claim_id = file_claim(api, CLAIM)
    calls = 0

    def second_photo_fails(_request: Any) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ConnectionError("provider unreachable")
        return {"damages": [{"part": "rear_bumper", "type": "dent", "severity": "minor"}]}

    _script(app, fake_llm, [])
    fake_llm.respond("damage", second_photo_fails)

    response = api.assess_damage(claim_id)

    assert response.status_code == 202
    body = response.json()
    assert (body["status"], body["reason"]) == ("held", "llm_unavailable")
    assert body["photos"] == []
    assert body["estimate_comparison"] is None, "never a partial comparison"
    scanner = LeakScanner.from_file()
    assert scanner.scan_many(log_capture.texts()) == []
    assert (
        scanner.scan_many(
            [(f"audit:{e.action}", f"{e.reason} {e.target_id}") for e in audit.events(db, claim_id)]
        )
        == []
    )
