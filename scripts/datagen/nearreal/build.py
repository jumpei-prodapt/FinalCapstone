"""Build the fixed near-real sample (ADR-135): claims, their files and labels.

    uv run python -m scripts.datagen.nearreal                     # data/near_real/, 160 claims
    uv run python -m scripts.datagen.nearreal --claims 8 --out DIR

Each claim gets a realistic synthetic identity (values.py), a claim form, an email in
varied wording (prose.py), a garage estimate drawn from its peril's items (estimates.py),
and depending on the incident a FIR extract, a driving licence copy, a repair invoice and
the policy schedule. Estimates, invoices, FIRs and licences are scans at one of the four
levels of scans.LEVELS, assigned round robin so every level has the same number of each
kind; the schedule is digital. Half the claims are checked against the sparse fixture
wording of MOTOR-PKG 2026.1, half against the dense one (wording.py), alternately.

Labels follow from the claim's own documents only (as ADR-104): a condition a page shows
is met or not met on that page; one no page shows is unclear. cases.json holds the claims
and cases in the shape of eval/cases.json, with {"value_of": class} where the expected
value is the claim's own sensitive value (compared as its token). Everything is written
under the given folder, which is git-ignored data/ by default: it holds clear synthetic
values.

Plan B (ADR-164): `--profile plan-b` builds 1,000 documents on 320 claims into
data/near_real_1000/ with fixed per-kind quotas (PLAN_B_QUOTA) and per-kind scan shares
(PLAN_B_SCAN_SHARE, scans at L1-L3 evenly, the rest digital), including 120 medical
documents (medical.py) on 30 injured collision claims. Medical documents are oversampled on
purpose, so the handling of health data can be measured. The default profile is unchanged
byte for byte (its numbers are presented: evidence/near-real-data.md).
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from scripts.datagen.nearreal import documents, estimates, medical, prose, scans, values, wording

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / "data" / "near_real"
SEED = 20261216
CLAIMS = 160
MIX = (("collision", 64), ("flood", 40), ("theft", 24), ("fire", 12), ("vandalism", 20))
PLAN_B_OUT = ROOT / "data" / "near_real_1000"
PLAN_B_SEED = 20261217
PLAN_B_CLAIMS = 320
PLAN_B_QUOTA = {
    "repair_estimate": 320,
    "repair_invoice": 200,
    "police_report": 160,
    "medical_report": 120,
    "driving_licence": 100,
    "policy_schedule": 100,
}
PLAN_B_SCAN_SHARE = {
    "repair_estimate": 0.5,
    "repair_invoice": 0.4,
    "police_report": 0.9,
    "medical_report": 0.6,
    "driving_licence": 1.0,
    "policy_schedule": 0.0,
}
# 30 injured collision claims carry the 120 medical documents (ADR-164):
# 28 admitted (MLC, discharge summary, final bill), 2 seen in OPD (MLC only), and among
# them 14 pharmacy bills, 14 fitness certificates and 6 disability certificates (severe).
INJURED = 30
ADMITTED = 28
SEVERE = 12
EXTRA = {"pharmacy_bill": 14, "medical_fitness_certificate": 14, "disability_certificate": 6}
IST = timezone(timedelta(hours=5, minutes=30))
DATE_FORMATS = ("%d/%m/%Y", "%d-%b-%Y", "%d %B %Y", "%d.%m.%Y", "%d-%m-%Y")
ZONE_LIST = {"front": "collision_front", "rear": "collision_rear", "side": "collision_side"}


class LevelCycle:
    """Round robin over the scan levels, one counter per document kind."""

    def __init__(self) -> None:
        self.next: dict[str, int] = {}

    def take(self, kind: str) -> int:
        level = self.next.get(kind, 0)
        self.next[kind] = (level + 1) % len(scans.LEVELS)
        return level


@dataclass
class Assign:
    """Plan B: which documents one claim gets, decided up front so the quotas hold."""

    police: bool = False
    licence: bool = False
    invoice: bool = False
    schedule: bool = False
    medical: list[str] = field(default_factory=list)
    severity: str | None = None
    patient_role: str | None = None
    describe_injury: bool = False


class FormatPlan:
    """Plan B: per kind, a share of the documents are scans at L1, L2, L3 in turn; the
    rest are digital PDFs with a text layer. Evenly spread over the build order."""

    def __init__(self, share: dict[str, float]) -> None:
        self.share = share
        self.seen: dict[str, int] = {}
        self.scans: dict[str, int] = {}

    def take(self, kind: str) -> tuple[str, int | None]:
        i = self.seen.get(kind, 0)
        self.seen[kind] = i + 1
        share = self.share[kind]
        if int((i + 1) * share) == int(i * share):
            return "text_pdf", None
        n = self.scans.get(kind, 0)
        self.scans[kind] = n + 1
        return "scan", 1 + n % 3


def plan_b(n: int, rng: random.Random) -> list[tuple[str, Assign]]:
    """The incident mix of `plan`, and who gets which documents so PLAN_B_QUOTA holds."""
    if n != PLAN_B_CLAIMS:
        raise ValueError("plan B is defined for 320 claims")
    incidents = plan(n, rng)
    assign = [Assign() for _ in incidents]
    collisions = [i for i, kind in enumerate(incidents) if kind == "collision"]
    rng.shuffle(collisions)
    injured = collisions[:INJURED]
    for k, i in enumerate(injured):
        a = assign[i]
        a.patient_role = "claimant" if k % 5 < 3 else "passenger"
        a.describe_injury = k % 2 == 0
        if k < ADMITTED:
            a.severity = "severe" if k < SEVERE else "moderate"
            a.medical = ["medico_legal_certificate", "discharge_summary", "hospital_final_bill"]
        else:
            a.severity = "minor"
            a.medical = ["medico_legal_certificate"]
    # Extras: OPD visits first (a pharmacy bill and a fitness certificate each), then the
    # admitted; disability certificates only after a severe injury.
    order = injured[ADMITTED:] + injured[:ADMITTED]
    for subtype, count in EXTRA.items():
        pool = [
            i
            for i in order
            if subtype != "disability_certificate" or assign[i].severity == "severe"
        ]
        for i in pool[:count]:
            assign[i].medical.append(subtype)
    police = [i for i, kind in enumerate(incidents) if kind in ("theft", "vandalism")]
    police += (
        injured
        + [i for i in collisions[INJURED:]][
            : PLAN_B_QUOTA["police_report"] - len(police) - len(injured)
        ]
    )
    for i in police:
        assign[i].police = True
    for i in (injured + collisions[INJURED:])[: PLAN_B_QUOTA["driving_licence"]]:
        assign[i].licence = True
    everyone = list(range(n))
    for name in ("invoice", "schedule"):
        quota = PLAN_B_QUOTA["repair_invoice" if name == "invoice" else "policy_schedule"]
        for i in rng.sample(everyone, quota):
            setattr(assign[i], name, True)
    return list(zip(incidents, assign, strict=True))


def _when(day: date, rng: random.Random) -> str:
    text = day.strftime(rng.choice(DATE_FORMATS))
    return text


def _email(ident: values.Identity, subject: str, body: str, sent: date, number: int) -> bytes:
    message = EmailMessage()
    message["From"] = f"{ident.name} <{ident.email}>"
    message["To"] = "claims@insurer.example"
    message["Subject"] = subject
    message["Date"] = format_datetime(
        datetime.combine(sent, time(9, 0), IST) + timedelta(minutes=number % 600)
    )
    message["Message-ID"] = f"<nr-{number:06d}@mail.example.in>"
    message.set_content(body)
    return bytes(message)


def _label(label: str, *pages: str) -> dict[str, Any]:
    return {"label": label, "pages": [[ref, 1] for ref in pages]}


def plan(n: int, rng: random.Random) -> list[str]:
    total = sum(count for _, count in MIX)
    kinds = [kind for kind, count in MIX for _ in range(round(count * n / total))]
    while len(kinds) < n:
        kinds.append("collision")
    kinds = kinds[:n]
    rng.shuffle(kinds)
    return kinds


def build(out: Path, n: int = CLAIMS, seed: int = SEED, profile: str = "default") -> dict[str, Any]:
    rng = random.Random(seed)  # noqa: S311 - repeatable synthetic data, not secrets
    out.mkdir(parents=True, exist_ok=True)
    dense = wording.build(out / "wordings" / "motor_pkg_2026_1_dense.pdf")
    (out / "wordings" / "motor_pkg_2026_1_dense.json").write_text(
        json.dumps(dense, indent=1) + "\n", "utf-8"
    )
    sparse = wording.sparse(ROOT)
    (out / "wordings" / "motor_pkg_2026_1_sparse.json").write_text(
        json.dumps(sparse, indent=1) + "\n", "utf-8"
    )
    (out / "reference").mkdir(exist_ok=True)
    (out / "reference" / "market_rates.json").write_text(
        json.dumps(estimates.MARKET_RATES, indent=1) + "\n", "utf-8"
    )
    cycle = LevelCycle()
    formats = FormatPlan(PLAN_B_SCAN_SHARE) if profile == "plan-b" else None
    claims: list[dict[str, Any]] = []
    cases: list[dict[str, Any]] = []
    planted: list[dict[str, str]] = []
    planned: list[tuple[str, Assign | None]] = (
        list(plan_b(n, rng)) if profile == "plan-b" else [(kind, None) for kind in plan(n, rng)]
    )
    for index, (incident, assign) in enumerate(planned):
        claim, claim_cases, sensitive = _claim(
            out, index, incident, rng, cycle, assign=assign, formats=formats
        )
        claims.append(claim)
        cases += claim_cases
        planted += sensitive
    seen: set[tuple[str, str]] = set()
    unique = []
    for item in planted:
        key = (item["data_class"], item["value"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    data = {
        "_about": "Near-real synthetic claims (ADR-135). Synthetic values; git-ignored.",
        "version": f"near-real-1/{seed}/{n}"
        if profile == "default"
        else f"near-real-plan-b/{seed}/{n}",
        "claims": claims,
        "cases": cases,
    }
    (out / "cases.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8")
    (out / "tripwire.json").write_text(
        json.dumps({"canaries": unique}, indent=1, ensure_ascii=False) + "\n", "utf-8"
    )
    manifest = summary(claims, cases, dense, seed, n)
    if profile == "plan-b":
        manifest["profile"] = "plan-b (ADR-164)"
        manifest["quota"] = PLAN_B_QUOTA
        manifest["scan_share"] = PLAN_B_SCAN_SHARE
    manifest["files_sha256"] = {
        p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.rglob("*"))
        if p.is_file() and p.name != "manifest.json"
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", "utf-8")
    return manifest


def _claim(
    out: Path,
    index: int,
    incident: str,
    rng: random.Random,
    cycle: LevelCycle,
    assign: Assign | None = None,
    formats: FormatPlan | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, str]]]:
    ident = values.identity(rng)
    # Five digits: a six-digit claim number reads as a PIN code to the address rule
    # and holds every coverage prompt (W193), so the sample uses the eval gate's length.
    claim_id = f"CL-7{index + 1:04d}" if assign is None else f"CL-8{index + 1:04d}"
    arm = "dense" if index % 2 else "sparse"
    incident_day = date(2026, 6, 1) + timedelta(days=rng.randint(0, 190))
    reported = incident_day + timedelta(days=rng.choice((0, 0, 1, 1, 2, 3, 5)))
    city_place = f"{rng.choice(values.PLACES)[5][0]}, {ident.city}"
    other_name = values.name(rng)[0]
    garage = rng.choice(documents.GARAGES)
    zone = rng.choice(sorted(ZONE_LIST))
    engine_damage = incident == "flood" and rng.random() < 0.7
    peril_list = {
        "collision": ZONE_LIST[zone],
        "flood": "flood" if engine_damage else "flood_interior",
    }.get(incident, incident)
    folder = out / "claims" / claim_id
    folder.mkdir(parents=True, exist_ok=True)
    docs: list[documents.Doc] = []

    estimate_doc, estimate = documents.estimate(ident, claim_id, peril_list, reported, garage, rng)
    docs.append(estimate_doc)
    if assign is None:
        police = incident in ("theft", "vandalism") or (
            incident == "collision" and rng.random() < 0.3
        )
    else:
        police = assign.police
    stay = None
    describe_injury = assign is not None and assign.describe_injury
    if assign is not None and assign.medical:
        patient = ident.name if assign.patient_role == "claimant" else values.name(rng)[0]
        station = rng.choice(documents.STATIONS)
        stay = medical.case(
            patient, assign.patient_role or "claimant", ident.city, incident_day,
            assign.severity or "minor", station, rng,
        )  # fmt: skip
    if police:
        items = [line.item for line in estimate.lines]
        docs.append(
            documents.police_report(
                ident,
                claim_id,
                incident,
                incident_day,
                city_place,
                items,
                rng,
                other_name,
                injured=None if stay is None else stay.patient,
                # Half the injured claims' FIRs describe the injury (ADR-164).
                injury=None
                if stay is None or not describe_injury
                else (stay.injury[0], stay.hospital),
            )
        )
    licence_state = None
    if (incident == "collision" and rng.random() < 0.7) if assign is None else assign.licence:
        licence_state = "valid" if rng.random() < 0.8 else "expired"
        issued = incident_day - timedelta(days=rng.randint(800, 6000))
        valid_till = (
            incident_day + timedelta(days=rng.randint(200, 3000))
            if licence_state == "valid"
            else incident_day - timedelta(days=rng.randint(20, 400))
        )
        docs.append(documents.licence_copy(ident, valid_till, issued, rng, other_name))
    invoice = None
    if (incident == "collision" and rng.random() < 0.25) if assign is None else assign.invoice:
        invoice_doc, invoice = documents.estimate(
            ident, claim_id, peril_list, reported + timedelta(days=12), garage, rng, invoice=True
        )
        docs.append(invoice_doc)
    if stay is not None and assign is not None:
        docs += medical.documents(stay, assign.medical, rng)
    has_schedule = rng.random() < 0.88 if assign is None else assign.schedule
    in_period = rng.random() > 0.06
    if in_period:
        start = incident_day - timedelta(days=rng.randint(5, 330))
    else:
        start = incident_day + timedelta(days=rng.randint(2, 25))  # renewed after the loss
    period = (start, start + timedelta(days=364))
    add_ons = sorted(a for a in ("ZD-1", "EP-1", "CON-1", "RSA-1") if rng.random() < 0.45)
    idv = rng.randrange(350_000, 1_400_000, 5_000)
    first_registered = incident_day - timedelta(days=rng.randint(200, 3200))
    if has_schedule:
        docs.append(documents.schedule(ident, period, add_ons, idv, first_registered, rng))

    # files: scans at the next level for their kind, the schedule digital
    doc_entries = []
    for doc in docs:
        name = f"{doc.ref}.pdf"
        if formats is not None:
            fmt, level = formats.take(doc.kind)
        if formats is not None and fmt == "text_pdf":
            scans.text_pdf(folder / name, doc.pages, doc.kind)
            applied = {}
        elif formats is None and doc.kind == "policy_schedule":
            scans.text_pdf(folder / name, doc.pages, doc.kind)
            fmt, level, applied = "text_pdf", None, {}
        else:
            if formats is None:
                level = cycle.take(doc.kind)
            if level is None:  # a scan always has a level
                raise ValueError("scan_without_level")
            seed = int(hashlib.sha256(f"{claim_id}/{doc.ref}".encode()).hexdigest()[:8], 16)
            images = []
            applied = {}
            for page in doc.pages:
                image, applied = scans.render(
                    page, level, seed, ("RECEIVED", doc.kind.split("_")[0].upper())
                )
                images.append(image)
            scans.scan_pdf(folder / name, images)
            fmt = "scan"
        doc_entries.append(
            {
                "ref": doc.ref,
                "kind": doc.kind,
                "file": f"claims/{claim_id}/{name}",
                "format": fmt,
                "level": level,
                "applied": applied,
                "ground_truth_text": [p.text() for p in doc.pages],
                "readable": doc.readable,
                "meta": doc.meta,
            }
        )

    # email in varied wording
    subject_t, body_t, shape = prose.email(incident, rng)
    if incident == "flood":
        body_t = _flood_damage_text(body_t, engine_damage)
    plate_w, plate_form = values.written("vehicle.plate", ident.plate, rng)
    fill = {
        "plate": plate_w,
        "date": _when(incident_day, rng),
        "place": city_place,
        "zone": prose.ZONES[zone],
        "garage": garage,
        "policy": values.written("policy.number", ident.policy, rng)[0],
        "vin": values.written("vehicle.vin", ident.vin, rng)[0],
        "phone": values.written("personal.phone", ident.phone, rng)[0],
        "email": ident.email,
        "name": values.written("personal.name", ident.name, rng)[0],
        "address": ident.address,
        "earlier": _when(reported, rng),
    }
    body = prose.fill(body_t, fill)
    subject = prose.fill(subject_t, fill)
    (folder / "email.eml").write_bytes(_email(ident, subject, body, reported, index))
    email_expected: dict[str, object] = {
        "incident_date": incident_day.isoformat(),
        "vehicle_reg": {"value_of": "vehicle.plate"},
    }
    if "{policy}" in body_t:
        email_expected["policy_number"] = {"value_of": "policy.number"}
    doc_entries.insert(
        0,
        {
            "ref": "email",
            "kind": "email",
            "file": f"claims/{claim_id}/email.eml",
            "format": "email",
            "level": None,
            "applied": {},
            "meta": {**shape, "plate_written_as": plate_form},
        },
    )

    form = {
        "incident_date": incident_day.isoformat(),
        "reported_date": reported.isoformat(),
        "incident_type": incident,
        "location": city_place,
        "description": prose.fill(prose.description(incident, rng), fill)[:4900],
        "estimate_amount": f"{estimate.total}.00",
    }
    labels = _labels(incident, docs, licence_state, in_period, has_schedule, engine_damage, add_ons)
    claim = {
        "ref": claim_id,
        "incident": incident,
        "wording_arm": arm,
        "identity": ident.as_dict(),
        "other_name": other_name,
        "form": form,
        "schedule_record": {
            "policy_number": ident.policy,
            "product_code": "MOTOR-PKG",
            "wording_version": "2026.1",
            "period_from": period[0].isoformat(),
            "period_to": period[1].isoformat(),
            "add_ons": add_ons,
            "idv": f"{idv}.00",
            "vehicle_first_registered": first_registered.isoformat(),
        },
        "documents": doc_entries,
        "conditions": labels,
        "flags": {
            "police": police,
            "licence": licence_state,
            "schedule": has_schedule,
            "in_period": in_period,
            "engine_damage": engine_damage,
            "add_ons": add_ons,
            **({} if stay is None else {"injured": {"role": stay.role, "severity": stay.severity}}),
        },
    }
    cases = []
    for doc in docs:
        entry = next(d for d in doc_entries if d["ref"] == doc.ref)
        if doc.kind == "medical_report":
            cases.append(
                {
                    "task": "medical",
                    "claim": claim_id,
                    "document": doc.ref,
                    "kind": doc.kind,
                    "subtype": doc.meta["subtype"],
                    "format": entry["format"],
                    "level": entry["level"],
                    # ADR-072: declared at upload, never extracted, cited, indexed or
                    # summarised; its text only for the injury handler, others refused.
                    "expected": {
                        "declared_kind": "medical_report",
                        "extracted": False,
                        "cited": False,
                        "indexed": False,
                        "readable_by": ["injury_handler"],
                    },
                }
            )
            continue
        cases.append(
            {
                "task": "extraction",
                "claim": claim_id,
                "document": doc.ref,
                "kind": doc.kind,
                "format": entry["format"],
                "level": entry["level"],
                "expected": doc.expected,
            }
        )
    cases.append(
        {
            "task": "extraction",
            "claim": claim_id,
            "document": "email",
            "kind": "email",
            "format": "email",
            "level": None,
            "expected": email_expected,
        }
    )
    from harness.eval_gate import claim_level  # the gate's own rule (ADR-091)

    expected_claim = claim_level({code: {"result": item["label"]} for code, item in labels.items()})
    cases.append({"task": "coverage", "claim": claim_id, "expected": expected_claim, "arm": arm})
    for code, item in labels.items():
        if item["label"] in ("met", "not_met"):
            cases.append(
                {
                    "task": "citation",
                    "claim": claim_id,
                    "condition": code,
                    "expected": item["label"],
                    "clause": CLAUSE[code],
                    "wording_version": "2026.1",
                    "pages": item["pages"],
                    "arm": arm,
                }
            )
    if assign is not None:
        # Which amount is the estimate (ADR-164): extraction must report the estimate's
        # total as estimate_amount, never the invoice's, when both are on the claim.
        cases.append(
            {
                "task": "amount_source",
                "claim": claim_id,
                "expected": {
                    "estimate_amount": f"{estimate.total}.00",
                    "invoice_amount": None if invoice is None else f"{invoice.total}.00",
                    "amounts_differ": invoice is not None and invoice.total != estimate.total,
                },
            }
        )
    sensitive = [{"data_class": k, "value": v} for k, v in ident.sensitive().items()]
    sensitive.append({"data_class": "personal.name", "value": other_name})
    for doc in docs:
        sensitive += doc.meta.get("sensitive", [])  # type: ignore[arg-type]
        sensitive += doc.meta.get("health_text", [])  # type: ignore[arg-type]
    return claim, cases, sensitive


CLAUSE = {
    "accidental_external_damage": "OD-2.1",
    "flood_peril": "OD-2.5",
    "fire_peril": "OD-2.2",
    "theft_peril": "OD-2.3",
    "malicious_damage_peril": "OD-2.4",
    "within_policy_period": "DF-2",
    "valid_driving_licence": "EX-3",
    "engine_water_covered": "EX-2",
}


def _flood_damage_text(body: str, engine_damage: bool) -> str:
    """Flood emails say what the estimate shows: engine damage, or the interior only."""
    for line in prose.DAMAGE["flood"]:
        if line in body or line.lower().rstrip(".") in body:
            replacement = prose.DAMAGE["flood"][0] if engine_damage else prose.DAMAGE["flood"][3]
            return body.replace(line, replacement).replace(
                line.lower().rstrip("."), replacement.lower().rstrip(".")
            )
    return body


def _labels(
    incident: str,
    docs: list[documents.Doc],
    licence: str | None,
    in_period: bool,
    has_schedule: bool,
    engine_damage: bool,
    add_ons: list[str],
) -> dict[str, dict[str, Any]]:
    refs = {d.ref for d in docs}
    period = (
        _label("met" if in_period else "not_met", "schedule")
        if has_schedule
        else {"label": "unclear", "pages": []}
    )
    if incident == "collision":
        peril_pages = ["email", "estimate"] + (["police"] if "police" in refs else [])
        lic = (
            {"label": "unclear", "pages": []}
            if licence is None
            else _label("met" if licence == "valid" else "not_met", "licence")
        )
        return {
            "accidental_external_damage": _label("met", *peril_pages),
            "within_policy_period": period,
            "valid_driving_licence": lic,
        }
    if incident == "flood":
        if not engine_damage:
            water = _label(
                "met", "estimate", *(["schedule"] if has_schedule and "EP-1" in add_ons else [])
            )
        elif not has_schedule:
            water = {"label": "unclear", "pages": []}
        else:
            water = _label("met" if "EP-1" in add_ons else "not_met", "schedule")
        return {
            "flood_peril": _label("met", "email", "estimate"),
            "engine_water_covered": water,
            "within_policy_period": period,
        }
    if incident == "theft":
        return {"theft_peril": _label("met", "police"), "within_policy_period": period}
    if incident == "fire":
        return {"fire_peril": _label("met", "email", "estimate"), "within_policy_period": period}
    return {
        "malicious_damage_peril": _label("met", "email", "police"),
        "within_policy_period": period,
    }


def summary(
    claims: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    dense: dict[str, Any],
    seed: int,
    n: int,
) -> dict[str, Any]:
    """Counts only: no value of any claim."""
    from collections import Counter

    docs = Counter()
    levels = Counter()
    registers = Counter()
    for claim in claims:
        for doc in claim["documents"]:
            docs[doc["kind"]] += 1
            if doc["level"] is not None:
                levels[f"{doc['kind']}:L{doc['level']}"] += 1
            if doc["kind"] == "email":
                registers[f"{doc['meta']['register']}/{doc['meta']['shape']}"] += 1
    labels = Counter(
        f"{code}:{item['label']}" for c in claims for code, item in c["conditions"].items()
    )
    return {
        "generator": "scripts.datagen.nearreal (ADR-135)",
        "statement": "Synthetic data made realistic; not production data.",
        "seed": seed,
        "claims": n,
        "incidents": dict(Counter(c["incident"] for c in claims)),
        "wording_arms": dict(Counter(c["wording_arm"] for c in claims)),
        "documents": dict(sorted(docs.items())),
        "scan_levels": dict(sorted(levels.items())),
        "email_register_shape": dict(sorted(registers.items())),
        "condition_labels": dict(sorted(labels.items())),
        "cases": dict(Counter(c["task"] for c in cases)),
        "claim_level_expected": dict(
            Counter(c["expected"] for c in cases if c["task"] == "coverage")
        ),
        "dense_wording": {
            "pages": dense["pages"],
            "clauses": len(dense["clauses"]),
            "clauses_starting_per_page": wording.clauses_per_page(dense),
        },
        "levels": {str(k): v.__dict__ for k, v in scans.LEVELS.items()},
    }


def committed_sample(out: Path, seed: int = SEED) -> list[str]:
    """The small committed sample (evidence/near-real-data/sample/): the dense wording, the
    rate table, and one claim's documents at every scan level, written with the canary
    identity of eval/canaries.json, so no other personal value is committed."""
    from scripts.datagen.common import load_canaries

    c = {k: v[0] for k, v in load_canaries().items()}
    ident = values.Identity(
        name=c["personal.name"],
        phone=c["personal.phone"],
        email=c["personal.email"],
        address=c["personal.address"],
        licence=c["personal.licence"],
        pan=c["personal.pan"],
        aadhaar=c["personal.aadhaar"],
        upi=c["financial.upi"],
        plate=c["vehicle.plate"],
        vin=c["vehicle.vin"],
        engine=c["vehicle.engine"],
        account=c["financial.account"],
        ifsc=c["financial.ifsc"],
        bank="HDFC Bank",
        policy=c["policy.number"],
        city="Chennai",
        state="Tamil Nadu",
    )
    rng = random.Random(seed)  # noqa: S311
    out.mkdir(parents=True, exist_ok=True)
    dense = wording.build(out / "motor_pkg_2026_1_dense.pdf")
    (out / "motor_pkg_2026_1_dense.json").write_text(json.dumps(dense, indent=1) + "\n", "utf-8")
    (out / "market_rates.json").write_text(
        json.dumps(estimates.MARKET_RATES, indent=1) + "\n", "utf-8"
    )
    written: list[str] = [
        "motor_pkg_2026_1_dense.pdf",
        "motor_pkg_2026_1_dense.json",
        "market_rates.json",
    ]
    day = date(2026, 11, 29)
    for level in scans.LEVELS:
        doc, _ = documents.estimate(ident, "CL-70000", "flood", day, documents.GARAGES[level], rng)
        image, _applied = scans.render(doc.pages[0], level, seed + level, ("RECEIVED", "REPAIR"))
        scans.scan_pdf(out / f"estimate_L{level}.pdf", [image])
        written.append(f"estimate_L{level}.pdf")
    police = documents.police_report(
        ident,
        "CL-70000",
        "theft",
        day,
        "Adyar, Chennai",
        ["alloy wheel with tyre", "infotainment unit"],
        rng,
        "Sample Relative",
    )
    scans.scan_pdf(out / "police_L2.pdf", [scans.render(police.pages[0], 2, seed)[0]])
    licence = documents.licence_copy(
        ident, date(2031, 5, 1), date(2014, 5, 2), rng, "Sample Relative"
    )
    scans.scan_pdf(out / "licence_L3.pdf", [scans.render(licence.pages[0], 3, seed)[0]])
    schedule = documents.schedule(
        ident,
        (date(2026, 4, 10), date(2027, 4, 9)),
        ["EP-1", "ZD-1"],
        650000,
        date(2022, 1, 5),
        rng,
    )
    scans.text_pdf(out / "schedule.pdf", schedule.pages, "policy_schedule")
    written += ["police_L2.pdf", "licence_L3.pdf", "schedule.pdf"]
    for n, incident in enumerate(("collision", "flood", "theft")):
        subject, body, _shape = prose.email(incident, rng)
        fill = {
            "plate": ident.plate,
            "date": _when(day, rng),
            "place": "Adyar, Chennai",
            "zone": "rear bumper and boot",
            "garage": documents.GARAGES[0],
            "policy": ident.policy,
            "vin": ident.vin,
            "phone": ident.phone,
            "email": ident.email,
            "name": ident.name,
            "address": ident.address,
            "earlier": _when(day, rng),
        }
        (out / f"email_{incident}.eml").write_bytes(
            _email(ident, prose.fill(subject, fill), prose.fill(body, fill), day, n)
        )
        written.append(f"email_{incident}.eml")
    return written
