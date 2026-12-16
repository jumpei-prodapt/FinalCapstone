"""Photos, documents and emails for the v2 claims. Templates only, no model (W162).

Photos come from the Roboflow set, one copy per source image (the README: train holds
augmented copies that a perceptual hash would match). Documents are rendered with
reportlab as text PDFs or with Pillow as image-only scans; emails are RFC 5322 text.
"""

from __future__ import annotations

import io
import random
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from scripts.datagen import documents as v1docs
from scripts.datagen.v2 import records
from scripts.datagen.v2.records import Claim

TOTAL_PHOTOS = 1500
DOCUMENTS = {
    "repair_estimate": 350,
    "repair_invoice": 250,
    "police_report": 250,
    "medical_bill": 150,
}
SCAN_SHARE = 0.4
EMAILS = 2000
IST = timezone(timedelta(hours=5, minutes=30))
DIAGNOSES = (
    "Soft tissue injury of the neck",
    "Contusion of the left shoulder",
    "Hairline fracture of the right wrist",
    "Laceration of the forehead, sutured",
    "Lumbar strain",
)
HOSPITALS = ("Synthetic Multispeciality Hospital", "Sample Ortho Clinic", "Example Care Hospital")
POLICE_STATIONS = ("J2 Adyar", "J7 Velachery", "Traffic Investigation Wing", "Rural PS")


def photo_sources(folder: Path) -> list[Path]:
    """One file per Roboflow source image (grouped by the name before `.rf.`), preferring
    the un-augmented valid and test copies; sorted, so the list is the same on every run."""
    chosen: dict[str, Path] = {}
    for split in ("valid", "test", "train"):
        for path in sorted((folder / split).glob("*.jpg")):
            chosen.setdefault(path.name.split(".rf.")[0], path)
    return [chosen[key] for key in sorted(chosen)]


def _variant(source: Path, kind: str) -> bytes:
    """The picture as another claim would send it again: the same file, a smaller
    recompressed copy, or a re-encoded copy. All keep the perceptual hash (ADR-035)."""
    data = source.read_bytes()
    if kind == "same_file":
        return data
    with Image.open(io.BytesIO(data)) as opened:
        image = opened.convert("RGB")
    out = io.BytesIO()
    if kind == "resized":
        image = image.resize((image.width * 4 // 5, image.height * 4 // 5))
        image.save(out, "JPEG", quality=70)
    else:
        image.save(out, "JPEG", quality=82)
    return out.getvalue()


def _close_up(source: Path, rng: random.Random) -> bytes:
    with Image.open(source) as opened:
        image = opened.convert("RGB")
    side = int(min(image.size) * rng.uniform(0.45, 0.6))
    x, y = rng.randint(0, image.width - side), rng.randint(0, image.height - side)
    crop = image.crop((x, y, x + side, y + side)).resize(image.size, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    crop.save(out, "JPEG", quality=85)
    return out.getvalue()


def assign_photos(
    out: Path, claims: list[Claim], folder: Path, rng: random.Random
) -> dict[str, int]:
    """Write about TOTAL_PHOTOS JPGs and list them on their claims, in upload order."""
    sources = photo_sources(folder)
    rng.shuffle(sources)
    by_role: dict[str, list[Claim]] = defaultdict(list)
    for claim in claims:
        if claim.scenario_role and claim.scenario_role.startswith("ring"):
            by_role[claim.scenario_role.split(":")[0]].append(claim)
    stats = {"sources_available": len(sources), "reused_uploads": 0, "close_ups": 0}

    def put(claim: Claim, data: bytes, origin: str, kind: str) -> None:
        name = f"photos/{claim.claim_id}_{len(claim.photos) + 1}.jpg"
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)
        claim.photos.append({"file": name, "source": origin, "variant": kind})

    kinds = ("same_file", "resized", "re_encoded")
    for ring in sorted(by_role):
        source = sources.pop()
        members = sorted(by_role[ring], key=lambda c: int(c.scenario_role.split(":")[1]))  # type: ignore[union-attr]
        for position, claim in enumerate(members):
            put(
                claim,
                _variant(source, kinds[position % 3] if position else "same_file"),
                source.name,
                "original" if not position else kinds[position % 3],
            )
            stats["reused_uploads"] += bool(position)
    normal = [c for c in claims if c.scenario is None and c.source != "flood"]
    rng.shuffle(normal)
    for claim in claims:
        if claim.scenario_role == "photo_reused_from_earlier_claim":
            earlier = normal.pop()  # an older claim whose picture is sent again
            source = sources.pop()
            put(earlier, source.read_bytes(), source.name, "original")
            put(claim, _variant(source, rng.choice(kinds)), source.name, "reused")
            stats["reused_uploads"] += 1
    others = [c for c in claims if not c.photos and c.scenario_role != "shared_bank_account"]
    rng.shuffle(others)
    holders = []
    while sources:
        claim, source = others.pop(), sources.pop()
        put(claim, source.read_bytes(), source.name, "original")
        holders.append((claim, source))
    written = sum(len(c.photos) for c in claims)
    for claim, source in holders[: max(0, TOTAL_PHOTOS - written)]:
        put(claim, _close_up(source, rng), source.name, "close_up")
        stats["close_ups"] += 1
    stats["files"] = sum(len(c.photos) for c in claims)
    stats["claims_with_photos"] = sum(bool(c.photos) for c in claims)
    return stats


# --- documents ---


def _lines(kind: str, claim: Claim, number: int, rng: random.Random) -> tuple[str, list[str]]:
    p = claim.person
    head = [f"Claim reference: {claim.claim_id}", f"Policy number: {claim.policy.policy_number}"]
    if kind in ("repair_estimate", "repair_invoice"):
        title = "REPAIR ESTIMATE" if kind == "repair_estimate" else "TAX INVOICE - REPAIRS"
        rows = [f"{name}: Rs {amount:,}" for name, amount in claim.items]
        gst = round(claim.total * 0.18)
        return title, [
            *head,
            f"Workshop: {claim.garage_id}",
            f"Vehicle: {claim.vehicle.plate}  VIN: {claim.vehicle.vin}",
            f"Customer: {p.name}",
            "",
            *rows,
            "",
            f"Total before GST: Rs {claim.total:,}",
            f"GST 18%: Rs {gst:,}" if kind == "repair_invoice" else "GST extra as applicable",
            f"Invoice no: INV-{number:06d}" if kind == "repair_invoice" else "Valid 15 days",
        ]
    if kind == "police_report":
        return "FIRST INFORMATION REPORT (EXTRACT)", [
            f"FIR no: {rng.randint(100, 999)}/{claim.incident_date.year}",
            f"Police station: {rng.choice(POLICE_STATIONS)}",
            f"Date of occurrence: {claim.incident_date:%d-%m-%Y}",
            f"Place: {claim.location}",
            f"Informant: {p.name}, {p.phone}",
            f"Vehicle: {claim.vehicle.plate}",
            "Brief facts:",
            claim.description[:90],
            claim.description[90:180],
        ]
    diagnosis = rng.choice(DIAGNOSES)
    fee = rng.randint(4, 60) * 500
    return "HOSPITAL BILL", [
        f"Hospital: {rng.choice(HOSPITALS)}",
        f"Patient: {p.name}",
        f"Address: {p.address}",
        f"Date of admission: {claim.incident_date:%d-%m-%Y}",
        f"Diagnosis: {diagnosis}",
        f"Consultation and procedures: Rs {fee:,}",
        f"Pharmacy: Rs {fee // 4:,}",
        f"Total: Rs {fee + fee // 4:,}",
        *head,
    ]


def _text_pdf(path: Path, title: str, lines: list[str]) -> None:
    """A digital PDF with a text layer; invariant=1 keeps the bytes the same per run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    pdf.setTitle(title.title())
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(60, 780, title)
    pdf.setFont("Helvetica", 10)
    y = 750
    for line in lines:
        pdf.drawString(60, y, line)
        y -= 16
    pdf.showPage()
    pdf.save()


def make_documents(out: Path, claims: list[Claim], rng: random.Random) -> dict[str, int]:
    """About 1,000 documents on the claims that would have them; 40% as image-only scans."""
    police = [
        c
        for c in claims
        if c.attributes.get("police_report") in ("Yes", "YES") or c.scenario == "garage_inflation"
    ]
    injured = [c for c in claims if c.attributes.get("bodily_injuries", "0") != "0"]
    with_estimates = [c for c in claims if c.source != "flood" or c.scenario]
    pools = {
        "repair_estimate": with_estimates,
        "repair_invoice": [c for c in claims if c.source == "kaggle"],
        "police_report": police,
        "medical_bill": injured,
    }
    stats: dict[str, int] = defaultdict(int)
    number = 0
    for kind, count in DOCUMENTS.items():
        pool = sorted(pools[kind], key=lambda c: c.claim_id)
        for claim in rng.sample(pool, min(count, len(pool))):
            number += 1
            title, lines = _lines(kind, claim, number, rng)
            scan = rng.random() < SCAN_SHARE
            name = f"documents/D{number:05d}_{kind}.pdf"
            if scan:
                page = v1docs.page_image([title, *lines], seed=number, angle=rng.uniform(-1.2, 1.2))
                v1docs.save_scan([page], out / name)
            else:
                _text_pdf(out / name, title, lines)
            claim.documents.append(
                {"file": name, "kind": kind, "form": "scan" if scan else "text_pdf"}
            )
            stats[kind] += 1
            stats["scans" if scan else "text_pdfs"] += 1
    stats["files"] = number
    return dict(stats)


# --- emails ---


def _email(claim: Claim, template: str, number: int) -> bytes:
    p = claim.person
    message = EmailMessage()
    message["From"] = f"{p.name} <{p.email}>"
    message["To"] = "claims@insurer.example"
    sent = datetime.combine(claim.reported_date, time(9, 0), IST) + timedelta(minutes=number % 600)
    message["Date"] = format_datetime(sent)
    message["Message-ID"] = f"<v2-{number:06d}@mail.example.in>"
    if template == "payee_change":
        message["Subject"] = f"Change of bank account for claim {claim.claim_id}"
        new = claim.payee_change
        assert new is not None  # noqa: S101 - only payee-change claims get this template
        body = (
            f"Dear team,\n\nPlease pay the settlement of claim {claim.claim_id} into my new "
            f"account {new.account_number} (IFSC {new.ifsc}) instead of the one on the form. "
            "It is urgent, the garage is waiting.\n\n"
            f"{p.name}\n{p.phone}\n"
        )
    elif template == "flood":
        message["Subject"] = f"Flood damage - claim {claim.claim_id}"
        body = (
            f"Sir/Madam,\n\nMy car {claim.vehicle.plate} was in the flood at {claim.location} "
            f"on {claim.incident_date:%d %B %Y}. Policy {claim.policy.policy_number}. "
            "Water entered the cabin and the engine does not start. Please send a surveyor.\n\n"
            f"{p.name}, {p.address}\nPhone {p.phone}\n"
        )
    elif template == "follow_up":
        message["Subject"] = f"Re: claim {claim.claim_id} - status?"
        body = (
            f"Hello,\n\nI submitted the estimate of Rs {claim.total:,} from the garage "
            f"{claim.garage_id} two days ago. When will the surveyor visit? "
            f"The vehicle {claim.vehicle.plate} is still at the workshop.\n\nRegards\n{p.name}\n"
        )
    else:
        message["Subject"] = f"Accident intimation - {claim.vehicle.plate}"
        body = (
            f"Dear Sir/Madam,\n\nI wish to report an accident on "
            f"{claim.incident_date:%d-%m-%Y} at {claim.location}. {claim.description}\n\n"
            f"Policy: {claim.policy.policy_number}\nVehicle: {claim.vehicle.plate}, chassis "
            f"{claim.vehicle.vin}\nLicence: {p.licence}\nBank: {claim.payee.account_number} "
            f"({claim.payee.ifsc})\n\n{p.name}\n{p.phone}\n{p.address}\n"
        )
    message.set_content(body)
    return bytes(message)


def make_emails(out: Path, claims: list[Claim], rng: random.Random) -> dict[str, int]:
    """EMAILS messages: every payee-change claim writes to change its account; flood
    claimants report the flood; the rest are first notices and follow-ups."""
    plan: list[tuple[Claim, str]] = [(c, "payee_change") for c in claims if c.payee_change]
    flood = sorted((c for c in claims if c.source == "flood"), key=lambda c: c.claim_id)
    plan += [(c, "flood") for c in rng.sample(flood, 600)]
    rest = sorted((c for c in claims if c.source != "flood"), key=lambda c: c.claim_id)
    for claim in rng.sample(rest, EMAILS - len(plan)):
        plan.append((claim, rng.choice(("first_notice", "first_notice", "follow_up"))))
    stats: dict[str, int] = defaultdict(int)
    for number, (claim, template) in enumerate(plan, start=1):
        name = f"emails/E{number:05d}_{template}.eml"
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(_email(claim, template, number))
        claim.emails.append(name)
        stats[template] += 1
    stats["files"] = len(plan)
    return dict(stats)


def reference_rates() -> dict[str, int]:
    return dict(records.MARKET_RATES)
