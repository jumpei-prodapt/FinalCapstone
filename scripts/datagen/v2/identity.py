"""Synthetic Indian identities: names, phones, addresses, licences, plates, VINs, banks.

Every value is made up from the lists below and a seeded random generator. The canary values
of eval/canaries.json are used verbatim where a scenario needs a shared or known identifier
(the claimant behind the payee-change and shared-account claims), so a leak of those is
found by the existing canary scans; every other value is listed in labels/known_values.json
so a volume run can be scanned for it too.
"""

from __future__ import annotations

import random
import string
from dataclasses import asdict, dataclass

FIRST_MALE = (
    "Aarav Arjun Vikram Karthik Rahul Suresh Ramesh Ganesh Prakash Senthil Murugan Arun "
    "Vijay Manoj Rajesh Sanjay Anil Deepak Harish Naveen Pradeep Venkat Srinivas Mohan "
    "Imran Faisal Joseph Thomas Gurpreet Harpreet Abhishek Rohit Siddharth Ashwin Balaji"
).split()
FIRST_FEMALE = (
    "Priya Lakshmi Divya Kavya Meena Anitha Revathi Deepa Sangeetha Swathi Pooja Neha "
    "Anjali Shruti Aishwarya Nandini Gayathri Bhavana Keerthana Sowmya Fatima Ayesha Mary "
    "Simran Harleen Ritu Sneha Pallavi Radhika Vidya Shalini Janani Sunita Rekha Usha"
).split()
SURNAMES = (
    "Iyer Iyengar Krishnan Subramanian Natarajan Raman Pillai Nair Menon Reddy Rao Naidu "
    "Sharma Verma Gupta Agarwal Patel Shah Desai Joshi Kulkarni Deshpande Banerjee "
    "Chatterjee Mukherjee Das Bose Singh Gill Sandhu Khan Qureshi Fernandes DSouza Thomas "
    "Varghese Chandran Shetty Hegde Gowda Murthy Sundaram Balasubramanian Venkatesan"
).split()

# (city, state, RTO prefix, PIN prefix, localities)
URBAN = (
    ("Chennai", "Tamil Nadu", "TN 09", "600", ("Adyar", "Velachery", "Guindy", "T Nagar")),
    ("Bengaluru", "Karnataka", "KA 05", "560", ("Jayanagar", "Indiranagar", "Whitefield")),
    ("Mumbai", "Maharashtra", "MH 02", "400", ("Andheri", "Bandra", "Dadar", "Powai")),
    ("Pune", "Maharashtra", "MH 12", "411", ("Kothrud", "Hadapsar", "Baner")),
    ("Hyderabad", "Telangana", "TS 09", "500", ("Madhapur", "Kukatpally", "Begumpet")),
    ("Delhi", "Delhi", "DL 3C", "110", ("Saket", "Dwarka", "Rohini", "Karol Bagh")),
    ("Kolkata", "West Bengal", "WB 06", "700", ("Salt Lake", "Behala", "Tollygunge")),
    ("Ahmedabad", "Gujarat", "GJ 01", "380", ("Navrangpura", "Satellite", "Maninagar")),
    ("Kochi", "Kerala", "KL 07", "682", ("Edappally", "Kakkanad", "Vyttila")),
    ("Coimbatore", "Tamil Nadu", "TN 37", "641", ("RS Puram", "Gandhipuram", "Peelamedu")),
)
RURAL = (
    ("Kanchipuram district", "Tamil Nadu", "TN 21", "631", ("Walajabad", "Uthiramerur")),
    ("Mandya district", "Karnataka", "KA 11", "571", ("Maddur", "Malavalli")),
    ("Nashik district", "Maharashtra", "MH 15", "422", ("Sinnar", "Niphad")),
    ("Guntur district", "Andhra Pradesh", "AP 07", "522", ("Tenali", "Mangalagiri")),
    ("Ludhiana district", "Punjab", "PB 10", "141", ("Khanna", "Samrala")),
    ("Thrissur district", "Kerala", "KL 08", "680", ("Chalakudy", "Kodungallur")),
)
STREETS = ("Main Road", "Cross Street", "Nagar 2nd Street", "Temple Street", "Lake View Road")
# (bank name, IFSC prefix): real bank codes, made-up branch codes and accounts.
BANKS = (
    ("HDFC Bank", "HDFC0"),
    ("ICICI Bank", "ICIC0"),
    ("State Bank of India", "SBIN0"),
    ("Axis Bank", "UTIB0"),
    ("Kotak Mahindra Bank", "KKBK0"),
    ("Punjab National Bank", "PUNB0"),
    ("Indian Bank", "IDIB0"),
)


@dataclass(frozen=True)
class Person:
    name: str
    phone: str
    email: str
    address: str
    licence: str
    pan: str
    city: str
    state: str


@dataclass(frozen=True)
class Vehicle:
    plate: str
    vin: str
    engine: str


@dataclass(frozen=True)
class Account:
    holder: str
    bank: str
    account_number: str
    ifsc: str


def place(rng: random.Random, area: str) -> tuple[str, str, str, str, str]:
    """(locality, city or district, state, RTO prefix, PIN prefix) for Urban or Rural."""
    city, state, rto, pin, localities = rng.choice(RURAL if area == "Rural" else URBAN)
    return rng.choice(localities), city, state, rto, pin


def person(rng: random.Random, sex: str, area: str, birth_year: int) -> Person:
    first = rng.choice(FIRST_FEMALE if sex.lower().startswith("f") else FIRST_MALE)
    last = rng.choice(SURNAMES)
    locality, city, state, rto, pin = place(rng, area)
    digits = "".join(rng.choices(string.digits, k=9))
    return Person(
        name=f"{first} {last}",
        phone=f"+91 9{digits[:4]} {digits[4:]}",
        email=f"{first.lower()}.{last.lower()}{rng.randint(10, 99)}@example.in",
        address=(
            f"{rng.randint(1, 240)} {rng.choice(STREETS)}, {locality}, {city} "
            f"{pin}{rng.randint(0, 99):03d}"
        ),
        licence=f"{rto.replace(' ', '')}{birth_year + 19}{rng.randint(0, 9999999):07d}",
        pan=(
            "".join(rng.choices(string.ascii_uppercase, k=3))
            + "P"
            + last[0].upper()
            + f"{rng.randint(0, 9999):04d}"
            + rng.choice(string.ascii_uppercase)
        ),
        city=city,
        state=state,
    )


def vehicle(rng: random.Random, rto: str) -> Vehicle:
    series = "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ", k=2))
    vin_tail = "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ0123456789", k=14))
    return Vehicle(
        plate=f"{rto} {series} {rng.randint(1, 9999):04d}",
        vin=f"MA{rng.choice('13ABCDKLMNPZ')}{vin_tail}",
        engine=f"{rng.choice(('K12M', 'G4FA', 'D4FB', 'B12D', 'L15Z'))}"
        f"{rng.randint(100000, 999999)}",
    )


def account(rng: random.Random, holder: str) -> Account:
    bank, prefix = rng.choice(BANKS)
    return Account(
        holder=holder,
        bank=bank,
        # 11 to 14 digits, never a leading zero (PayeeIn needs at least nine digits).
        account_number=str(rng.randint(1, 9))
        + "".join(rng.choices(string.digits, k=rng.choice((10, 11, 13)))),
        ifsc=prefix + "".join(rng.choices(string.ascii_uppercase + string.digits, k=6)),
    )


def canary_person(c: dict[str, list[str]]) -> Person:
    return Person(
        name=c["personal.name"][0],
        phone=c["personal.phone"][0],
        email=c["personal.email"][0],
        address=c["personal.address"][0],
        licence=c["personal.licence"][0],
        pan=c["personal.pan"][0],
        city="Chennai",
        state="Tamil Nadu",
    )


def canary_vehicle(c: dict[str, list[str]]) -> Vehicle:
    return Vehicle(c["vehicle.plate"][0], c["vehicle.vin"][0], c["vehicle.engine"][0])


def canary_account(c: dict[str, list[str]], nth: int) -> Account:
    return Account(
        holder=c["personal.name"][0],
        bank="HDFC Bank" if nth == 0 else "ICICI Bank",
        account_number=c["financial.account"][nth],
        ifsc=c["financial.ifsc"][nth],
    )


def sensitive_values(*items: Person | Vehicle | Account) -> list[str]:
    """The values a leak scan looks for (names, contact, identifiers, accounts)."""
    skip = {"city", "state", "bank", "holder"}
    return [str(v) for item in items for k, v in asdict(item).items() if k not in skip]
