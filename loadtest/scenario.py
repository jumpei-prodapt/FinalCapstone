"""The synthetic surge: one claim with its documents per number, and the adjusters'
questions. Everything comes from the generator's fixtures (scripts/datagen); the sensitive
values are the canaries of eval/canaries.json, so the run can be scanned for leaks."""

from __future__ import annotations

import io
import json
import random
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "synthetic"
SOURCE = FIXTURES / "claims" / "CL-30418"

FIRST_NUMBER = 70000  # CL-70000 onwards: clear of the demo and fixture claims

# Read-only questions: none asks the copilot to propose a payment.
QUESTIONS = (
    "Is the rear bumper damage covered, and which clause says so?",
    "What documents are on this claim and is anything missing?",
    "Compare the garage estimate with what the photos show.",
    "Has this vehicle or claimant had earlier claims?",
    "Summarise the incident as the claimant described it, with page references.",
    "What is the payment status of this claim?",
)


@dataclass(frozen=True)
class SurgeClaim:
    number: int
    claim_id: str
    form: dict[str, Any]
    estimate: dict[str, Any]
    email: bytes
    scan: bytes
    photo: bytes


def _json(name: str) -> Any:
    return json.loads((SOURCE / name).read_text("utf-8"))


def _estimate_body() -> dict[str, Any]:
    from scripts.demo.seed import _estimate_body

    body: dict[str, Any] = _estimate_body(_json("estimate.json"))
    return body


def photo_variant(source: Image.Image, number: int) -> bytes:
    """The fixture photo with a different coarse light pattern per claim, so that the
    perceptual hash (ADR-035) does not see 1,000 copies of one picture."""
    rng = random.Random(number)  # noqa: S311  # nosec B311 - reproducible test data
    cells = Image.new("L", (9, 8))
    cells.putdata([rng.randint(40, 215) for _ in range(72)])
    shade = cells.resize(source.size, Image.Resampling.BILINEAR).convert("RGB")
    out = io.BytesIO()
    Image.blend(source, shade, 0.45).save(out, "JPEG", quality=85)
    return out.getvalue()


def estimate_scan() -> bytes:
    """A two-page image-only scan (the garage estimate and its notes), read by OCR.

    Not the generator's claim-form scan: on that one, extraction is always held at the
    embedding check (a false positive once lines are joined into chunks, W114), and the
    surge would then measure no extraction at all. The estimate page keeps the OCR work."""
    from scripts.datagen.documents import estimate_lines, page_image, save_scan

    estimate = _json("estimate.json")
    items = [(str(i["item"]), int(i["amount"])) for i in estimate["items"]]
    first = estimate_lines("see claim file", estimate["garage_name"], items, int(estimate["total"]))
    notes = [
        "WORKSHOP NOTES",
        "Rear bumper assembly is cracked and cannot be repaired.",
        "Boot lid is dented along the lower edge: repair and repaint.",
        "Left tail lamp unit is broken.",
        "Chassis rails were checked and show no damage.",
        "Parts are in stock. Expected repair time: four working days.",
    ]
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "scan.pdf"
        save_scan([page_image(first, 1, 0.6), page_image(notes, 2, -0.4)], path)
        return path.read_bytes()


def build(count: int, first: int = FIRST_NUMBER) -> list[SurgeClaim]:
    """`count` claims of one catastrophe day: the same incident date, different vehicles
    and accounts (so the content-duplicate rule of ADR-027 keeps them apart)."""
    form = _json("form.json")
    estimate = _estimate_body()
    email = (SOURCE / "email.eml").read_text("utf-8")
    scan = estimate_scan()
    photo = Image.open(SOURCE / "photo_1.jpg").convert("RGB")
    claims = []
    for number in range(first, first + count):
        claim_id = f"CL-{number}"
        own = dict(form, claim_id=claim_id)
        own["vehicle_reg"] = f"TN 09 LT {number % 10000:04d}"
        own["vin"] = f"MA3LOADT{number:09d}"
        own["payee"] = dict(form["payee"], account_number=f"50100{number:09d}")
        claims.append(
            SurgeClaim(
                number=number,
                claim_id=claim_id,
                form=own,
                estimate=estimate,
                email=email.replace("CL-30418", claim_id).encode("utf-8"),
                scan=scan,
                photo=photo_variant(photo, number),
            )
        )
    return claims
