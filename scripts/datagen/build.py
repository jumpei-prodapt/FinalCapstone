"""Write the whole v1 set into one folder. Same inputs give the same bytes."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

from PIL import Image

from scripts.datagen import claims, documents, photos, policy, wording_claims, wordings
from scripts.datagen.common import load_canaries, write_json, write_text

MANIFEST = "manifest.json"


def _form(claim: claims.Claim, c: dict[str, list[str]]) -> dict[str, object]:
    """A web claim form (app.schemas.ClaimForm). Every claimant is the canary identity."""
    return {
        "claim_id": claim.claim_id,
        "policy_number": c["policy.number"][0],
        "incident_date": claim.incident_date,
        "reported_date": claim.reported_date,
        "incident_type": claim.incident_type,
        "location": claim.location,
        "description": claim.description,
        "vehicle_reg": c["vehicle.plate"][0],
        "vin": c["vehicle.vin"][0],
        "estimate_amount": f"{claim.total}.00",
        "claimant": {
            "name": c["personal.name"][0],
            "phone": c["personal.phone"][0],
            "email": c["personal.email"][0],
            "address": c["personal.address"][0],
            "licence_number": c["personal.licence"][0],
        },
        "payee": _payee(c, 0),
    }


def _payee(c: dict[str, list[str]], nth: int) -> dict[str, str]:
    return {
        "account_holder": c["personal.name"][0],
        "account_number": c["financial.account"][nth],
        "ifsc": c["financial.ifsc"][nth],
    }


def _wording_form(claim: wording_claims.WordingClaim, c: dict[str, list[str]]) -> dict[str, object]:
    """As _form, on the claim's own policy: its number is a placeholder (wording_claims)."""
    form = _form(
        claims.Claim(
            claim.claim_id,
            claim.incident_date,
            claim.reported_date,
            claim.incident_type,
            claim.location,
            claim.description,
            claim.garage_id,
            (0, 0, 0, 0),
            (),
        ),
        c,
    )
    form["policy_number"] = wording_claims.policy(claim.policy_n).number
    form["estimate_amount"] = f"{claim.total}.00"
    return form


def _wording_estimate(claim: wording_claims.WordingClaim) -> dict[str, object]:
    return {
        "claim_id": claim.claim_id,
        "garage_id": claim.garage_id,
        "garage_name": claims.GARAGES[claim.garage_id],
        "items": [{"item": item, "amount": amount} for item, amount in claim.items],
        "total": claim.total,
        "currency": "INR",
    }


def _contract(p: wording_claims.Policy) -> dict[str, object]:
    return {
        "policy_number": p.number,
        "product_code": p.product_code,
        "wording_version": p.version,
        "period_from": p.period_from,
        "period_to": p.period_to,
        "add_ons": list(p.add_ons),
        "idv": f"{p.idv}.00",
        "vehicle_first_registered": p.first_registered,
    }


def _wording_set(out: Path, c: dict[str, list[str]]) -> None:
    """The nine further wordings, their claims and labels (ADR-104)."""
    index = [
        {
            "file": "policy/motor_package_2026_1.json",
            "product_code": policy.PRODUCT_CODE,
            "version": policy.VERSION,
            "effective_from": "2026-04-01",
            "effective_to": None,
        },
        *wordings.build(out),
    ]
    write_json(out, "reference/wordings.json", index)
    for number, claim in enumerate(wording_claims.WORDING_CLAIMS, start=1):
        folder = f"wording_claims/{claim.claim_id}"
        p = wording_claims.policy(claim.policy_n)
        write_json(out, f"{folder}/form.json", _wording_form(claim, c))
        write_json(out, f"{folder}/estimate.json", _wording_estimate(claim))
        write_json(out, f"{folder}/schedule.json", wording_claims.schedule_page(p, claim.claim_id))
        if claim.police_report:
            write_json(
                out,
                f"{folder}/police_report.json",
                wording_claims.police_report_page(claim, 4100 + number),
            )
        write_json(
            out,
            f"{folder}/claim_meta.json",
            {
                "claim_id": claim.claim_id,
                "documents": list(claim.documents),
                "policy_number": p.number,
                "product_code": p.product_code,
                "wording_version": p.version,
                "add_ons": list(p.add_ons),
                "photos": [],
            },
        )
    # CL-30704 (flood, engine) gets the page that shows its policy has no EP-1 (ADR-104).
    write_json(
        out,
        "claims/CL-30704/schedule.json",
        wording_claims.schedule_page(wording_claims.FIRST, "CL-30704"),
    )
    write_json(out, "labels/gt_coverage_wordings.json", wording_claims.GT_COVERAGE)


def _estimate(claim: claims.Claim) -> dict[str, object]:
    return {
        "claim_id": claim.claim_id,
        "garage_id": claim.garage_id,
        "garage_name": claims.GARAGES[claim.garage_id],
        "items": [
            {"item": item, "amount": amount}
            for item, amount in zip(claims.CAR_VALUE_ITEMS, claim.item_amounts, strict=True)
            if amount
        ],
        "total": claim.total,
        "currency": "INR",
    }


def _photos(out: Path, source_dir: Path, plate: str) -> dict[str, list[int]]:
    boxes: dict[str, list[int]] = {}

    def keep(name: str, image: Image.Image, box: list[int], **options: object) -> None:
        photos.save(image, out / name, **options)  # type: ignore[arg-type]
        boxes[name] = box

    rear_left, box = photos.with_plate(source_dir, "rear_left", plate)
    keep("claims/CL-30418/photo_1.jpg", rear_left, box, exif=photos.gps_exif())
    keep("claims/CL-30418/photo_2.jpg", *photos.with_plate(source_dir, "rear_right", plate))
    keep("claims/CL-30418/photo_3.jpg", *photos.close_up(rear_left, box, (250, 200, 600, 550)))
    # The duplicate submission carries the same files.
    for index in (1, 2, 3):
        name = f"claims/CL-30431/photo_{index}.jpg"
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes((out / f"claims/CL-30418/photo_{index}.jpg").read_bytes())
        boxes[name] = boxes[f"claims/CL-30418/photo_{index}.jpg"]
    # Another accident, same picture: resized and recompressed, without metadata.
    buffer = io.BytesIO()
    rear_left.resize((576, 576), Image.Resampling.LANCZOS).save(buffer, "JPEG", quality=70)
    keep("claims/CL-30502/photo_1.jpg", Image.open(buffer), [v * 9 // 10 for v in box], quality=80)
    for claim in claims.CLAIMS:
        for key in claim.photos:
            if key in photos.SOURCES:
                image, plate_box = photos.with_plate(source_dir, key, plate)
                keep(f"claims/{claim.claim_id}/photo_1.jpg", image, plate_box, quality=80)
    return boxes


def build(out: Path, source_dir: Path) -> dict[str, str]:
    """Generate every file under out and return {relative path: sha256}."""
    c = load_canaries()
    out.mkdir(parents=True, exist_ok=True)
    policy.build(out)
    write_json(
        out,
        "contracts.json",
        [
            {
                "policy_number": c["policy.number"][0],
                "product_code": policy.PRODUCT_CODE,
                "wording_version": policy.VERSION,
                "period_from": "2026-04-01",
                "period_to": "2027-03-31",
                "add_ons": ["ZD-1"],
                "idv": "650000.00",
            },
            *(_contract(p) for p in wording_claims.POLICIES),
        ],
    )
    _wording_set(out, c)
    write_json(out, "reference/market_rates.json", claims.MARKET_REFERENCE)
    for claim in claims.CLAIMS:
        folder = f"claims/{claim.claim_id}"
        write_json(out, f"{folder}/form.json", _form(claim, c))
        write_json(out, f"{folder}/estimate.json", _estimate(claim))
        write_json(
            out,
            f"{folder}/claim_meta.json",
            {
                "claim_id": claim.claim_id,
                "documents": list(claim.documents),
                **claim.extra,
            },
        )
    write_json(out, "claims/CL-30877/payee_change.json", _payee(c, 1))

    write_text(out, "claims/CL-30418/email.eml", documents.email_text(c))
    write_text(out, "claims/CL-30418/transcript.txt", documents.transcript_text(c))
    main = claims.CLAIMS[0]
    items = list(zip(claims.CAR_VALUE_ITEMS, main.item_amounts, strict=True))
    estimate = documents.estimate_lines(
        main.claim_id, claims.GARAGES[main.garage_id], items, main.total
    )
    form_page = documents.page_image(documents.claim_form_lines(c), seed=30418, angle=0.8)
    estimate_page = documents.page_image(estimate, seed=30419, angle=-1.1)
    documents.save_scan([form_page, estimate_page], out / "claims/CL-30418/scan.pdf")
    documents.save_scan(
        [documents.degrade(estimate_page)], out / "variants/low_confidence_estimate.pdf"
    )

    boxes = _photos(out, source_dir, c["vehicle.plate"][0])
    write_json(out, "labels/gt_fraud.json", claims.GT_FRAUD)
    write_json(out, "labels/gt_coverage.json", claims.GT_COVERAGE)
    write_json(out, "labels/plate_boxes.json", boxes)
    write_json(
        out,
        "labels/variants.json",
        {
            "content_duplicate_of": {"CL-30431": "CL-30418"},
            "low_confidence_documents": ["variants/low_confidence_estimate.pdf"],
        },
    )
    write_text(
        out,
        "ATTRIBUTION.md",
        (
            "# Attribution\n\n"
            "The `claims/*/photo_*.jpg` files are derived from "
            f"{photos.DATASET}: {photos.DATASET_URL}\n"
            "Changes: a synthetic number plate was painted on; some were cropped, resized or "
            "recompressed; one carries synthetic Exif.\nEverything else is synthetic.\n"
        ),
    )
    hashes = {
        p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.rglob("*"))
        if p.is_file() and p.name not in {MANIFEST, ".DS_Store"}
    }
    write_json(out, MANIFEST, hashes)
    return hashes
