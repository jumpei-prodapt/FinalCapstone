"""Measure what the free-text recognisers miss, per data class (ADR-031, W21, W24).

Two corpora, both generated, neither known to the recognisers:

- fixtures: the free text of the generated claims (tests/fixtures/synthetic: e-mail,
  transcript, every form's description and location). Their sensitive values are the
  canaries, so this shows the canaries are caught in every fixture channel.
- varied: values that are not canaries, drawn with a fixed seed for every required class,
  each put into several sentences of the kind the generated documents use, some with a cue
  word and some without, and a lower-case transcript variant. A value counts as missed if
  any of its letters or digits is left outside a recognised span.

Run: uv run python -m tests.integration.recogniser_measure
The printed numbers are what the report may quote; nothing else is measured here.
"""

from __future__ import annotations

import json
import random
import string
import sys
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from app.privacy.recognisers import Span, find_spans, verhoeff_valid
from harness.leak_scan import LeakScanner
from tests.support import documents

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "claims"
SEED = 20261212
PER_CLASS = 40


@dataclass
class Tally:
    total: int = 0
    missed: int = 0
    examples: list[str] = field(default_factory=list)

    @property
    def miss_rate(self) -> float:
        return self.missed / self.total if self.total else 0.0


# --- fixtures: canary catch in every generated free-text channel ---


def fixture_texts() -> Iterator[tuple[str, str]]:
    for claim in sorted(p for p in FIXTURES.iterdir() if p.is_dir()):
        form = json.loads((claim / "form.json").read_text(encoding="utf-8"))
        for key in ("description", "location"):
            if form.get(key):
                yield f"{claim.name}/form.{key}", form[key]
        if (claim / "email.eml").exists():
            yield f"{claim.name}/email", documents.email_text((claim / "email.eml").read_bytes())
        if (claim / "transcript.txt").exists():
            yield f"{claim.name}/transcript", (claim / "transcript.txt").read_text("utf-8")


def mask(text: str, spans: list[Span]) -> str:
    for span in reversed(spans):
        text = text[: span.start] + "tok_x_masked" + text[span.end :]
    return text


def measure_fixtures() -> dict[str, list[str]]:
    """Canary classes still found in each fixture text after masking (empty lists: none)."""
    scanner = LeakScanner.from_file()
    return {
        where: sorted(hit.data_class for hit in scanner.scan(mask(text, find_spans(text))))
        for where, text in fixture_texts()
    }


# --- over-masking: text with no personal data ---

POLICY = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "policy"


def neutral_texts() -> Iterator[tuple[str, str]]:
    """The generated policy wording (titles and clause texts) and the estimates' item
    lines and garage names: no personal data, so every masked word is over-masking."""
    for path in sorted(POLICY.glob("*.json")):
        for clause in json.loads(path.read_text(encoding="utf-8"))["clauses"]:
            yield f"{path.stem}/{clause['clause_code']}", f"{clause['title']}. {clause['text']}"
    for claim in sorted(p for p in FIXTURES.iterdir() if p.is_dir()):
        estimate = json.loads((claim / "estimate.json").read_text(encoding="utf-8"))
        lines = [estimate.get("garage_name", "")] + [i["item"] for i in estimate["items"]]
        yield f"{claim.name}/estimate", ". ".join(lines)


def measure_over_masking() -> tuple[int, int, list[str]]:
    """(words masked, words in total, the masked phrases) over the neutral texts."""
    masked_words = total_words = 0
    phrases: list[str] = []
    for _where, text in neutral_texts():
        total_words += len(text.split())
        for span in find_spans(text):
            masked_words += len(text[span.start : span.end].split())
            phrases.append(f"{span.data_class}: {text[span.start : span.end]}")
    return masked_words, total_words, phrases


# --- varied: non-canary values in generated sentences ---

FIRST = (
    "Suresh Lakshmi Mohammed Priya Gurpreet Anil Fatima Rajesh Deepa Venkatesh Harpreet "
    "Kavitha Abdul Sneha Arjun Thirumalai Bhavana Sanjay Meenakshi Rohan Ayesha Pradeep "
    "Nandini Joseph Farhan Revathi Manoj Shalini Imran Gayathri"
).split()
LAST = (
    "Iyer Narayanan Shaikh Venkataraman Sandhu Reddy Begum Chandrasekaran Nair Subramaniam "
    "Singh Ramasamy Rahim Kulkarni Mehta Murugesan Shetty Gupta Sundaram Deshpande Khan "
    "Pillai Banerjee Thomas Qureshi Krishnan Patil Menon Ansari Rao"
).split()
STREETS = "Gandhi Nehru Anna Kamaraj Tilak Patel Rajaji Ambedkar Station Temple".split()
STREET_KIND = "Road Street Lane Nagar Salai Cross".split()
LOCALITIES = "Mylapore Koramangala Andheri Kothrud Salt Lake Banjara Hills Alwarpet".split(" ")
CITIES = "Chennai Bengaluru Mumbai Pune Kolkata Hyderabad Coimbatore Kochi".split()
DIAGNOSES = (  # without articles: "a" before a masked value is not a leak
    "hairline fracture of the left wrist",
    "whiplash",
    "mild concussion",
    "dislocated shoulder",
    "fractured ribs",
    "deep laceration on the forehead",
    "soft tissue injury to the neck",
    "lower back pain",
    "sprained ankle",
    "spinal cord trauma",
)
STATES = "TN KA MH DL KL AP TS GJ WB UP".split()
BANKS = "SBIN ICIC HDFC UTIB KKBK PUNB BARB CNRB".split()
UPI_PSP = "okaxis oksbi ybl paytm okicici ibl".split()


def _digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice(string.digits) for _ in range(n))


def _letters(rng: random.Random, n: int) -> str:
    return "".join(rng.choice(string.ascii_uppercase) for _ in range(n))


def _aadhaar(rng: random.Random) -> str:
    while True:
        number = str(rng.randint(2, 9)) + _digits(rng, 11)
        if verhoeff_valid(number):
            return f"{number[:4]} {number[4:8]} {number[8:]}"


def _vin(rng: random.Random) -> str:
    alphabet = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"
    return "MA" + "".join(rng.choice(alphabet) for _ in range(9)) + _digits(rng, 6)


def _person(rng: random.Random) -> str:
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


GENERATORS: dict[str, Callable[[random.Random], str]] = {
    "personal.name": _person,
    "personal.phone": lambda r: rng_choice_format(
        r,
        ["+91 {a} {b}", "{a}{b}", "0{a}-{b}"],
        a=str(r.randint(6, 9)) + _digits(r, 4),
        b=_digits(r, 5),
    ),
    "personal.email": lambda r: (
        f"{r.choice(FIRST).lower()}.{r.choice(LAST).lower()}"
        f"{r.randint(1, 99)}@{r.choice(['gmail.com', 'yahoo.co.in', 'rediffmail.com'])}"
    ),
    "personal.address": lambda r: rng_choice_format(
        r,
        ["{n} {s} {k}, {l}, {c} {p}", "No. {n}, {s} {k}, {c} - {p}", "Flat {n}B, {l}, {c}"],
        n=str(r.randint(1, 250)),
        s=r.choice(STREETS),
        k=r.choice(STREET_KIND),
        l=r.choice(LOCALITIES),
        c=r.choice(CITIES),
        p=str(r.randint(110001, 799999)),
    ),
    "personal.licence": lambda r: rng_choice_format(
        r,
        ["{s}{o} {y}{n}", "{s}-{o}{y}{n}"],
        s=r.choice(STATES),
        o=_digits(r, 2),
        y=str(r.randint(2000, 2024)),
        n=_digits(r, 7),
    ),
    "personal.pan": lambda r: (
        _letters(r, 3) + r.choice("PCHFT") + _letters(r, 1) + _digits(r, 4) + _letters(r, 1)
    ),
    "personal.aadhaar": _aadhaar,
    "policy.number": lambda r: rng_choice_format(
        r,
        ["POL-MTR-{a}-{n}", "OG-{y}-{n}-{m}", "{n}/{m}/00"],
        a=_letters(r, 4),
        n=_digits(r, 4),
        m=_digits(r, 8),
        y=str(r.randint(20, 26)),
    ),
    "vehicle.plate": lambda r: rng_choice_format(
        r,
        ["{s} {o} {l} {n}", "{s}{o}{l}{n}", "{s}-{o}-{l}-{n}"],
        s=r.choice(STATES),
        o=_digits(r, 2),
        l=_letters(r, 2),
        n=_digits(r, 4),
    ),
    "vehicle.vin": _vin,
    "vehicle.engine": lambda r: _letters(r, 1) + _digits(r, 2) + _letters(r, 3) + _digits(r, 6),
    "financial.account": lambda r: _digits(r, r.randint(11, 16)),
    "financial.ifsc": lambda r: r.choice(BANKS) + "0" + _digits(r, 6),
    "financial.upi": lambda r: rng_choice_format(
        r,
        ["{f}.{l}@{p}", "{m}@{p}"],
        f=r.choice(FIRST).lower(),
        l=r.choice(LAST).lower(),
        p=r.choice(UPI_PSP),
        m=str(r.randint(6, 9)) + _digits(r, 9),
    ),
    "health.diagnosis": lambda r: r.choice(DIAGNOSES),
}


def rng_choice_format(rng: random.Random, formats: list[str], **parts: str) -> str:
    return rng.choice(formats).format(**parts)


# Sentences in the style of the generated e-mails, transcripts and letters. "{v}" is the
# value. Templates without a cue word are the hard cases.
TEMPLATES: dict[str, tuple[str, ...]] = {
    "personal.name": (
        "I am {v} and my car was hit from behind.",
        "Regards,\n{v}\n",
        "Caller: My name is {v}.",
        "The other driver, {v}, admitted fault.",
        "{v} from the garage called about the estimate.",
        "Please speak to {v} at the workshop.",
    ),
    "personal.phone": ("Please call me on {v}.", "Caller: {v}.", "My number is {v} if needed."),
    "personal.email": ("Write to {v} with the estimate.", "Sender: {v}"),
    "personal.address": ("I live at {v}.", "Send the cheque to {v}.", "Address: {v}"),
    "personal.licence": ("My driving licence is {v}.", "DL no. {v} was shown to the police."),
    "personal.pan": ("PAN {v} for the TDS.", "The driver's PAN is {v}."),
    "personal.aadhaar": ("Aadhaar {v} attached.", "Caller gave {v} for KYC."),
    "policy.number": (
        "insured under policy {v}.",
        "The policy is {v} and it is active.",
        "Ref {v} for the claim.",
    ),
    "vehicle.plate": ("My car {v} was damaged.", "Vehicle: {v}", "the car is {v}."),
    "vehicle.vin": ("Chassis number {v}.", "VIN {v} matches the RC."),
    "vehicle.engine": ("engine number {v}.", "Engine no: {v}"),
    "financial.account": (
        "Pay the claim to account {v}.",
        "Transfer to A/c {v} please.",
        "Use {v} for the refund.",
    ),
    "financial.ifsc": ("(IFSC {v})", "Branch code {v}."),
    "financial.upi": ("My UPI id is {v}.", "Refund the excess to {v}."),
    "health.diagnosis": (
        "At the hospital I was treated for {v}.",
        "He has {v}.",
        "The doctor noted {v} after the accident.",
    ),
}


# A transcript or OCR line without capitals: one with a cue, one without.
LOWER_CASE_NAME_TEMPLATES = (
    "caller: my name is {v}, the car was hit.",
    "agent: i spoke to {v} at the garage yesterday.",
)


def _missed(text: str, start: int, value: str) -> bool:
    covered = set()
    for span in find_spans(text):
        covered.update(range(span.start, span.end))
    return any(c.isalnum() and (start + i) not in covered for i, c in enumerate(value))


def measure_varied(per_class: int = PER_CLASS, seed: int = SEED) -> dict[str, Tally]:
    """Per class: values times templates, and how many were not fully masked. The key
    "personal.name (lower case)" is the same names in lower-case transcript lines."""
    rng = random.Random(seed)  # noqa: S311 - repeatable test data, not secrets
    tallies: dict[str, Tally] = defaultdict(Tally)
    for data_class, generate in GENERATORS.items():
        for _ in range(per_class):
            value = generate(rng)
            for template in TEMPLATES[data_class]:
                text = template.replace("{v}", value)
                tally = tallies[data_class]
                tally.total += 1
                if _missed(text, text.index(value), value):
                    tally.missed += 1
                    if len(tally.examples) < 3:
                        tally.examples.append(template)
            if data_class == "personal.name":
                for template in LOWER_CASE_NAME_TEMPLATES:
                    text = template.replace("{v}", value.lower())
                    tally = tallies["personal.name (lower case)"]
                    tally.total += 1
                    tally.missed += _missed(text, text.index(value.lower()), value.lower())
    return dict(tallies)


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def main() -> None:
    fixtures = measure_fixtures()
    leaked = {where: classes for where, classes in fixtures.items() if classes}
    _out(f"fixtures: {len(fixtures)} free texts, canary classes left after masking: {leaked}")
    masked, total, phrases = measure_over_masking()
    _out(f"over-masking: {masked} of {total} words masked in text with no personal data")
    for phrase in sorted(set(phrases)):
        _out(f"  {phrase}")
    _out(f"varied values (seed {SEED}, {PER_CLASS} values per class):")
    _out(f"  {'class':32} {'missed':>6} / {'total':<5} miss rate")
    for data_class, tally in sorted(measure_varied().items()):
        _out(
            f"  {data_class:32} {tally.missed:>6} / {tally.total:<5} {tally.miss_rate:6.1%}"
            + (f"   e.g. {tally.examples}" if tally.examples else "")
        )


if __name__ == "__main__":
    main()
