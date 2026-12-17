"""Garage estimates and invoices with line items per peril (W146).

Items come from the peril's own list in MARKET_RATES (written to the output as
reference/market_rates.json): a flood estimate lists engine and wiring work, a theft
estimate replaced wheels and locks, not a rear bumper. Each line is written the way
workshops write them: abbreviations and misspellings ("bumpar", "assy", "R/H"), mixed
units (Nos, set, litres, hours at an hourly rate, lump sum) and amounts in Indian digit
grouping, with or without "Rs", "/-" or decimals. The canonical item name is kept as
ground truth for each line, so the rate match can be measured against the written one.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

# Rupees per item for a mid-size car (synthetic; collision zones as generator v2).
MARKET_RATES: dict[str, dict[str, int]] = {
    "collision_front": {
        "front bumper assembly": 42000,
        "bonnet repair and paint": 65000,
        "headlamp unit": 28000,
        "radiator support panel": 22000,
        "radiator assembly": 18500,
        "front windscreen glass": 16000,
    },
    "collision_rear": {
        "rear bumper assembly": 48000,
        "boot lid repair and paint": 72000,
        "tail lamp unit": 24000,
        "rear windscreen glass": 14500,
    },
    "collision_side": {
        "door panel repair and paint": 38000,
        "outside rear view mirror unit": 9000,
        "quarter panel repair and paint": 45000,
        "side skirt": 12000,
        "door glass": 7500,
    },
    "flood": {
        "engine hydrostatic lock repair": 85000,
        "engine oil and filter change": 6500,
        "wiring harness replacement": 40000,
        "engine control unit replacement": 52000,
        "interior cleaning and upholstery": 30000,
        "floor carpet replacement": 11000,
        "battery replacement": 9500,
        "starter motor overhaul": 8500,
    },
    "flood_interior": {
        "interior cleaning and upholstery": 30000,
        "floor carpet replacement": 11000,
        "seat drying and sanitising": 6000,
        "battery replacement": 9500,
    },
    "fire": {
        "wiring harness replacement": 40000,
        "bonnet repair and paint": 65000,
        "engine bay insulation pad": 7000,
        "battery replacement": 9500,
        "headlamp unit": 28000,
        "front bumper assembly": 42000,
    },
    "theft": {
        "alloy wheel with tyre": 24000,
        "infotainment unit": 32000,
        "lock set with ignition switch": 15500,
        "door lock repair": 4500,
        "battery replacement": 9500,
        "outside rear view mirror unit": 9000,
    },
    "vandalism": {
        "front windscreen glass": 16000,
        "door glass": 7500,
        "full body repaint": 58000,
        "outside rear view mirror unit": 9000,
        "wiper set": 2200,
    },
}
LABOUR_RATE = 850  # rupees an hour (synthetic)

# Workshop spellings: one canonical word -> ways it is written on estimates.
SPELLINGS = {
    "bumper": ("bumpar", "bumpr", "bmpr", "BUMPER"),
    "assembly": ("assy", "assy.", "asmbly", "assembely"),
    "bonnet": ("bonet", "bonnett", "hood"),
    "headlamp": ("head lamp", "hedlamp", "H/lamp", "head light"),
    "tail": ("tale", "T/"),
    "windscreen": ("wind screen", "windshield", "W/S"),
    "repair": ("repr", "rep.", "R/R", "repairing"),
    "paint": ("pnt", "painting", "denting & painting"),
    "replacement": ("replacemnt", "repl.", "change"),
    "mirror": ("mirrer", "ORVM"),
    "harness": ("harnes", "harnass"),
    "upholstery": ("upolstery", "uphol."),
    "radiator": ("radiater", "rad."),
    "door": ("dr", "DOOR"),
    "glass": ("glas", "glass (toughened)"),
    "engine": ("engn", "eng."),
    "battery": ("batery", "battary"),
    "wheel": ("wheal", "rim"),
}
# GST as Indian garages bill it: parts and labour on separate rates (ADR-161).
PARTS_GST_RATE = 0.28
LABOUR_GST_RATE = 0.18
SIDES = ("R/H", "L/H", "RH", "LH", "Right", "Left")


@dataclass(frozen=True)
class Line:
    item: str  # canonical name (ground truth)
    written: str  # as on the estimate
    quantity: str  # as written, with its unit
    amount: int  # rupees for the line


@dataclass(frozen=True)
class Estimate:
    peril_list: str
    lines: tuple[Line, ...]
    labour_hours: float
    labour_amount: int
    subtotal: int
    gst: int  # parts_gst + labour_gst
    total: int
    parts_gst: int = 0  # parts at 28% (GST Council circular 217/11/2024; ADR-161)
    labour_gst: int = 0  # labour (a service) at 18%


def misspell(item: str, rng: random.Random, rate: float) -> str:
    words = item.split()
    out = []
    for word in words:
        key = word.lower()
        if key in SPELLINGS and rng.random() < rate:
            out.append(rng.choice(SPELLINGS[key]))
        else:
            out.append(word)
    text = " ".join(out)
    if rng.random() < rate * 0.5:
        text = f"{rng.choice(SIDES)} {text}"
    roll = rng.random()
    if roll < 0.25:
        return text.upper()
    if roll < 0.4:
        return text.title()
    return text


def quantity(item: str, rng: random.Random) -> tuple[str, int]:
    """(written quantity, multiplier of the unit rate)."""
    if "wheel" in item:
        n = rng.choice((1, 2, 4))
        return rng.choice((f"{n} Nos", f"{n} nos.", f"{n} pcs")), n
    if "oil" in item:
        return rng.choice(("4 Ltr", "3.5 ltrs", "1 set")), 1
    if "wiper" in item or "lock set" in item:
        return rng.choice(("1 set", "1 Set", "1 SET")), 1
    if "paint" in item or "repaint" in item:
        return rng.choice(("1 Lot", "L/S", "lumpsum", "1 job")), 1
    return rng.choice(("1 No.", "1 Nos", "1", "01", "1 pc")), 1


def rupees(amount: int, rng: random.Random) -> str:
    """An amount the ways estimates print it: Indian grouping, Rs, /-, decimals."""
    grouped = indian_grouping(amount)
    style = rng.randrange(6)
    return (
        f"Rs {grouped}",
        f"Rs.{amount}/-",
        f"{grouped}.00",
        f"INR {grouped}",
        f"{amount}",
        f"Rs. {grouped}/-",
    )[style]


def indian_grouping(amount: int) -> str:
    text = str(amount)
    if len(text) <= 3:
        return text
    head, tail = text[:-3], text[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *pairs, tail]) if head else ",".join([*pairs, tail])


def draw(
    peril_list: str, rng: random.Random, factor: float = 1.0, misspell_rate: float = 0.45
) -> Estimate:
    """Two to five items of the peril's list, at the market rate x factor x noise."""
    table = MARKET_RATES[peril_list]
    names = rng.sample(sorted(table), k=min(len(table), rng.randint(2, 5)))
    lines = []
    for item in names:
        written_qty, multiplier = quantity(item, rng)
        amount = round(table[item] * multiplier * factor * rng.uniform(0.85, 1.15) / 10) * 10
        lines.append(Line(item, misspell(item, rng, misspell_rate), written_qty, amount))
    hours = rng.choice((4, 6, 8, 10.5, 12, 16))
    labour = round(hours * LABOUR_RATE)
    parts = sum(line.amount for line in lines)
    subtotal = parts + labour
    parts_gst = round(parts * PARTS_GST_RATE)
    labour_gst = round(labour * LABOUR_GST_RATE)
    gst = parts_gst + labour_gst
    return Estimate(
        peril_list,
        tuple(lines),
        hours,
        labour,
        subtotal,
        gst,
        subtotal + gst,
        parts_gst,
        labour_gst,
    )


def labour_line(estimate: Estimate, rng: random.Random) -> tuple[str, str]:
    """(description, quantity) of the labour line."""
    description = rng.choice(("Labour charges", "LABOUR", "Labor & consumables", "Lbr chgs"))
    hours = f"{estimate.labour_hours:g}"
    return description, rng.choice((f"{hours} hrs @ {LABOUR_RATE}/hr", f"{hours} hrs", "L/S"))
