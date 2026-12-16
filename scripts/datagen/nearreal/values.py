"""Realistic-looking synthetic personal values (W148), never real people.

Every value is drawn from the lists below with a seeded generator: a first name, a surname
and a locality put together at random, random digits in the published shape of each
identifier. Any resemblance to a real person, phone or account is chance; no value is
looked up anywhere. Email domains are reserved example domains (RFC 2606), so no mail
address can be a real mailbox.

The formats follow how these values are written in India, not the recognisers' rules:
the shapes were written from the published formats (CMVR plates and BH series, ISO 3779
VINs with Indian manufacturer codes, RBI IFSC, Income Tax PAN, UIDAI Aadhaar with its
Verhoeff check digit, Sarathi licence numbers) and from how people type them (spacing,
case, punctuation, missing zero padding). `written(value, rng)` gives one way of writing
a canonical value.

Bulk values are written under the git-ignored data/ only; the repository commits shapes
and counts, never these values (ADR-135).
"""

from __future__ import annotations

import random
import string
from dataclasses import asdict, dataclass

# --- names ---

FIRST = {
    "tamil": (
        "Karthik Senthil Murugan Arun Prakash Saravanan Vignesh Dinesh Bala Kumaravel "
        "Lakshmi Revathi Kavitha Meenakshi Janani Deepa Sangeetha Priya Nithya Abirami"
    ),
    "telugu": (
        "Venkata Srinivas Ravi Teja Naga Sai Chaitanya Mahesh Suresh Ramana "
        "Sravani Lavanya Padmaja Sirisha Haritha Swapna Madhavi Anusha"
    ),
    "kannada": "Manjunath Prasanna Girish Raghavendra Shivakumar Pavithra Shwetha Rashmi Kavya",
    "malayali": "Anoop Jithin Sreejith Biju Rajesh Anju Remya Sreelakshmi Divya Aswathy",
    "hindi": (
        "Rahul Amit Sanjay Rakesh Vikas Abhishek Rohit Ankit Saurabh Pankaj Neha Pooja "
        "Anjali Sunita Ritu Kiran Shalini Preeti Sneha Kavita"
    ),
    "marathi": "Sachin Mahesh Nilesh Prashant Tushar Swapnil Ashwini Snehal Manasi Prajakta",
    "bengali": "Arnab Sourav Debasish Subhajit Partha Ananya Moumita Sudeshna Rituparna",
    "gujarati": "Hardik Chirag Jignesh Ketan Nirav Hetal Komal Bhavna Dhara Krupa",
    "punjabi": "Gurpreet Harpreet Manpreet Jaspreet Navdeep Simranjit Amandeep Harleen",
    "muslim": "Mohammed Imran Faisal Irfan Salman Arshad Ayesha Fathima Shabana Zainab Nazia",
    "christian": "Joseph Thomas George Mathew Antony Jose Mary Ancy Jincy Rosamma",
}
SURNAMES = {
    "tamil": "Krishnan Subramanian Natarajan Raman Sundaram Venkatesan Pandian Rajendran",
    "telugu": "Reddy Rao Naidu Chowdary Varma Murthy Prasad Raju",
    "kannada": "Gowda Shetty Hegde Kulkarni Bhat Rao Patil",
    "malayali": "Nair Menon Pillai Kurup Panicker Varghese Nambiar",
    "hindi": "Sharma Verma Gupta Agarwal Mishra Tiwari Yadav Srivastava Chauhan Pandey",
    "marathi": "Deshpande Joshi Patil Kulkarni Pawar Jadhav Shinde Gaikwad",
    "bengali": "Banerjee Chatterjee Mukherjee Das Bose Ghosh Sen Bhattacharya Dutta",
    "gujarati": "Patel Shah Desai Mehta Parikh Trivedi Joshi",
    "punjabi": "Singh Gill Sandhu Dhillon Sidhu Grewal Brar Kaur",
    "muslim": "Khan Qureshi Shaikh Ansari Siddiqui Pathan Syed Rahman",
    "christian": "Thomas Varghese Fernandes DSouza Pereira Kurian Joseph",
}
HONORIFICS = ("Mr.", "Mrs.", "Ms.", "Shri", "Smt.", "Dr.", "Mr", "Kum.")
# Tamil and Telugu names are often written as an initial (father's or village name) and a
# given name; Tamil names sometimes as one given name only.
INITIAL_STYLES = ("tamil", "telugu", "kannada")

# --- places: (city, state, RTO codes, PIN prefix, STD code, localities) ---

PLACES = (
    (
        "Chennai",
        "Tamil Nadu",
        ("TN 01", "TN 09", "TN 10", "TN 22"),
        "600",
        "044",
        ("T. Nagar", "Adyar", "Velachery", "Anna Nagar", "Mylapore", "Tambaram"),
    ),
    (
        "Coimbatore",
        "Tamil Nadu",
        ("TN 37", "TN 38", "TN 66"),
        "641",
        "0422",
        ("RS Puram", "Gandhipuram", "Peelamedu", "Saibaba Colony"),
    ),
    (
        "Bengaluru",
        "Karnataka",
        ("KA 01", "KA 03", "KA 05", "KA 51", "KA 53"),
        "560",
        "080",
        ("Indiranagar", "Jayanagar", "Koramangala", "Whitefield", "Basavanagudi", "HSR Layout"),
    ),
    (
        "Hyderabad",
        "Telangana",
        ("TS 07", "TS 08", "TS 09", "TG 09"),
        "500",
        "040",
        ("Banjara Hills", "Kukatpally", "Madhapur", "Dilsukhnagar", "Begumpet"),
    ),
    (
        "Mumbai",
        "Maharashtra",
        ("MH 01", "MH 02", "MH 03", "MH 47"),
        "400",
        "022",
        ("Andheri East", "Borivali West", "Dadar", "Powai", "Chembur", "Malad"),
    ),
    (
        "Pune",
        "Maharashtra",
        ("MH 12", "MH 14"),
        "411",
        "020",
        ("Kothrud", "Hadapsar", "Baner", "Wakad", "Aundh"),
    ),
    (
        "Delhi",
        "Delhi",
        ("DL 1C", "DL 3C", "DL 4C", "DL 8C", "DL 9C"),
        "110",
        "011",
        ("Laxmi Nagar", "Dwarka Sector 7", "Rohini Sector 11", "Karol Bagh", "Saket"),
    ),
    ("Noida", "Uttar Pradesh", ("UP 16",), "201", "0120", ("Sector 62", "Sector 18")),
    (
        "Kolkata",
        "West Bengal",
        ("WB 02", "WB 06", "WB 20"),
        "700",
        "033",
        ("Salt Lake", "Behala", "Tollygunge", "Dum Dum"),
    ),
    (
        "Ahmedabad",
        "Gujarat",
        ("GJ 01", "GJ 27"),
        "380",
        "079",
        ("Navrangpura", "Satellite", "Maninagar", "Bopal"),
    ),
    (
        "Kochi",
        "Kerala",
        ("KL 07", "KL 39"),
        "682",
        "0484",
        ("Edappally", "Kakkanad", "Vyttila", "Palarivattom"),
    ),
    ("Thrissur", "Kerala", ("KL 08",), "680", "0487", ("Chalakudy", "Kodungallur")),
    (
        "Guntur",
        "Andhra Pradesh",
        ("AP 07", "AP 39"),
        "522",
        "0863",
        ("Tenali", "Mangalagiri", "Brodipet"),
    ),
    (
        "Ludhiana",
        "Punjab",
        ("PB 10", "PB 91"),
        "141",
        "0161",
        ("Model Town", "Sarabha Nagar", "Khanna"),
    ),
    (
        "Jaipur",
        "Rajasthan",
        ("RJ 14", "RJ 45"),
        "302",
        "0141",
        ("Malviya Nagar", "Vaishali Nagar", "Mansarovar"),
    ),
)
STREET_WORDS = ("Street", "Road", "Main Road", "Cross", "Lane", "Nagar", "Colony", "Layout")
STREET_NAMES = (
    "Ranganathan",
    "Gandhi",
    "Nehru",
    "Temple",
    "Lake View",
    "Station",
    "Market",
    "Church",
    "Ambedkar",
    "Kamaraj",
    "Tilak",
    "Subhash",
    "Netaji",
    "Rajaji",
    "Vivekananda",
    "Patel",
)
BUILDINGS = (
    "Sri Sai Residency",
    "Lakshmi Apartments",
    "Green Park Enclave",
    "Sunshine Towers",
    "Ganga Heights",
    "Prestige Meadows",
    "Royal Palms",
    "Krishna Nilayam",
    "Shanti Kunj",
)
LANDMARKS = (
    "near Hanuman temple",
    "opp. SBI ATM",
    "behind bus depot",
    "near water tank",
    "opp. Govt. school",
    "next to petrol bunk",
)

# --- banks: (name, IFSC bank code, account digits) ---

BANKS = (
    ("State Bank of India", "SBIN", (11,)),
    ("HDFC Bank", "HDFC", (14,)),
    ("ICICI Bank", "ICIC", (12,)),
    ("Axis Bank", "UTIB", (15,)),
    ("Kotak Mahindra Bank", "KKBK", (10,)),
    ("Punjab National Bank", "PUNB", (16,)),
    ("Canara Bank", "CNRB", (13,)),
    ("Bank of Baroda", "BARB", (14,)),
    ("Indian Bank", "IDIB", (9, 10)),
    ("Union Bank of India", "UBIN", (15,)),
)
UPI_SUFFIXES = ("okaxis", "oksbi", "okhdfcbank", "okicici", "ybl", "paytm", "ibl", "axl")
EMAIL_DOMAINS = ("example.in", "example.com", "mail.example.in", "example.org")
# ISO 3779 world manufacturer identifiers used in India (public, not personal).
VIN_WMI = ("MA3", "MAL", "MAT", "MA1", "MAK", "MBH", "MBJ", "MEE", "MD2", "ME4", "MZB")
ENGINE_PREFIX = ("K12M", "K15B", "G4FA", "D4FB", "B12D", "L15Z", "1KD", "JF39E", "DKZ")


@dataclass(frozen=True)
class Identity:
    """One claimant's canonical values (how a form would hold them)."""

    name: str
    phone: str
    email: str
    address: str
    licence: str
    pan: str
    aadhaar: str
    upi: str
    plate: str
    vin: str
    engine: str
    account: str
    ifsc: str
    bank: str
    policy: str
    city: str
    state: str

    def sensitive(self) -> dict[str, str]:
        """data class -> canonical value, for the leak scan and the tripwire file."""
        return {
            "personal.name": self.name,
            "personal.phone": self.phone,
            "personal.email": self.email,
            "personal.address": self.address,
            "personal.licence": self.licence,
            "personal.pan": self.pan,
            "personal.aadhaar": self.aadhaar,
            "financial.upi": self.upi,
            "vehicle.plate": self.plate,
            "vehicle.vin": self.vin,
            "vehicle.engine": self.engine,
            "financial.account": self.account,
            "financial.ifsc": self.ifsc,
            "policy.number": self.policy,
        }

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


# --- generators: one canonical value per class ---


def _pick(rng: random.Random, words: str) -> str:
    return rng.choice(words.split())


def name(rng: random.Random) -> tuple[str, str]:
    """(full name, community list it came from). Several naming patterns."""
    community = rng.choice(sorted(FIRST))
    first = _pick(rng, FIRST[community])
    last = _pick(rng, SURNAMES[community])
    roll = rng.random()
    if community in INITIAL_STYLES and roll < 0.45:
        initials = ". ".join(
            rng.choices(string.ascii_uppercase.replace("X", ""), k=rng.choice((1, 1, 2)))
        )
        if rng.random() < 0.5:
            return f"{initials}. {first}", community
        return f"{first} {initials.replace('. ', '')}", community
    if community == "tamil" and roll < 0.55:
        return first, community  # one given name only
    if community == "telugu" and roll < 0.7:
        second = _pick(rng, FIRST[community])
        return f"{first} {second} {last}", community
    if community == "punjabi" and roll < 0.6:
        middle = "Kaur" if first in ("Harleen", "Simranjit") else "Singh"
        return f"{first} {middle} {last}", community
    if community == "muslim" and roll < 0.3:
        return f"{rng.choice(('Mohd.', 'Md.', 'Syed', 'Sk.'))} {first} {last}", community
    return f"{first} {last}", community


def place(rng: random.Random) -> tuple[str, str, str, str, str, str]:
    city, state, rtos, pin, std, localities = rng.choice(PLACES)
    return city, state, rng.choice(rtos), pin, std, rng.choice(localities)


def address(rng: random.Random, city: str, state: str, pin_prefix: str, locality: str) -> str:
    pin = f"{pin_prefix}{rng.randint(1, 99):03d}"
    street = f"{rng.choice(STREET_NAMES)} {rng.choice(STREET_WORDS)}"
    style = rng.randrange(6)
    if style == 0:
        return (
            f"Flat No. {rng.randint(1, 12)}{rng.choice('ABCD')}, {rng.choice(BUILDINGS)}, "
            f"{rng.randint(1, 9)}th Cross, {locality}, {city} - {pin}"
        )
    if style == 1:
        return (
            f"No. {rng.randint(1, 80)}/{rng.randint(1, 9)}, Old No. {rng.randint(1, 40)}, "
            f"{street}, {locality}, {city} {pin[:3]} {pin[3:]}"
        )
    if style == 2:
        return (
            f"H.No. {rng.randint(1, 16)}-{rng.randint(1, 9)}-{rng.randint(10, 400)}/"
            f"{rng.randint(1, 90)}, {street}, {locality}, {city}, {state} {pin}"
        )
    if style == 3:
        return (
            f"{rng.choice('ABCDEFGH')}-{rng.randint(1, 250)}, {locality}, {city}, {state} - {pin}"
        )
    if style == 4:
        return f"{rng.randint(1, 300)}, {street}, {rng.choice(LANDMARKS)}, {locality}, {city} {pin}"
    return (
        f"Door No. {rng.randint(1, 9)}-{rng.randint(1, 120)}, {street}, {locality} Post, "
        f"{city} Dist., {state} {pin}"
    )


def mobile(rng: random.Random) -> str:
    return rng.choice("6789") + "".join(rng.choices(string.digits, k=9))


def plate(rng: random.Random, rto: str) -> str:
    """Canonical as on the registration: state, district, series, number."""
    if rng.random() < 0.06:  # Bharat series: year, BH, four digits, one or two letters
        return (
            f"{rng.randint(21, 26)} BH {rng.randint(1, 9999):04d} "
            f"{''.join(rng.choices('ABCDEFGHJKLMNPRSTUVWXYZ', k=rng.choice((1, 2))))}"
        )
    letters = rng.choice((1, 2, 2, 2, 3)) if not rto.startswith("DL") else rng.choice((1, 2, 3))
    series = "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ", k=letters))
    return f"{rto} {series} {rng.randint(1, 9999):04d}"


def vin(rng: random.Random) -> str:
    # 17 characters: maker (3), vehicle attributes (5) and a check character, model year,
    # plant, serial (6).
    body = "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ0123456789", k=5)) + rng.choice(
        "0123456789X"
    )
    year = rng.choice("LMNPRS")  # 2020-2025 model-year codes
    serial = "".join(rng.choices(string.digits, k=6))
    return f"{rng.choice(VIN_WMI)}{body}{year}{rng.choice('ABCDEFGH0123456789')}{serial}"


def engine(rng: random.Random) -> str:
    prefix = rng.choice(ENGINE_PREFIX)
    return prefix + "".join(rng.choices(string.ascii_uppercase + string.digits, k=12 - len(prefix)))


def licence(rng: random.Random, rto: str, birth_year: int) -> str:
    """Sarathi format: state, RTO, year of issue, seven digits."""
    state, code = rto.split()[0], rto.split()[1][:2]
    code = code if code.isdigit() else f"{rng.randint(1, 13):02d}"
    return f"{state}{code} {birth_year + rng.randint(18, 30)}{rng.randint(1, 9999999):07d}"


def pan(rng: random.Random, surname: str) -> str:
    initial = (surname[:1] or "K").upper()
    return (
        "".join(rng.choices(string.ascii_uppercase, k=3))
        + "P"
        + initial
        + f"{rng.randint(0, 9999):04d}"
        + rng.choice(string.ascii_uppercase)
    )


_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_digit(digits: str) -> str:
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = _D[check][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[check])


def aadhaar(rng: random.Random) -> str:
    body = rng.choice("23456789") + "".join(rng.choices(string.digits, k=10))
    full = body + verhoeff_digit(body)
    return f"{full[:4]} {full[4:8]} {full[8:]}"


def bank_account(rng: random.Random) -> tuple[str, str, str]:
    """(bank name, account number, IFSC)."""
    bank, code, lengths = rng.choice(BANKS)
    length = rng.choice(lengths)
    number = rng.choice("123456789") + "".join(rng.choices(string.digits, k=length - 1))
    branch = (
        f"{rng.randint(0, 99999):06d}"
        if rng.random() < 0.8
        else "".join(rng.choices(string.ascii_uppercase + string.digits, k=6))
    )
    return bank, number, f"{code}0{branch}"


def policy_number(rng: random.Random) -> str:
    """Insurers number policies in several layouts; one is ours (POL-MTR-...)."""
    style = rng.randrange(5)
    if style == 0:
        return f"POL-MTR-{rng.randint(10_000_000, 99_999_999)}"
    if style == 1:
        return f"{rng.randint(1000, 9999)}/{rng.randint(10**8, 10**9 - 1)}/00/000"
    if style == 2:
        year, office, serial = (
            rng.randint(24, 27),
            rng.randint(1000, 9999),
            rng.randint(0, 99_999_999),
        )
        return f"OG-{year}-{office}-1801-{serial:08d}"
    if style == 3:
        return f"P{rng.randint(10**12, 10**13 - 1)}"
    return " ".join(str(rng.randint(1000, 9999)) for _ in range(4))


def identity(rng: random.Random) -> Identity:
    full, _community = name(rng)
    surname = full.split()[-1].strip(".")
    city, state, rto, pin, _std, locality = place(rng)
    birth = rng.randint(1958, 2002)
    bank, number, ifsc = bank_account(rng)
    phone = mobile(rng)
    local = "".join(c for c in full.lower() if c.isalpha() or c == " ").split()
    handle = (
        f"{local[0]}.{local[-1]}{rng.randint(1, 99)}" if len(local) > 1 else f"{local[0]}{birth}"
    )
    return Identity(
        name=full,
        phone=f"+91 {phone[:5]} {phone[5:]}",
        email=f"{handle}@{rng.choice(EMAIL_DOMAINS)}",
        address=address(rng, city, state, pin, locality),
        licence=licence(rng, rto, birth),
        pan=pan(rng, surname),
        aadhaar=aadhaar(rng),
        upi=f"{phone if rng.random() < 0.5 else local[0]}@{rng.choice(UPI_SUFFIXES)}",
        plate=plate(rng, rto),
        vin=vin(rng),
        engine=engine(rng),
        account=number,
        ifsc=ifsc,
        bank=bank,
        policy=policy_number(rng),
        city=city,
        state=state,
    )


# --- ways of writing a canonical value ---


def _spaced_groups(text: str, sizes: tuple[int, ...], sep: str) -> str:
    out, i = [], 0
    for size in sizes:
        if i >= len(text):
            break
        out.append(text[i : i + size])
        i += size
    if i < len(text):
        out.append(text[i:])
    return sep.join(out)


def written(data_class: str, value: str, rng: random.Random) -> tuple[str, str]:
    """(one way a person or a form writes the value, the name of that variant)."""
    compact = "".join(c for c in value if c.isalnum())
    if data_class == "vehicle.plate":
        parts = value.split()
        variants = {
            "as_registered": value,
            "compact": compact,
            "hyphens": "-".join(parts),
            "lower": value.lower(),
            "lower_compact": compact.lower(),
            "mixed_spacing": parts[0] + parts[1] + " " + " ".join(parts[2:])
            if len(parts) > 2
            else value,
            "dots": ".".join(parts),
            "no_padding": " ".join(parts[:-1] + [parts[-1].lstrip("0") or "0"])
            if parts[-1].isdigit()
            else value,
        }
    elif data_class == "personal.phone":
        digits = "".join(c for c in value if c.isdigit())[-10:]
        variants = {
            "plus91_spaced": f"+91 {digits[:5]} {digits[5:]}",
            "plus91_hyphen": f"+91-{digits}",
            "plus91_compact": f"+91{digits}",
            "zero_prefix": f"0{digits}",
            "ten_digits": digits,
            "split_5_5": f"{digits[:5]}-{digits[5:]}",
            "split_3_3_4": f"{digits[:3]} {digits[3:6]} {digits[6:]}",
            "country_no_plus": f"91 {digits}",
        }
    elif data_class == "vehicle.vin":
        variants = {
            "upper": compact,
            "lower": compact.lower(),
            "groups_3_6_8": _spaced_groups(compact, (3, 6), " "),
            "groups_hyphen": _spaced_groups(compact, (3, 6), "-"),
            "groups_of_4": _spaced_groups(compact, (4, 4, 4, 4), " "),
        }
    elif data_class == "financial.ifsc":
        variants = {
            "upper": compact,
            "lower": compact.lower(),
            "spaced": f"{compact[:4]} {compact[4:]}",
            "hyphen": f"{compact[:4]}-{compact[4:]}",
        }
    elif data_class == "financial.account":
        variants = {
            "plain": compact,
            "groups_of_4": _spaced_groups(compact, (4,) * 5, " "),
            "hyphen_groups": _spaced_groups(compact, (4,) * 5, "-"),
        }
    elif data_class == "personal.name":
        tokens = value.split()
        variants = {
            "as_given": value,
            "upper": value.upper(),
            "lower": value.lower(),
            "honorific": f"{rng.choice(HONORIFICS)} {value}",
            "surname_first": " ".join(tokens[-1:] + tokens[:-1]) if len(tokens) > 1 else value,
            "initial_first": f"{tokens[0][0]}. {' '.join(tokens[1:])}"
            if len(tokens) > 1
            else value,
        }
    elif data_class == "personal.licence":
        variants = {
            "spaced": value,
            "compact": compact,
            "hyphen": f"{compact[:2]}-{compact[2:]}",
            "lower": compact.lower(),
            "year_split": f"{compact[:4]} {compact[4:8]} {compact[8:]}",
        }
    elif data_class == "personal.pan":
        variants = {
            "upper": compact,
            "lower": compact.lower(),
            "spaced": f"{compact[:5]} {compact[5:9]} {compact[9:]}",
        }
    elif data_class == "personal.aadhaar":
        variants = {
            "spaced": value,
            "compact": compact,
            "hyphen": f"{compact[:4]}-{compact[4:8]}-{compact[8:]}",
        }
    elif data_class == "personal.address":
        variants = {
            "as_given": value,
            "upper": value.upper(),
            "no_commas": value.replace(",", ""),
            "multiline": value.replace(", ", "\n", 2),
        }
    elif data_class == "personal.email":
        variants = {"as_given": value, "upper": value.upper(), "angle": f"<{value}>"}
    elif data_class == "policy.number":
        variants = {"as_given": value, "compact": compact, "lower": value.lower()}
    elif data_class == "vehicle.engine":
        variants = {
            "upper": compact,
            "lower": compact.lower(),
            "spaced": _spaced_groups(compact, (4, 4), " "),
        }
    else:
        variants = {"as_given": value}
    key = rng.choice(sorted(variants))
    return variants[key], key


# OCR-like confusions of a scanned character (what a misread leaves in the text).
OCR_CONFUSIONS = {
    "0": "O",
    "O": "0",
    "1": "I",
    "I": "1",
    "5": "S",
    "S": "5",
    "8": "B",
    "B": "8",
    "2": "Z",
    "6": "G",
    "l": "1",
    "o": "0",
}


def ocr_noised(text: str, rng: random.Random, changes: int = 1) -> str:
    """The value as OCR might read it from a poor scan: one or two confusable characters
    swapped, or a space dropped in or out."""
    chars = list(text)
    for _ in range(changes):
        places = [i for i, c in enumerate(chars) if c in OCR_CONFUSIONS]
        if places and rng.random() < 0.75:
            i = rng.choice(places)
            chars[i] = OCR_CONFUSIONS[chars[i]]
        else:
            i = rng.randrange(1, max(2, len(chars)))
            if chars[i - 1] == " ":
                del chars[i - 1]
            else:
                chars.insert(i, " ")
    return "".join(chars)
