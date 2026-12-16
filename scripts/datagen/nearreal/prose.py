"""Varied wording for emails and incident descriptions (W162).

A small grammar, not a model: each message is put together from interchangeable parts
(greeting, how the incident is told, what was damaged, what is asked, sign-off), written
in several registers people use with an Indian insurer: formal letter English, plain
Indian English, terse phone typing without capitals, and a little Hinglish. Messages may
quote an earlier reply, be forwarded by a relative or the garage, or put details in a
"details below" block. The parts carry placeholders ({name}, {plate}, ...) that the
caller fills locally; no model is asked for wording (ADR-135 option B), so no value or
prompt leaves the machine to make data.
"""

from __future__ import annotations

import random

GREETINGS = (
    "Dear Sir/Madam,",
    "Respected Sir,",
    "Dear Claims Team,",
    "Hello,",
    "Hi team,",
    "Sir,",
    "Good morning,",
    "To the Claims Manager,",
    "hi",
    "Namaste,",
)
OPENERS = {
    "collision": (
        "I am writing to inform you that my car {plate} met with an accident on {date} near "
        "{place}.",
        "This is to intimate an accident to my vehicle {plate} which happened on {date} at "
        "{place}.",
        "my car got hit on {date} at {place}, number {plate}",
        "On {date} evening another vehicle rammed into my car ({plate}) at {place}.",
        "Kindly register a claim. My vehicle {plate} was involved in a collision on {date} at "
        "{place}.",
        "Accident hua tha on {date} near {place}, my car {plate} is damaged.",
        "While reversing out of the parking at {place} on {date}, a lorry hit the {zone} of "
        "my car {plate}.",
        "A two-wheeler came from the wrong side and hit my car {plate} on {date} at {place}.",
    ),
    "flood": (
        "Due to heavy rains on {date} my car {plate} was submerged in water at {place}.",
        "water entered my car during the flooding at {place} on {date}. car no {plate}. it is "
        "not starting",
        "I wish to report flood damage to my vehicle {plate}. On {date} the basement parking "
        "at {place} was flooded.",
        "My vehicle {plate} was parked at {place}; on {date} the water level rose up to the "
        "dashboard.",
        "Car {plate} stalled in a waterlogged underpass at {place} on {date}; I tried to "
        "restart it once.",
    ),
    "theft": (
        "I regret to inform you that parts of my car {plate} were stolen on the night of "
        "{date} at {place}.",
        "Someone broke into my car {plate} parked at {place} on {date} and took the wheels "
        "and the music system.",
        "This is to report a theft from my vehicle {plate} on {date} at {place}. FIR has been "
        "lodged.",
        "car {plate} parked outside house at {place}, on {date} morning found battery and "
        "stereo missing",
    ),
    "fire": (
        "My car {plate} caught fire on {date} at {place} due to a short circuit under the bonnet.",
        "On {date} smoke started coming from the engine of my car {plate} at {place} and it "
        "caught fire.",
        "I am reporting fire damage to vehicle {plate}; the fire started in the engine bay on "
        "{date} near {place}.",
    ),
    "vandalism": (
        "During the protest at {place} on {date}, some people damaged my car {plate}.",
        "Unknown persons smashed the windscreen of my car {plate} parked at {place} on the "
        "night of {date}.",
        "My car {plate} was vandalised at {place} on {date}; the glass is broken and the body "
        "is scratched.",
    ),
}
DAMAGE = {
    "collision": (
        "The {zone} is badly damaged.",
        "Damage to {zone}, lamp also broken.",
        "{zone} dented and paint gone.",
        "The garage says the {zone} has to be replaced.",
    ),
    "flood": (
        "The engine is not starting and the interior is wet.",
        "Seats and carpets are soaked, there is mud inside.",
        "Mechanic says water went into the engine.",
        "Only the interior got wet, engine is fine.",
    ),
    "theft": (
        "All four alloy wheels and the infotainment unit are missing.",
        "The battery and music system were taken.",
        "The door lock is broken and the stereo is gone.",
    ),
    "fire": (
        "The bonnet and the wiring are burnt.",
        "The front portion is burnt, headlamp melted.",
    ),
    "vandalism": (
        "The windscreen and one door glass are broken.",
        "Scratches all over the body and mirror broken.",
    ),
}
ASKS = (
    "Please register my claim and arrange a surveyor at the earliest.",
    "Kindly advise the next steps.",
    "pls do the needful",
    "Request you to process the claim quickly.",
    "The car is at {garage}. The estimate is attached.",
    "Please let me know which documents are needed.",
    "Kindly do the needful at the earliest.",
    "Waiting for your reply.",
)
DETAILS_BLOCK = (
    "Details below:\nPolicy no: {policy}\nVehicle no: {plate}\nChassis no: {vin}\nContact: {phone}",
    "Policy {policy}, regn {plate}. You can call me on {phone}.",
    "policy number {policy}\nmobile {phone}",
    "Policy No. - {policy}\nRegn. No. - {plate}\nMobile - {phone}\nEmail - {email}",
)
SIGNOFFS = (
    "Regards,\n{name}",
    "Thanks & regards\n{name}\n{phone}",
    "Yours faithfully,\n{name}\n{address}",
    "thanks\n{name}",
    "Warm regards,\n{name}\nMob: {phone}",
    "-- \n{name}\nSent from my phone",
)
FORWARDERS = (
    "Sending on behalf of my father. Please see below.",
    "Fwd from the workshop: the customer's message is below.",
    "Forwarding my husband's mail, he is travelling.",
)
REPLY_QUOTES = (
    "> We acknowledge your intimation. Kindly share the estimate and photographs.\n> Claims Desk",
    "> Dear customer, your request is registered. Please send the FIR copy.\n> Regards, "
    "Claims Team",
)
SUBJECTS = {
    "collision": (
        "Accident claim - {plate}",
        "Claim intimation",
        "accident",
        "Regarding accident of my car",
        "Re: claim for {plate}",
        "URGENT: car accident on {date}",
    ),
    "flood": ("Flood damage claim", "car submerged - {plate}", "Rain damage", "Fwd: flood claim"),
    "theft": ("Theft of parts - {plate}", "Theft claim", "FIR copy and claim"),
    "fire": ("Fire damage - {plate}", "Car fire claim"),
    "vandalism": ("Vandalism damage", "Car damaged in protest - {plate}"),
}
ZONES = {
    "front": "front bumper and bonnet",
    "rear": "rear bumper and boot",
    "side": "left side doors",
}


def _style(text: str, register: str) -> str:
    if register == "terse":
        return text.lower().replace(", ", " ").rstrip(".")
    return text


def email(incident: str, rng: random.Random) -> tuple[str, str, dict[str, str]]:
    """(subject template, body template, how it was built). Placeholders stay unfilled."""
    register = rng.choice(("formal", "plain", "plain", "terse", "hinglish"))
    parts = []
    shape = rng.choice(("plain", "plain", "plain", "forwarded", "reply"))
    if shape == "forwarded":
        parts.append(rng.choice(FORWARDERS))
        parts.append("---------- Forwarded message ---------")
    greeting = rng.choice(GREETINGS)
    parts.append(greeting if register != "terse" else greeting.lower())
    opener = rng.choice(OPENERS[incident])
    parts.append(_style(opener, register))
    parts.append(_style(rng.choice(DAMAGE[incident]), register))
    if register == "hinglish":
        parts.append(
            rng.choice(
                (
                    "Bahut nuksaan hua hai.",
                    "Jaldi help kijiye please.",
                    "Garage wale estimate de diye hain.",
                )
            )
        )
    parts.append(rng.choice(ASKS))
    if rng.random() < 0.8:
        parts.append(rng.choice(DETAILS_BLOCK))
    parts.append(rng.choice(SIGNOFFS))
    if shape == "reply":
        parts.append("\nOn {earlier}, Claims Desk wrote:\n" + rng.choice(REPLY_QUOTES))
    separator = "\n" if register == "terse" else "\n\n"
    body = separator.join(parts) + "\n"
    subject = rng.choice(SUBJECTS[incident])
    return subject, body, {"register": register, "shape": shape}


def description(incident: str, rng: random.Random) -> str:
    """The claim form's description: one or two of the same parts."""
    opener = rng.choice(OPENERS[incident])
    return f"{opener} {rng.choice(DAMAGE[incident])}"


def fill(template: str, values: dict[str, str]) -> str:
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", value)
    return out
