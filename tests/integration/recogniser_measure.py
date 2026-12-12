"""Measure what the free-text recognisers miss and over-mask, per data class (ADR-031,
W21, W24). Run: uv run python -m tests.integration.recogniser_measure

READ THIS FIRST: the varied sentences below were written together with the rules, by the
same person, so the numbers are an upper bound on how well the rules do on text like
this, not recall on documents nobody has seen. The "(hard)" rows are cases the rules are
known to be weak on, kept so that the weakness stays visible.

- fixtures: the free text of the generated claims (tests/fixtures/synthetic: e-mail,
  transcript, every form's description and location). Their values are the canaries; the
  report counts how many texts carried a canary at all before masking.
- varied: non-canary values drawn with a fixed seed for every required class, each put
  into several sentences. Every text goes through the real pipeline without the vault
  (tokenise_for_measurement_only), as are the fixture texts. Each value is counted once as one of:
    rejected  the pipeline refused the text (fail closed: stored nowhere),
    leaked    a letter or digit of the value is left in clear,
    exact     one span of the expected class covers the whole value,
    other     fully masked, but split or under another class.
- over-masking: words masked in text with no personal data (policy wording, estimate
  lines, and claim sentences written to carry none).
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

from cryptography.fernet import Fernet

from app.privacy.free_text import RecognitionFailed, tokenise_for_measurement_only
from app.privacy.recognisers import find_spans, verhoeff_valid
from app.privacy.tokens import Tokenizer
from harness.leak_scan import LeakScanner
from tests.support import documents

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "claims"
SEED = 20261212
_TOKENIZER = Tokenizer("m" * 32, Fernet.generate_key().decode())
PER_CLASS = 40


@dataclass
class Tally:
    total: int = 0
    rejected: int = 0
    leaked: int = 0
    exact: int = 0
    other: int = 0
    examples: list[str] = field(default_factory=list)  # templates that leaked

    @property
    def leak_rate(self) -> float:
        return self.leaked / self.total if self.total else 0.0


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


def measure_fixtures() -> dict[str, tuple[list[str], list[str]]]:
    """Per fixture text, through the real pipeline without the vault: (canary classes in it
    before, classes left after; ["rejected"] if the pipeline refused it)."""
    scanner = LeakScanner.from_file()
    results = {}
    for where, text in fixture_texts():
        before = sorted(hit.data_class for hit in scanner.scan(text))
        try:
            out = tokenise_for_measurement_only(_TOKENIZER, text).text
        except RecognitionFailed:
            results[where] = (before, ["rejected"])
            continue
        results[where] = (before, sorted(hit.data_class for hit in scanner.scan(out)))
    return results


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
    for i, sentence in enumerate(NEUTRAL_CLAIM_SENTENCES):
        yield f"claim-sentence-{i}", sentence


# Claim text with no personal data: add-ons, negations, amounts, car makes, road words.
NEUTRAL_CLAIM_SENTENCES = (
    "Rear-end collision at a signal; rear bumper and boot lid damaged.",
    "Own damage only, no injury to anyone and no third party involved.",
    "The car was parked on the hard shoulder of the road when it was hit.",
    "Engine Protect and Return to Invoice add-ons apply; Roadside Assistance towed the car.",
    "Zero Depreciation cover was bought with the policy; the NCB is 25 percent.",
    "Front bumper, bonnet and headlamp repair estimate INR 185000 including GST.",
    "The driver was not at fault, estimate Rs 120000, survey done on 03/12/2026.",
    "Her Maruti Suzuki Swift was hit by a Hyundai Creta near the junction.",
    "Flood water entered the cabin during Cyclone Michaung; hydrostatic lock suspected.",
    "Claimant reported no fracture and no injury; the airbag did not deploy.",
)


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
LOCALITIES = (
    "Mylapore",
    "Koramangala",
    "Andheri",
    "Kothrud",
    "Salt Lake",
    "Banjara Hills",
    "Alwarpet",
)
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


# Cases the rules are known to be weak on (W24), measured as separate "(hard)" rows.
HARD_TEMPLATES: dict[str, tuple[str, ...]] = {
    "personal.name": (
        "caller: my name is {lower}, the car was hit.",
        "agent: i spoke to {lower} at the garage yesterday.",
        "INSURED: {upper}",
        "{upper} SIGNED THE FORM.",
    ),
    "vehicle.engine": ("The number {v} is stamped on the block.",),
}
# Fixed sentences: (sentence, the sensitive phrase in it).
HARD_SENTENCES: dict[str, tuple[tuple[str, str], ...]] = {
    "health.diagnosis": (
        ("He has a broken nose and a cut lip.", "broken nose and a cut lip"),
        ("She was in plaster for six weeks.", "in plaster for six weeks"),
    ),
}


def _classify(text: str, value: str, data_class: str, tally: Tally, template: str) -> None:
    tally.total += 1
    start = text.index(value)
    try:
        tokenise_for_measurement_only(_TOKENIZER, text)
    except RecognitionFailed:
        tally.rejected += 1
        return
    spans = find_spans(text)
    covered = {i for span in spans for i in range(span.start, span.end)}
    if any(c.isalnum() and (start + i) not in covered for i, c in enumerate(value)):
        tally.leaked += 1
        if len(tally.examples) < 3:
            tally.examples.append(template)
    elif any(
        s.data_class == data_class and s.start <= start and s.end >= start + len(value)
        for s in spans
    ):
        tally.exact += 1
    else:
        tally.other += 1


def measure_varied(per_class: int = PER_CLASS, seed: int = SEED) -> dict[str, Tally]:
    """Per class (and per "(hard)" class): values times templates, sorted into rejected,
    leaked, exact and other."""
    rng = random.Random(seed)  # noqa: S311 - repeatable test data, not secrets
    tallies: dict[str, Tally] = defaultdict(Tally)
    for data_class, generate in GENERATORS.items():
        for _ in range(per_class):
            value = generate(rng)
            for template in TEMPLATES[data_class]:
                text = template.replace("{v}", value)
                _classify(text, value, data_class, tallies[data_class], template)
            for template in HARD_TEMPLATES.get(data_class, ()):
                forms = {"{v}": value, "{lower}": value.lower(), "{upper}": value.upper()}
                key = next(k for k in forms if k in template)
                text = template.replace(key, forms[key])
                hard = tallies[f"{data_class} (hard)"]
                _classify(text, forms[key], data_class, hard, template)
    for data_class, sentences in HARD_SENTENCES.items():
        for sentence, phrase in sentences:
            hard = tallies[f"{data_class} (hard)"]
            _classify(sentence, phrase, data_class, hard, sentence)
    return dict(tallies)


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def main() -> None:
    _out("NOTE: varied sentences were written with the rules; an upper bound, not recall.")
    fixtures = measure_fixtures()
    carrying = [where for where, (before, _after) in fixtures.items() if before]
    left = {where: after for where, (_before, after) in fixtures.items() if after}
    _out(
        f"fixtures: {len(fixtures)} free texts, {len(carrying)} carry canaries before "
        f"masking; canary classes left after masking: {left}"
    )
    masked, total, phrases = measure_over_masking()
    _out(f"over-masking: {masked} of {total} words masked in text with no personal data")
    for phrase in sorted(set(phrases)):
        _out(f"  {phrase}")
    _out(f"varied values (seed {SEED}, {PER_CLASS} values per class):")
    header = f"  {'class':34} {'total':>5} {'rejected':>8} {'leaked':>6} {'exact':>5} {'other':>5}"
    _out(header)
    for data_class, t in sorted(measure_varied().items()):
        _out(
            f"  {data_class:34} {t.total:>5} {t.rejected:>8} {t.leaked:>6} {t.exact:>5}"
            f" {t.other:>5}" + (f"   leaked in: {t.examples}" if t.examples else "")
        )


if __name__ == "__main__":
    main()
