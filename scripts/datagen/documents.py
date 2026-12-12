"""Email, call transcript and scanned PDF versions of a claim."""

from __future__ import annotations

import random
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from scripts.datagen.photos import FONT_FILE

PAGE = (1240, 1754)  # A4 at 150 dpi
_FIXED_DATE = time.gmtime(1_796_083_200)  # 2026-12-01, so the PDF bytes do not change
_BODY_FONT = FONT_FILE.with_name("Vera.ttf")


def email_text(c: dict[str, list[str]]) -> str:
    one = {key: values[0] for key, values in c.items()}
    return f"""From: {one["personal.name"]} <{one["personal.email"]}>
To: claims@insurer.example
Subject: Accident claim CL-30418 - rear-ended at a signal
Date: Wed, 02 Dec 2026 09:14:00 +0530
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Hello,

My car was hit from behind while I was waiting at a signal in Adyar, Chennai on the
evening of 1 December 2026. The rear bumper and the boot lid are damaged. The garage
says the repair will be about Rs 1,80,000.

I am {one["personal.name"]}, you can reach me on {one["personal.phone"]}. I live at
{one["personal.address"]} and my licence is {one["personal.licence"]}. The policy is
{one["policy.number"]} and the car, {one["vehicle.plate"]}, has chassis number
{one["vehicle.vin"]} and engine {one["vehicle.engine"]}.

Please pay into {one["financial.account"]} at {one["financial.ifsc"]}, or by UPI to
{one["financial.upi"]}. For KYC my PAN is {one["personal.pan"]} and Aadhaar
{one["personal.aadhaar"]}. My doctor also noted {one["health.diagnosis"]} after the jolt.

Three photos are attached.

Regards
{one["personal.name"]}
"""


def transcript_text(c: dict[str, list[str]]) -> str:
    one = {key: values[0] for key, values in c.items()}
    return f"""Call transcript - claims helpline - 2 December 2026 10:02 IST - ref CL-30418

Agent: Good morning, how can I help?
Caller: This is {one["personal.name"]}. Somebody drove into the back of my car yesterday.
Agent: I am sorry to hear that. Where did it happen?
Caller: At the signal near the bridge in Adyar. I was stationary.
Agent: Which vehicle and policy?
Caller: The number is {one["vehicle.plate"]}, policy {one["policy.number"]}. The chassis
number on the card says {one["vehicle.vin"]}, engine {one["vehicle.engine"]}.
Agent: A number we can call you back on?
Caller: {one["personal.phone"]}, or mail {one["personal.email"]}. Address is
{one["personal.address"]}. Licence {one["personal.licence"]}.
Agent: And the damage?
Caller: Rear bumper and boot lid. The garage estimate is one lakh eighty thousand.
Caller: My neck hurts too, the clinic wrote {one["health.diagnosis"]}.
Agent: For the payment?
Caller: Account {one["financial.account"]}, IFSC {one["financial.ifsc"]}. UPI is
{one["financial.upi"]}. PAN {one["personal.pan"]}, Aadhaar {one["personal.aadhaar"]}.
Agent: Thank you. Please send photos and the estimate.
"""


def claim_form_lines(c: dict[str, list[str]]) -> list[str]:
    one = {key: values[0] for key, values in c.items()}
    return [
        "MOTOR CLAIM FORM",
        "Claim reference: CL-30418",
        f"Policy number: {one['policy.number']}",
        f"Insured: {one['personal.name']}",
        f"Phone: {one['personal.phone']}",
        f"Address: {one['personal.address']}",
        f"Driving licence: {one['personal.licence']}",
        f"Registration: {one['vehicle.plate']}",
        f"VIN: {one['vehicle.vin']}",
        "Date of loss: 01-12-2026",
        "Date reported: 02-12-2026",
        "Place: Adyar, Chennai",
        "Cause: rear-end collision at a signal",
        f"Bank account: {one['financial.account']}",
        f"IFSC: {one['financial.ifsc']}",
    ]


def estimate_lines(
    claim_id: str, garage: str, items: list[tuple[str, int]], total: int
) -> list[str]:
    rows = [f"{name}: Rs {amount:,}" for name, amount in items]
    head = ["REPAIR ESTIMATE", f"Claim reference: {claim_id}", f"Workshop: {garage}", ""]
    return head + rows + ["", f"TOTAL (incl. GST): Rs {total:,}"]


def page_image(lines: list[str], seed: int, angle: float) -> Image.Image:
    """A scanned-looking page: text, sensor noise and a slight skew. Same seed, same page."""
    page = Image.new("L", PAGE, 250)
    draw = ImageDraw.Draw(page)
    y = 140
    for index, line in enumerate(lines):
        title = index == 0
        font = ImageFont.truetype(str(FONT_FILE if title else _BODY_FONT), 44 if title else 30)
        draw.text((110, y), line, font=font, fill=25)
        y += 90 if title else 56
    noise = Image.frombytes("L", PAGE, random.Random(seed).randbytes(PAGE[0] * PAGE[1]))  # noqa: S311
    page = Image.blend(page, noise, 0.06)
    return page.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=235)


def degrade(page: Image.Image) -> Image.Image:
    """Make a page hard to read: coarse resolution, blur and faded ink."""
    small = page.resize((page.width // 3, page.height // 3), Image.Resampling.BILINEAR)
    faded = small.filter(ImageFilter.GaussianBlur(1.1)).point(lambda v: 110 + v * 130 // 255)
    return faded.resize(page.size, Image.Resampling.BILINEAR)


def save_scan(pages: list[Image.Image], path: Path) -> None:
    """A PDF that holds only page images (no text layer), so reading it needs OCR."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(
        path,
        "PDF",
        resolution=150,
        save_all=True,
        append_images=pages[1:],
        creationDate=_FIXED_DATE,
        modDate=_FIXED_DATE,
        title="scan",
        producer="datagen",
    )
