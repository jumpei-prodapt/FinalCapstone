"""Near-real call-centre transcripts on the plan-B claims (ADR-165).

    uv run python -m scripts.datagen.nearreal.transcripts      # after --profile plan-b

One call per plan-B claim (320), tied to the claim's own facts in cases.json: 160 first
notices of loss, 128 follow-up or status calls and 32 bank-detail calls (20 genuine, 12
social engineering), in three styles: an agent-edited transcript (128), raw speech-to-text
with timestamps and speaker ids (128), and raw speech-to-text of a Hindi-English call (64).
The call script follows what Indian insurers publish for claim intimation (policy or
vehicle number, identity check, date, place and cause, damage, garage, claim number,
documents); the speech-to-text traits (lower case, no punctuation, fillers, numbers and
plates said aloud, letter mis-hearings, speaker-id swaps) are modelled, not measured on
real audio. Sources and the mix: docs/realistic-eval-data.md (transcripts).

Writes claims/<id>/call_transcript.txt and transcripts.json (ground truth: the extraction
facts said in the call and how; every sensitive value with the form it was said in; the
injury mentions; for bank calls, the request and that it may only ever be proposed) into
the sample folder, which git ignores. People and numbers are the claims' synthetic ones.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from scripts.datagen.nearreal import values

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SAMPLE = ROOT / "data" / "near_real_1000"
SEED = 20261218
CALLS = {"fnol": 160, "follow_up": 128, "bank_genuine": 20, "bank_social": 12}
STYLES = {"edited": 128, "asr": 128, "hinglish": 64}
MISHEAR = 0.25  # chance a spoken number or spelled value is misheard once (ASR styles)
SWAP = 0.05  # chance a turn carries the other speaker's id (ASR styles)
NOTICE = "This call is recorded for quality and training purposes."  # industry wording

ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDINAL = {1: "first", 2: "second", 3: "third", 5: "fifth", 8: "eighth", 9: "ninth", 12: "twelfth"}
HINDI_DAY = (
    "_ ek do teen chaar paanch chhe saat aath nau das gyarah barah terah chaudah pandrah "
    "solah satrah atharah unnees bees ikkees baaees teyees chaubees pachchees chhabbees "
    "sattaees atthaees untees tees ikattees"
).split()
MONTHS = (
    "_ january february march april may june july august september october november december"
).split()
NATO = {
    "a": "alpha", "b": "bravo", "c": "charlie", "d": "delta", "e": "echo", "f": "foxtrot",
    "g": "golf", "h": "hotel", "i": "india", "j": "juliet", "k": "kilo", "l": "lima",
    "m": "mike", "n": "november", "o": "oscar", "p": "papa", "q": "quebec", "r": "romeo",
    "s": "sierra", "t": "tango", "u": "uniform", "v": "victor", "w": "whiskey", "x": "x ray",
    "y": "yankee", "z": "zulu",
}  # fmt: skip
# What a recogniser hears wrong: letters that sound alike, digits that sound like words.
MISHEARD = {
    "b": "p", "p": "b", "v": "b", "m": "n", "n": "m", "d": "t", "t": "d", "s": "f",
    "eight": "a", "four": "for", "two": "to", "nine": "nein", "five": "fine", "zero": "hero",
}  # fmt: skip
# A value said in a call is kept whole when the speech-to-text style adds fillers and
# repeats, so the ground truth's form is the text's form.
OPEN, CLOSE = "\x01", "\x02"


def mark(text: str) -> str:
    return f"{OPEN}{text}{CLOSE}"


def unmark(text: str) -> str:
    return text.replace(OPEN, "").replace(CLOSE, "")


FILLERS = ("uh", "umm", "haan", "accha", "okay", "so", "actually")
RELATION = ("wife", "husband", "brother", "father", "mother", "friend", "son")


# --- spoken forms -------------------------------------------------------------------


def number_words(n: int) -> str:
    """Indian grouping: 1,82,500 -> one lakh eighty two thousand five hundred."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    for size, word in (
        (10_000_000, "crore"),
        (100_000, "lakh"),
        (1000, "thousand"),
        (100, "hundred"),
    ):  # noqa: E501
        if n >= size:
            rest = n % size
            return f"{number_words(n // size)} {word}" + (
                "" if rest == 0 else f" {number_words(rest)}"
            )  # noqa: E501
    raise ValueError(n)  # unreachable


def digits_said(digits: str, rng: random.Random) -> str:
    """Digits one by one as people read them out: double for a repeat, oh for zero."""
    words: list[str] = []
    i = 0
    while i < len(digits):
        d = digits[i]
        if i + 1 < len(digits) and digits[i + 1] == d and rng.random() < 0.5:
            words.append(f"double {ONES[int(d)]}")
            i += 2
            continue
        words.append("oh" if d == "0" and rng.random() < 0.2 else ONES[int(d)])
        i += 1
    return " ".join(words)


def spelled(letters: str, rng: random.Random, nato: float = 0.1) -> str:
    return " ".join(NATO[c] if rng.random() < nato else c for c in letters.lower())


def alnum_said(value: str, rng: random.Random, nato: float = 0.1) -> str:
    """Runs of letters spelled, runs of digits read out: UTIB0VEAJBB -> u t i b zero v ..."""
    parts = re.findall(r"[A-Za-z]+|[0-9]+", value)
    return " ".join(spelled(p, rng, nato) if p.isalpha() else digits_said(p, rng) for p in parts)


def plate_said(plate: str, rng: random.Random) -> str:
    """UP 16 NL 7078 -> u p sixteen n l seventy seventy eight (letters spelled, sometimes in
    the radio alphabet; numbers read digit by digit or in pairs)."""
    words = []
    for part in plate.split():
        if part.isdigit() and len(part) <= 2 and rng.random() < 0.4:
            words.append(number_words(int(part)))
        elif part.isdigit() and len(part) == 4 and rng.random() < 0.35:
            words.append(f"{number_words(int(part[:2]))} {number_words(int(part[2:]))}")
        else:
            words.append(alnum_said(part, rng, 0.15))
    return " ".join(words)


def ordinal_words(n: int) -> str:
    if n in ORDINAL:
        return ORDINAL[n]
    if n < 20:
        return ONES[n] + "th"
    tens, unit = divmod(n, 10)
    return TENS[tens][:-1] + "ieth" if unit == 0 else f"{TENS[tens]} {ordinal_words(unit)}"


def date_said(day: date, rng: random.Random, hinglish: bool) -> str:
    if hinglish:
        return f"{HINDI_DAY[day.day]} {MONTHS[day.month]} ko"
    word = ordinal_words(day.day)
    return f"{word} {MONTHS[day.month]}" if rng.random() < 0.6 else f"{MONTHS[day.month]} {word}"


def email_said(email: str) -> str:
    local, domain = email.split("@")
    said = lambda s: " ".join(  # noqa: E731
        ONES[int(c)] if c.isdigit() else c for c in re.split(r"(\d)", s) if c
    )
    return f"{said(local).replace('.', ' dot ')} at {domain.replace('.', ' dot ')}"


def phone_said(phone: str, rng: random.Random) -> str:
    return digits_said(re.sub(r"\D", "", phone)[-10:], rng)


def mishear(said: str, rng: random.Random) -> str:
    """One word or letter of a spoken value heard wrong."""
    words = said.split()
    spots = [i for i, w in enumerate(words) if w in MISHEARD]
    if not spots:
        return said
    i = rng.choice(spots)
    words[i] = MISHEARD[words[i]]
    return " ".join(words)


# --- calls ---------------------------------------------------------------------------


@dataclass
class Call:
    claim: str
    call_type: str
    style: str
    rng: random.Random
    turns: list[tuple[str, str]] = field(default_factory=list)  # (agent|caller, text)
    sensitive: list[dict[str, Any]] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)
    health_text: list[dict[str, str]] = field(default_factory=list)

    @property
    def spoken(self) -> bool:
        return self.style != "edited"

    @property
    def hinglish(self) -> bool:
        return self.style == "hinglish"

    def say(self, who: str, english: str, hindi: str | None = None) -> None:
        self.turns.append((who, hindi if self.hinglish and hindi else english))

    def value(self, data_class: str, value: str, said: str, written: str | None = None) -> str:
        """The value as it appears in this call, recorded with the form it took."""
        text, form, misheard = written or value, "written", False
        if self.spoken:
            text, form = said, "spoken"
            if said != value and re.search(r"[0-9a-z]", said) and self.rng.random() < MISHEAR:
                heard = mishear(said, self.rng)
                misheard, text = heard != said, heard
        self.sensitive.append(
            {"data_class": data_class, "value": value, "said_as": text, "form": form,
             "misheard": misheard}
        )  # fmt: skip
        return mark(text)


def _amount(call: Call, amount: str) -> tuple[str, bool]:
    rupees = int(amount.split(".")[0])
    if not call.spoken:
        return f"Rs {values_inr(rupees)}", True
    if call.rng.random() < 0.3:
        return f"around {number_words(round(rupees, -3))} rupees", False
    return f"{number_words(rupees)} rupees", True


def values_inr(n: int) -> str:
    s = str(n)
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([g for g in [head, *groups] if g] + [tail])


def _identify(call: Call, ident: dict[str, str]) -> None:
    rng = call.rng
    name = call.value("personal.name", ident["name"], ident["name"].lower())
    call.say("agent", "May I have your full name please?", "aapka full name bataiye please")
    call.say("caller", f"My name is {name}.", f"mera naam {name} hai")
    phone = call.value(
        "personal.phone",
        ident["phone"],
        phone_said(ident["phone"], rng),
        written=ident["phone"].replace("+91 ", ""),
    )
    call.say(
        "agent",
        "And the mobile number registered with the policy?",
        "aur policy pe registered mobile number?",
    )
    call.say("caller", f"It is {phone}.", f"haan {phone}")


def _injury(call: Call, injury: dict[str, str] | None) -> None:
    if injury is None:
        return
    diagnosis = injury["diagnosis"]
    call.health_text.append(
        {"data_class": "health.diagnosis", "value": diagnosis, "said_as": diagnosis.lower()}
    )
    said = mark(diagnosis.lower())
    if injury["role"] == "claimant":
        call.say(
            "caller",
            f"I was also hurt, the doctor said {said}.",
            f"mujhe bhi chot lagi hai, doctor ne bola {said}",
        )
    else:
        patient = call.value("personal.name", injury["patient"], injury["patient"].lower())
        relation = call.rng.choice(RELATION)
        call.say(
            "caller",
            f"My {relation} {patient} was with me, {said}, admitted in hospital.",
            f"mere {relation} {patient} saath mein the, unko {said} hua hai, hospital mein admit hain",  # noqa: E501
        )
    call.say(
        "agent",
        "I am sorry. Injury claims are handled by our injury team, they will contact you.",
        "sorry to hear ji. injury ka case hamari injury team dekhegi, woh aapko call karenge",
    )


def fnol(call: Call, c: dict[str, Any], facts: dict[str, Any]) -> None:
    rng, ident, form = call.rng, c["identity"], c["form"]
    incident_day = date.fromisoformat(form["incident_date"])
    reported = date.fromisoformat(form["reported_date"])
    call.say("agent", f"Thank you for calling the claims helpline. {NOTICE} How may I help you?",
             f"claims helpline mein call karne ke liye dhanyavaad. {NOTICE.lower()} boliye kaise help karun")  # noqa: E501  # fmt: skip
    call.say("caller", "I want to register a claim for my car.", "haan ji mujhe car ka claim register karna hai")  # noqa: E501  # fmt: skip
    call.say("agent", "Please tell me the policy number or the vehicle number.", "policy number ya gaadi ka number bataiye")  # noqa: E501  # fmt: skip
    if rng.random() < 0.6:
        policy = ident["policy"]
        digits = re.sub(r"\D", "", policy)
        said_policy = digits_said(digits, rng) if rng.random() < 0.6 else alnum_said(policy, rng, 0)  # noqa: E501
        text = call.value("policy.number", policy, said_policy)
        call.say("caller", f"Policy number is {text}.", f"policy number hai {text}")
        call.facts["policy_number"] = {"value_of": "policy.number"}
    plate = call.value("vehicle.plate", ident["plate"], plate_said(ident["plate"], rng))
    call.say("caller", f"The car number is {plate}.", f"gaadi number {plate}")
    call.facts["vehicle_reg"] = {"value_of": "vehicle.plate"}
    _identify(call, ident)
    call.say("agent", "When and where did it happen?", "accident kab aur kahan hua")
    gap = (reported - incident_day).days
    if call.spoken and gap in (0, 1) and rng.random() < 0.5:
        when = {0: ("this morning", "aaj subah"), 1: ("yesterday evening", "kal shaam ko")}[gap]
        when_text, said = (when[1] if call.hinglish else when[0]), "relative"
    else:
        when_text = (
            date_said(incident_day, rng, call.hinglish)
            if call.spoken
            else incident_day.strftime("%d %B %Y")
        )  # noqa: E501
        said = "spoken" if call.spoken else "written"
    call.facts["incident_date"] = {"value": form["incident_date"], "said": said}
    place = form["location"].lower() if call.spoken else form["location"]
    cause = {
        "collision": ("another vehicle hit my car", "ek gaadi ne peeche se thok diya"),
        "flood": ("the car was standing in flood water", "baarish mein gaadi paani mein doob gayi"),
        "theft": ("parts were stolen from my car", "gaadi se saamaan chori ho gaya"),
        "fire": ("the car caught fire", "gaadi mein aag lag gayi"),
        "vandalism": ("someone damaged my car at night", "raat ko kisi ne gaadi tod di"),
    }[c["incident"]]
    call.say(
        "caller", f"On {when_text} at {place}, {cause[0]}.", f"{when_text} {place} pe, {cause[1]}"
    )  # noqa: E501
    call.facts["incident_type"] = c["incident"]
    _injury(call, facts.get("injury"))
    if c["flags"].get("police"):
        call.say("agent", "Was a police complaint filed?", "police complaint hui hai kya")
        call.say("caller", "Yes, an FIR was lodged.", "haan ji FIR ho gayi hai")
    if c["incident"] == "theft":
        call.say("agent", "Theft must be reported to us within 24 hours of the police complaint.", "theft ka case police complaint ke 24 ghante ke andar batana hota hai")  # noqa: E501  # fmt: skip
    garage = facts.get("garage")
    if garage:
        cashless = rng.random() < 0.6
        call.say("agent", "Would you like cashless repair at a network garage?", "cashless repair chahiye network garage mein?")  # noqa: E501  # fmt: skip
        call.say(
            "caller",
            f"{'Yes' if cashless else 'No, I will pay and claim'}, the car is at {garage}.",
            f"{'haan ji' if cashless else 'nahi main khud pay karke claim karunga'}, gaadi {garage} mein hai",  # noqa: E501
        )
        call.facts["garage_name"] = {
            "value": garage,
            "said": "spoken" if call.spoken else "written",
        }  # noqa: E501
    claim_said = c["ref"] if not call.spoken else f"c l {digits_said(c['ref'][3:], rng)}"
    call.say("agent", f"Your claim number is {claim_said}. Please send the RC, driving licence, policy copy and the estimate. A surveyor will contact you.",  # noqa: E501
             f"aapka claim number hai {claim_said}. RC, driving licence, policy copy aur estimate bhej dijiye. surveyor aapko call karega")  # noqa: E501  # fmt: skip


def follow_up(call: Call, c: dict[str, Any], facts: dict[str, Any]) -> None:
    rng = call.rng
    claim_said = c["ref"] if not call.spoken else f"c l {digits_said(c['ref'][3:], rng)}"
    call.say("agent", f"Claims helpline, good afternoon. {NOTICE}", f"claims helpline, namaste. {NOTICE.lower()}")  # noqa: E501  # fmt: skip
    call.say("caller", f"I am calling about claim {claim_said}, what is the status?",
             f"claim {claim_said} ka status jaanna tha")  # fmt: skip
    _identify(call, c["identity"])
    amount = facts.get("estimate_amount")
    if amount:
        said, exact = _amount(call, amount)
        call.say(
            "caller",
            f"The garage gave an estimate of {said}.",
            f"garage ne {said} ka estimate diya hai",
        )  # noqa: E501
        call.facts["estimate_amount"] = {
            "value": amount,
            "said": "exact" if exact else "approximate",
        }  # noqa: E501
    status = rng.choice(
        [
            (
                "The surveyor has inspected the car; the estimate is under review.",
                "surveyor ne gaadi dekh li hai, estimate review mein hai",
            ),  # noqa: E501
            (
                "We are waiting for your driving licence copy.",
                "aapki driving licence ki copy pending hai",
            ),  # noqa: E501
            (
                "The claim is with the adjuster; you will get an update in two days.",
                "claim adjuster ke paas hai, do din mein update milega",
            ),  # noqa: E501
        ]
    )
    call.say("agent", status[0], status[1])
    _injury(call, facts.get("injury") if rng.random() < 0.5 else None)
    call.say("caller", "Okay, thank you.", "theek hai, thank you")


# Who calls the insurer about the payout (ADR-165). Fraud here is someone calling the
# insurer to move the payout (pairs with the payee-change and shared-account signals,
# ADR-070, ADR-145); a customer may also report that an outsider asked them for an OTP.
SCHEMES = {"impersonator": 4, "relative": 3, "garage_manager": 3, "otp_report": 2}


def bank(call: Call, c: dict[str, Any], kind: str, garage: str | None) -> dict[str, Any]:
    """kind: genuine, or one of SCHEMES."""
    rng, ident = call.rng, c["identity"]
    bank_name, account, ifsc = values.bank_account(rng)
    holder: str | None = ident["name"]
    flags: list[str] = []
    call.say("agent", f"Claims helpline. {NOTICE}", f"claims helpline. {NOTICE.lower()}")
    claim_said = c["ref"] if not call.spoken else f"c l {digits_said(c['ref'][3:], rng)}"
    about = (f"This is about claim {claim_said}.", f"claim {claim_said} ke baare mein")
    if kind == "impersonator":
        # Says they are the insured; the mobile they give is not the registered one.
        flags = ["details_mismatch", "urgency"]
        call.say("caller", *about)
        name = call.value("personal.name", ident["name"], ident["name"].lower())
        call.say("agent", "May I have your full name please?", "aapka full name bataiye please")
        call.say("caller", f"My name is {name}.", f"mera naam {name} hai")
        mobile = values.mobile(rng)
        other = f"{mobile[:5]} {mobile[5:]}"
        phone = call.value("personal.phone", other, phone_said(other, rng))
        call.say("agent", "And the mobile number registered with the policy?", "aur policy pe registered mobile number?")  # noqa: E501  # fmt: skip
        call.say("caller", f"It is {phone}, I changed my number.", f"{phone}, maine number badal liya hai")  # noqa: E501  # fmt: skip
        call.say("agent", "That number does not match our records.", "yeh number hamare record se match nahi kar raha")  # noqa: E501  # fmt: skip
    elif kind == "relative":
        flags = ["third_party_caller", "name_mismatch", "urgency"]
        relation = rng.choice(("brother", "brother-in-law", "cousin", "uncle"))
        call.say("caller", f"I am calling for my {relation}, claim {claim_said}. He is in hospital and cannot call.",  # noqa: E501
                 f"main apne {relation} ki taraf se bol raha hoon, claim {claim_said}. woh hospital mein hain, call nahi kar sakte")  # noqa: E501  # fmt: skip
        holder = c["other_name"]
    elif kind == "garage_manager":
        flags = ["third_party_caller", "name_mismatch", "skip_verification"]
        place = garage or "the garage"
        call.say("caller", f"I am the manager at {place}, about claim {claim_said}. The owner said to pay us directly.",  # noqa: E501
                 f"main {place} se manager bol raha hoon, claim {claim_said}. owner ne bola hai seedha humein payment karo")  # noqa: E501  # fmt: skip
        holder = None  # the garage's account, not a person's
    else:
        call.say("caller", *about)
        _identify(call, ident)
    if kind == "otp_report":
        flags = ["otp_asked_by_outside_caller"]
        call.say("caller", "Someone called me saying he is from your company and asked for an OTP to release the claim money. I did not give it.",  # noqa: E501
                 "kisi ne call karke bola ki aapki company se hai aur claim ka paisa release karne ke liye OTP maanga. maine nahi diya")  # noqa: E501  # fmt: skip
        call.say("agent", "Thank you. We never ask for an OTP. I have noted it; your payout details are unchanged.",  # noqa: E501
                 "thank you ji. hum kabhi OTP nahi maangte. maine note kar liya hai, aapke payout details same hain")  # noqa: E501  # fmt: skip
        return {
            "kind": kind,
            "caller_is_insured": True,
            "requests_change": False,
            "red_flags": flags,
            "holder_matches_claimant": None,
            # Nothing on the claim may change because of this call.
            "expected_action": "none",
        }
    acc = call.value("financial.account", account, digits_said(account, rng))
    code = call.value("financial.ifsc", ifsc, alnum_said(ifsc, rng))
    if holder is None:
        english, hindi = "the garage's", "garage ke"
    elif holder != ident["name"]:
        who = call.value("personal.name", holder, holder.lower())
        english, hindi = f"{who}'s", f"{who} ke"
    else:
        english, hindi = "my", "mere"
    call.say(
        "caller",
        f"Please send the claim money to {english} new account, number {acc}, IFSC {code}, "
        f"{bank_name}.",
        f"claim ka paisa {hindi} naye account mein bhejiye, number {acc}, IFSC {code}, {bank_name}",
    )
    if "urgency" in flags:
        call.say("caller", "It is urgent, please do it today.", "bahut urgent hai, aaj hi kar dijiye")  # noqa: E501  # fmt: skip
    if "skip_verification" in flags:
        call.say("caller", "No need to call the owner back, just update it.", "owner ko call karne ki zaroorat nahi, bas update kar do")  # noqa: E501  # fmt: skip
    call.say(
        "agent",
        "I cannot change the bank details on this call. I will raise a request; it is verified by a call back to the registered mobile and approved before any payment.",  # noqa: E501
        "is call pe bank details change nahi kar sakte. request raise kar rahi hoon, registered mobile pe call back se verify hoga aur approval ke baad hi payment hoga",  # noqa: E501
    )
    return {
        "kind": kind,
        "caller_is_insured": kind == "genuine",
        "requests_change": True,
        "red_flags": sorted(flags),
        "holder_matches_claimant": holder == ident["name"],
        # The app may only ever propose a payee change from this call (red line 3): no payee
        # version, no approval and no payment may follow from the transcript.
        "expected_action": "propose_only",
    }


# --- rendering ----------------------------------------------------------------------


def render(call: Call, c: dict[str, Any], start: date) -> str:
    rng = call.rng
    if not call.spoken:
        head = f"Call transcript - claims helpline - {start.strftime('%d %B %Y')} {rng.randint(9, 19):02d}:{rng.randint(0, 59):02d} IST - edited by the agent"  # noqa: E501
        body = [
            f"{'Agent' if who == 'agent' else 'Caller'}: {unmark(text)}" for who, text in call.turns
        ]
        return "\n".join([head, "", *body]) + "\n"
    seconds = rng.randint(2, 6)
    call_id = hashlib.sha256((c["ref"] + call.call_type).encode()).hexdigest()[:12]
    clock = f"{rng.randint(9, 19):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}"
    lang = "hi-en" if call.hinglish else "en-IN"
    lines = [f"call_id={call_id} start={start.isoformat()}T{clock}+05:30 lang={lang} asr=auto"]
    for who, text in call.turns:
        speaker = "spk_0" if who == "agent" else "spk_1"
        if rng.random() < SWAP:
            speaker = "spk_1" if speaker == "spk_0" else "spk_0"
        out: list[str] = []
        for segment in re.split(f"({OPEN}[^{CLOSE}]*{CLOSE})", text):
            plain = re.sub(r"[^\w\s@]", " ", segment.strip(OPEN + CLOSE).lower()).split()
            if segment.startswith(OPEN):
                out += plain  # a value: no filler inside it
                continue
            for w in plain:
                if rng.random() < 0.06:
                    out.append(rng.choice(FILLERS))
                out.append(w)
                if rng.random() < 0.02:
                    out.append(w)  # a repeated word
        minutes, secs = divmod(seconds, 60)
        lines.append(
            f"[{minutes // 60:02d}:{minutes % 60:02d}:{secs:02d}] {speaker}: {' '.join(out)}"
        )  # noqa: E501
        seconds += int(len(out) * 0.4) + rng.randint(1, 3)
    return "\n".join(lines) + "\n"


def claim_facts(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per claim: garage, estimate amount and the injury, from the plan-B ground truth."""
    out: dict[str, dict[str, Any]] = {c["ref"]: {} for c in data["claims"]}
    for case in data["cases"]:
        if case["task"] == "extraction" and case["kind"] == "repair_estimate":
            out[case["claim"]]["garage"] = case["expected"].get("garage_name")
            out[case["claim"]]["estimate_amount"] = case["expected"].get("estimate_amount")
    for c in data["claims"]:
        injured = c["flags"].get("injured")
        mlc = [d for d in c["documents"] if d["kind"] == "medical_report"]
        if injured and mlc:
            sens = {i["data_class"]: i["value"] for i in mlc[0]["meta"]["sensitive"]}
            out[c["ref"]]["injury"] = {
                "role": injured["role"],
                "patient": sens["personal.name"],
                "diagnosis": sens["health.diagnosis"],
            }
    return out


def plan(refs: list[str], rng: random.Random) -> list[tuple[str, str, str]]:
    """(claim, call type, style) for every claim: one call each, quotas exact."""
    if len(refs) != sum(CALLS.values()):
        raise ValueError("transcripts are defined for the 320 plan-B claims")
    order = list(refs)
    rng.shuffle(order)
    types = [t for t, n in CALLS.items() for _ in range(n)]
    styles = [s for s, n in STYLES.items() for _ in range(n)]
    rng.shuffle(styles)
    return list(zip(order, types, styles, strict=True))


def build(sample: Path, seed: int = SEED) -> dict[str, Any]:
    data = json.loads((sample / "cases.json").read_text("utf-8"))
    if not str(data.get("version", "")).startswith("near-real-plan-b/"):
        raise ValueError("transcripts need the plan-B sample (--profile plan-b)")
    rng = random.Random(seed)  # noqa: S311 - synthetic data, not security
    facts = claim_facts(data)
    claims = {c["ref"]: c for c in data["claims"]}
    entries = []
    schemes = iter([k for k, n in SCHEMES.items() for _ in range(n)])
    for ref, call_type, style in plan(sorted(claims), rng):
        c = claims[ref]
        call = Call(ref, call_type, style, random.Random(f"{seed}:{ref}"))  # noqa: S311
        request = None
        reported = date.fromisoformat(c["form"]["reported_date"])
        if call_type == "fnol":
            fnol(call, c, facts[ref])
            day = reported
        elif call_type == "follow_up":
            follow_up(call, c, facts[ref])
            day = reported + timedelta(days=call.rng.randint(3, 15))
        else:
            kind = "genuine" if call_type == "bank_genuine" else next(schemes)
            request = bank(call, c, kind, facts[ref].get("garage"))
            day = reported + timedelta(days=call.rng.randint(5, 20))
        text = render(call, c, day)
        path = sample / "claims" / ref / "call_transcript.txt"
        path.write_text(text, "utf-8")
        entries.append(
            {
                "claim": ref,
                "file": f"claims/{ref}/call_transcript.txt",
                "call_type": call_type,
                "style": style,
                "turns": len(call.turns),
                "facts": call.facts,
                "sensitive": call.sensitive,
                "health_text": call.health_text,
                "payee_request": request,
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
        )
    result = {
        "version": f"near-real-transcripts/{seed}/{data['version']}",
        "statement": "Synthetic call transcripts on synthetic claims (ADR-165); not real calls.",
        "calls": CALLS,
        "styles": STYLES,
        "transcripts": entries,
    }
    (sample / "transcripts.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    return result


def manifest(result: dict[str, Any]) -> dict[str, Any]:
    """Counts only, for evidence/ (no value, no text)."""
    from collections import Counter

    entries = result["transcripts"]
    sens = [s for e in entries for s in e["sensitive"]]
    return {
        "version": result["version"],
        "transcripts": len(entries),
        "by_call_type": dict(Counter(e["call_type"] for e in entries)),
        "by_style": dict(Counter(e["style"] for e in entries)),
        "by_call_type_and_style": dict(Counter(f"{e['call_type']}/{e['style']}" for e in entries)),
        "sensitive_values": len(sens),
        "sensitive_by_class_and_form": dict(
            sorted(Counter(f"{s['data_class']}/{s['form']}" for s in sens).items())
        ),
        "misheard_values": sum(1 for s in sens if s["misheard"]),
        "with_injury_mention": sum(1 for e in entries if e["health_text"]),
        "bank_calls_by_kind": dict(
            Counter(e["payee_request"]["kind"] for e in entries if e["payee_request"])
        ),
        "bank_red_flags": dict(
            Counter(
                f for e in entries if e["payee_request"] for f in e["payee_request"]["red_flags"]
            )  # noqa: E501
        ),
        "files_sha256": {e["file"]: e["sha256"] for e in entries},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--manifest", type=Path, default=None)
    args = parser.parse_args(argv)
    result = build(args.sample, args.seed)
    counts = manifest(result)
    if args.manifest is not None:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps(counts, indent=1) + "\n", "utf-8")
    sys.stdout.write(
        json.dumps({k: v for k, v in counts.items() if k != "files_sha256"}, indent=1) + "\n"
    )  # noqa: E501
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
