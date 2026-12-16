"""Names and misread identifiers left in clear, and words masked that are not personal
data, before and after a change to the recognisers (W195, W196, W206). No key, no network.

    uv run python -m scripts.datagen.nearreal.measure_names [--seed N] [--per-class 300]

measure_recall.py counts every class in its own sentences. This adds, for names and the
misread identifiers:

- a second sentence set (HELD_OUT below). It is not independent: it was written by the
  author of the ADR-156 rules and added in the same commit (79161ac), and every cue its
  name sentences use ("handed over by", "Statement of", "I,", "met", "told by") is one of
  the rules' cues. No rule or word list was changed on its results, but it is a second
  development set, not a check (W284); the gap between the two sets shows only the
  tuning to measure_recall's own sentences;
- passed_gateway: a leaked value whose tokenised sentence the gateway's own check
  (`holds_clear_value`) passes, so it would be sent in production;
- over-masking: letters and digits outside the value that tokenisation replaces in the
  same sentences (context words such as "called" or "Kindly" masked as a name), and the
  spans found in text with no personal data (measure_recall's garage names, estimate lines,
  dense wording clauses and claim numbers, plus wording sentences and motor words written
  in lower case and in capitals, the way OCR and transcripts give them).

Writes counts only (`--out`); no value or sentence is written.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from app.privacy.free_text import (
    RecognitionFailed,
    ranges_for_measurement_only,
    tokenise_for_measurement_only,
)
from app.privacy.recognisers import find_spans
from app.privacy.scan import holds_clear_value
from scripts.datagen.nearreal import estimates, measure_recall, values, wording
from scripts.datagen.nearreal.measure_recall import CONTEXTS, DECLARABLE, TOKENIZER, dropped

CLASSES = (
    "personal.name",
    "personal.phone",
    "financial.account",
    "vehicle.plate",
    "personal.pan",
    "financial.ifsc",
)

# Written on 2026-12-16 by the author of the ADR-156 rules and committed with them; its
# cues are the rules' cues, so it is a second development set, not an independent check
# (W284). No rule was changed on its results.
HELD_OUT: dict[str, tuple[str, ...]] = {
    "personal.name": (
        "Spoke to {v} at the spot.",
        "Driver name - {v}",
        "{v}\nPh: see above",
        "The vehicle was handed over by {v} to the garage.",
        "Witness: {v} (neighbour)",
        "Accident reported by my father {v}.",
        "Thanks & regards\n{v}",
        "As told by {v}, the truck hit from behind.",
        "Claimant name {v}",
        "{v} - 2nd party",
        "Please call {v} or me.",
        "Nominee: {v}",
        "my wife {v} was in the car",
        "Statement of {v} recorded at the police station.",
        "I, {v}, owner of the vehicle, state that the facts are true.",
        "Surveyor met {v} on site",
    ),
    "personal.phone": (
        "Phone no {v}",
        "reach me at {v}",
        "Mob. {v}",
        "{v} (whatsapp)",
        "Contact: {v} / email below",
        "Tel {v}",
    ),
    "financial.account": (
        "A/C No. {v}",
        "Savings account {v} with HDFC",
        "acc no {v}",
        "Beneficiary account: {v}",
    ),
    "vehicle.plate": (
        "Reg. No. {v}",
        "Vehicle {v} damaged on the left side",
        "registration number {v}",
        "The truck {v} did not stop.",
        "Insured vehicle: {v}",
    ),
    "personal.pan": ("PAN No. {v}", "pan {v}", "Permanent Account Number {v}"),
    "financial.ifsc": ("IFSC Code: {v}", "ifsc {v}", "Branch IFSC {v}"),
}

# Text with no personal data where a name cue is followed by a word that is not in the
# word lists: Hinglish, insurers and authorities, verbs, document words (review of ADR-156,
# 2026-12-16: none of the sets above had one). Written while fixing that over-masking, so
# it is a development set like the others; the reviewer's own 60 sentences are the check.
AFTER_A_CUE = (
    "driver ne bola brake fail ho gaya",
    "Spoke to ICICI Lombard about the claim",
    "my friend borrowed the car for the weekend",
    "policy is with hdfc ergo since last year",
    "the accident was reported by rto officials",
    "letter sent on behalf of hdfc bank",
    "showroom requested the claim form",
    "insured name is mismatch in the rc",
    "signed discharge voucher attached",
    "vehicle handed over to authorised workshop",
    "my brother gaadi chala raha tha",
    "I am bahut pareshan about the delay",
    "owner: gaadi garage mein khadi hai",
    "caller: accident kal raat hua tha",
    "my father ko chot lagi",
    "driver ka licence valid hai",
    "witness: koi nahi tha",
    "my wife ne photo bheja",
    "spoke to bajaj allianz helpline",
    "contacted tata aig customer care",
    "met surveyor at the workshop",
    "handed over by tow truck operator",
    "statement of facts attached",
    "on behalf of the company",
    "this is regarding claim intimation",
    "i am attaching the bill",
    "my son was driving",
    "driver: unknown",
    "insured: not available",
    "claimant: same as above",
    "nominee: as per policy",
    "my brother drove carefully",
    "my neighbour noticed smoke",
    "my uncle advised me to claim",
    "regards team motor claims",
    "attention claims department",
    "care of branch office",
    "talked to cashless desk",
    "spoke to roadside assistance",
    "speaking with service advisor",
    "informed by traffic police",
    "accompanied by tow van",
    "reported by passerby",
    "my cousin ki bike thi",
    "mera bhai driver tha",
    "customer: payment pending hai",
    "owner name - same",
    "caller: gaadi ka bumper toot gaya",
    "the insured vehicle was stationary",
    "my colleague dropped me home",
    "spoke to new india assurance",
    "spoke to united india insurance office",
    "spoke to oriental insurance surveyor",
    "contact rsa team",
    "witness: none present",
    "driver - self",
    "applicant: individual",
    "this is urgent",
    "i am unable to attend",
    "my husband filed fir",
)

# Text with no personal data, in the cases OCR and transcripts give it.
MOTOR_WORDS = (
    "front bumper damaged and headlamp broken",
    "rear windshield glass cracked, dicky door dent",
    "left side mirror assembly replaced",
    "vehicle towed to the authorised workshop",
    "spot survey done, photos taken",
    "no third party injury reported",
    "claim intimated on the same day",
    "please process the claim at the earliest",
    "estimate attached for your approval",
    "the car was parked near the market",
    "radiator and condenser need replacement",
    "accident happened due to heavy rain",
    "garage said repair will take two weeks",
    "kindly arrange cashless settlement",
    "insured informed the police station",
)


def _measure_value(text: str, start: int, value: str, known: dict[str, str]) -> dict[str, Any]:
    try:
        ranges = ranges_for_measurement_only(TOKENIZER, text, known)
        tokenised = tokenise_for_measurement_only(TOKENIZER, text, known).text
    except RecognitionFailed:
        return {"outcome": "refused", "context_masked": 0, "context_chars": 0}
    covered = {i for r in ranges for i in range(r.start, r.end)}
    inside = set(range(start, start + len(value)))
    alnum = [i for i in inside if text[i].isalnum()]
    left = sum(1 for i in alnum if i not in covered)
    outcome = "masked" if left == 0 else ("leaked" if left * 2 >= len(alnum) else "partly_masked")
    context = [i for i, c in enumerate(text) if c.isalnum() and i not in inside]
    result = {
        "outcome": outcome,
        "context_chars": len(context),
        "context_masked": sum(1 for i in context if i in covered),
    }
    if outcome == "leaked":
        result["passed_gateway"] = not holds_clear_value(tokenised)
    return result


def measure(per_class: int, seed: int, contexts_set: str) -> dict[str, Any]:
    contexts = CONTEXTS if contexts_set == "official" else HELD_OUT
    rng = random.Random(seed)  # noqa: S311 - repeatable synthetic data
    drop_rng = random.Random(seed + 1)  # noqa: S311
    tally: dict[str, Counter[str]] = {}
    for data_class in CLASSES:
        for _ in range(per_class):
            canonical = measure_recall._value(rng, data_class)
            written, _variant = values.written(data_class, canonical, rng)
            spellings = {
                "as_written": written,
                "ocr_1": values.ocr_noised(written, rng, 1),
                "ocr_2": values.ocr_noised(written, rng, 2),
                "drop_1": dropped(written, drop_rng),
            }
            for spelling, shown in spellings.items():
                text = rng.choice(contexts[data_class]).replace("{v}", shown)
                start = text.index(shown)
                settings = ["undeclared"] + (["declared"] if data_class in DECLARABLE else [])
                for setting in settings:
                    known = (
                        {canonical: TOKENIZER.token_for(data_class, canonical)}
                        if setting == "declared"
                        else {}
                    )
                    r = _measure_value(text, start, shown, known)
                    t = tally.setdefault(f"{data_class}|{setting}|{spelling}", Counter())
                    t[r["outcome"]] += 1
                    t["passed_gateway"] += int(r.get("passed_gateway", False))
                    t["context_chars"] += r["context_chars"]
                    t["context_masked"] += r["context_masked"]
    return {k: dict(v) for k, v in sorted(tally.items())}


def no_personal_data(seed: int) -> dict[str, Any]:
    rng = random.Random(seed)  # noqa: S311
    out = measure_recall.overmasking(rng)
    clauses = [f"{c[0]} {c[2]}. {c[3]}" for c in wording.CLAUSES]
    lines = [
        f"{estimates.misspell(item, rng, 0.8)} 1 No."
        for peril in sorted(estimates.MARKET_RATES)
        for item in estimates.MARKET_RATES[peril]
    ]
    for name, texts in {
        "wording_lower": [c.lower() for c in clauses],
        "wording_upper": [c.upper() for c in clauses],
        "estimate_lines_upper": [line.upper() for line in lines],
        "motor_words_lower": list(MOTOR_WORDS),
        "motor_words_upper": [t.upper() for t in MOTOR_WORDS],
        "motor_words_capitalised": [t.capitalize() for t in MOTOR_WORDS],
        "after_a_cue": list(AFTER_A_CUE),
    }.items():
        spans: Counter[str] = Counter()
        refused = 0
        for text in texts:
            try:
                tokenise_for_measurement_only(TOKENIZER, text)
            except RecognitionFailed:
                refused += 1
                continue
            for span in find_spans(text):
                spans[span.data_class] += 1
        out[name] = {
            "texts": len(texts),
            "refused": refused,
            "spans_by_class": dict(sorted(spans.items())),
            "texts_with_any_span": sum(1 for t in texts if find_spans(t)),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-class", type=int, default=300)
    parser.add_argument("--seed", type=int, default=measure_recall.SEED)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = {
        "per_class": args.per_class,
        "seed": args.seed,
        "official": measure(args.per_class, args.seed, "official"),
        "held_out": measure(args.per_class, args.seed, "held_out"),
        "no_personal_data": no_personal_data(args.seed),
        "statement": "Synthetic values made realistic (ADR-135); not real people.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    for contexts_set in ("official", "held_out"):
        for key, row in result[contexts_set].items():
            n = sum(row.get(k, 0) for k in ("masked", "leaked", "partly_masked", "refused"))
            sys.stdout.write(
                f"{contexts_set:9} {key:42} n={n:4} leaked={row.get('leaked', 0):4} "
                f"sent={row['passed_gateway']:4} partly={row.get('partly_masked', 0):4} "
                f"refused={row.get('refused', 0):3} ctx_masked={row['context_masked']:5}"
                f"/{row['context_chars']}\n"
            )
    for name, row in result["no_personal_data"].items():
        sys.stdout.write(
            f"no-PII {name:28} texts={row['texts']:4} with_span={row['texts_with_any_span']:4} "
            f"spans={sum(row['spans_by_class'].values()):4} refused={row['refused']}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
