"""Create English synthetic QA cards and labels, not identity documents.

Brought in from the owner's synthetic licence OCR pack (IN_Driver_OCR_Face_AB,
generate_base.py); fonts are Liberation Sans (fonts/LICENSE-Liberation.txt).

Usage: python -m scripts.datagen.licence_cards.generate --count 3 --out data/licence_cards
       [--values fictional|canary]
`fictional` (default) reproduces the owner's pack. `canary` prints the test canaries of
eval/canaries.json (name, address, phone, licence number) so the cards can be fed to the
app's OCR and recognisers and every printed sensitive value is one the leak scanner knows.
Rendered cards go under the git-ignored data/ only.
A case ID defines one made-up record across both sides and all four renders.
No network access, files from the user, external images or production data.
"""

import argparse
import csv
import datetime as dt
import hashlib
import json
import sys
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
W, H = 1268, 800
INK, SOFT, RED = "#172330", "#273640", "#882634"
VARIANTS = ("clean", "phone", "small", "copy")
# A deliberately invalid namespace, fictional names, impossible phone/PIN prefixes.
FIRST = (
    "Asha Demo",
    "R. Kiran Test",
    "Ananya Priya Sample",
    "Nila Test",
    "Deepak Demo",
    "A. Kavya Sample",
    "Ravi Demo",
    "Bhavna Test",
    "S. Dev Sample",
)
LAST = ("Nair", "Iyer", "Venkataraman", "Rao", "Kaur", "Das", "Nayar", "Roy", "Shah")
STREETS = ("Fixture Lane", "Example Cross Road", "Synthetic Garden Extension")
PLACES = ("Model Town, Chennai", "Sample Block, Kochi", "Test Campus, Bengaluru")


def D(day):
    return day.strftime("%d-%m-%Y")


VALUE_MODES = ("fictional", "canary")


def canary_values(i=1):
    """Sensitive values of case i for --values canary: the j-th canary of each class
    (j = i - 1, cycling over the licence canaries); the emergency number is the next phone."""
    from scripts.datagen.common import load_canaries

    c = load_canaries()
    j = (i - 1) % len(c["personal.licence"])
    phone = c["personal.phone"]

    def pick(data_class):
        values = c[data_class]
        return values[j % len(values)]

    return {
        "name": pick("personal.name"),
        "address": pick("personal.address"),
        "mobile_number": phone[j % len(phone)],
        "emergency_number": phone[(j + 1) % len(phone)],
        "licence_number": pick("personal.licence"),
    }


def licence_year(number):
    """The year of first issue inside a licence number (SS RR YYYY NNNNNNN)."""
    return int("".join(ch for ch in number if ch.isalnum())[4:8])


def record(i, values=None):
    """One case. `values` overrides name, address, phones and licence number."""
    k = (i - 1) % 3
    n = i - 1
    # The first three cover a blank transport date, an expired card, and a complex table.
    year = (2020, 2012, 2024)[k]
    if values:
        # The licence number carries the year of first issue; the scenario's offsets apply.
        year = licence_year(values["licence_number"]) + (0, 3, 6)[k]
    issue = dt.date(year, (6, 2, 11)[k], (15, 8, 27)[k]) + dt.timedelta(days=n // 3)
    first = issue - dt.timedelta(days=(0, 365 * 3, 365 * 6)[k])
    dob = dt.date((1994, 1980, 1987)[k], (3, 12, 9)[k], (17, 29, 4)[k]) + dt.timedelta(days=n // 3)
    exp = (
        issue.replace(year=year + (15, 10, 15)[k]) - dt.timedelta(days=1)
        if i <= 3
        else issue + dt.timedelta(days=(5478, 3651, 5478)[k])
    )

    def after(y):
        return D(issue + dt.timedelta(days=365 * y))

    no = f"QA-{('TX', 'XO', 'QZ')[k]}-{year}-{i:05d}"
    office = f"Q{(n % 9) + 1}X"
    name = FIRST[n % len(FIRST)] + " " + LAST[(n + n // 9) % len(LAST)]
    address = f"{(18, 104, 32)[k] + n // 3}{('B', '', 'A')[k]}, {STREETS[k]}\n{PLACES[k]} - {i:06d}"
    front = dict(
        licence_number=no,
        issue_date=D(issue),
        validity_nt=D(exp),
        validity_tr=after(4) if k == 2 else None,
        name=name,
        nationality="Indian",
        date_of_birth=D(dob),
        blood_group=("B+", "O-", "AB+")[k],
        organ_donor=("No", "Yes", "No")[k],
        address=address,
        emergency_number=f"+91-0000{(257000 + i):06d}",
        mobile_number=f"+91-0000{(760000 + i):06d}",
        date_of_first_issue=D(first),
    )
    if values:
        no = values["licence_number"]
        front.update({key: values[key] for key in values if key in front})
    ent = (
        [("LMV", "NT", D(first))] if k == 1 else [("MCWG", "NT", D(first)), ("LMV", "NT", D(issue))]
    )
    if k == 2:
        ent.extend([("TRANS", "TR", D(issue)), ("MVSD", "TR", D(issue))])
    back = dict(
        licence_number=no,
        adapted_vehicle=f"TEST-AV-{i:03d}" if k == 1 else None,
        hazardous_validity=after(2) if k == 2 else None,
        hill_validity=after(3) if k == 2 else None,
        issuing_unit=f"TEST LAB {i:03d}",
    )
    for j, (cls, typ, issued) in enumerate(ent):
        vals = [cls, office, issued, typ, None, None, None]
        if cls == "TRANS":
            vals[4:] = [f"T-{i:04d}", D(issue), office]
        for key, v in zip(
            (
                "class",
                "issued_by",
                "date_of_issue",
                "vehicle_type",
                "badge_number",
                "badge_date",
                "badge_issued_by",
            ),
            vals,
            strict=True,
        ):
            back[f"vehicles.{j}.{key}"] = v
    return {"case_id": f"QA{i:03d}", "front": front, "back": back}


@cache
def face(size, bold=True):
    name = "LiberationSans-" + ("Bold" if bold else "Regular") + ".ttf"
    return ImageFont.truetype(str(HERE / "fonts" / name), size)


def draw_text(draw, x, y, value, size, bold=True, color=INK, width=None, center=False):
    """Coordinates are ink top, not baseline. Returns half-open ink bounds."""
    value = str(value)
    f = face(size, bold)
    a, b, c, d = draw.textbbox((0, 0), value, font=f)
    if width is not None and c - a > width:
        raise ValueError(f"Field overflow ({value!r}, {c - a}>{width})")
    if center:
        x = round(x - (c - a) / 2)
    draw.text((x - a, y - b), value, font=f, fill=color)
    return [x, y, x + c - a, y + d - b]


def bg():
    y, x = np.mgrid[:H, :W].astype("float32")
    a = np.clip(1.05 - y / 445, 0, 1)[:, :, None]
    b = np.clip((x / W - 0.58) * 1.2 + y / H - 0.71, 0, 0.79)[:, :, None]
    base = np.array([251, 250, 244], dtype="float32")
    rgb = base + (np.array([255, 180, 113]) - base) * a + (np.array([176, 217, 183]) - base) * b
    # A nonofficial low-contrast angular pattern; not currency or document security art.
    im = Image.fromarray(rgb.clip(0, 255).astype("uint8"))
    dr = ImageDraw.Draw(im, "RGBA")
    for j in range(-6, 18):
        dr.line([(j * 80 - 300, 0), (j * 80 + 500, 800)], fill=(131, 76, 47, 12), width=2)
    for j in range(8):
        dr.line(
            [(W - 125 + j * 24, 0), (W - 460 + j * 24, 335), (W - 120 + j * 24, 675)],
            fill=(46, 108, 115, 18),
            width=2,
        )
    overlay = Image.new("RGBA", (970, 170))
    draw_text(
        ImageDraw.Draw(overlay), 485, 16, "OCR TEST", 150, color=(70, 84, 113, 36), center=True
    )
    overlay = overlay.rotate(23, expand=True, resample=Image.Resampling.BICUBIC)
    im.paste(overlay, ((W - overlay.width) // 2, (H - overlay.height) // 2 + 25), overlay)
    return im


class Card:
    def __init__(self, data, side):
        self.data = data[side]
        self.side = side
        self.id = data["case_id"]
        self.im = bg()
        self.d = ImageDraw.Draw(self.im)
        self.boxes = {}
        if side == "front":
            self.front()
        else:
            self.back()
        if set(self.boxes) != set(self.data):
            raise ValueError("Data/label mismatch")
        for key, (x1, y1, x2, y2) in self.boxes.items():
            if not (0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H):
                raise ValueError(f"Box outside card: {key}")

    def txt(self, *args, **kw):
        return draw_text(self.d, *args, **kw)

    def field(self, key, x, y, size=26, width=200, center=False):
        value = self.data[key]
        if value is None:  # printed blank, never a literal "N/A" or dash
            x = round(x - width / 2) if center else x
            self.boxes[key] = [x, y, x + width, y + size]
            return
        spans = []
        for j, line in enumerate(value.split("\n")):
            spans.append(self.txt(x, y + j * (size + 5), line, size, width=width, center=center))
        self.boxes[key] = [
            min(a[0] for a in spans),
            min(a[1] for a in spans),
            max(a[2] for a in spans),
            max(a[3] for a in spans),
        ]

    def footer(self):
        self.d.rectangle((0, 749, W, H), fill=RED)
        self.txt(54, 763, "OCR TEST   /   NOT VALID", 28, color="white")
        self.txt(
            1008,
            765,
            f"{self.id}     •     {self.side.upper()}     /     SYNTHETIC DATA",
            21,
            color="white",
            width=475,
            center=True,
        )

    def front(self):
        self.d.rounded_rectangle((75, 62, 165, 156), radius=12, fill=RED)
        self.txt(120, 80, "OCR", 29, color="white", center=True)
        self.txt(120, 118, "TEST", 24, color="white", center=True)
        self.txt(194, 65, "Driving Licence  /  OCR Sample", 44, width=950)
        self.txt(194, 122, "Fictional Mobility Lab", 38, width=940)
        self.txt(1040, 91, "NOT VALID", 29, color=RED, width=204)
        self.txt(85, 255, "DL NO.", 42)
        self.txt(325, 255, ":", 42)
        self.field("licence_number", 369, 255, 42, 535)
        for x, label, key in [
            (85, "Issue Date", "issue_date"),
            (332, "Validity (NT)", "validity_nt"),
            (602, "Validity (TR)#", "validity_tr"),
        ]:
            self.txt(x, 325, label, 26, False, SOFT)
            self.field(key, x, 359, width=212)
        self.txt(85, 405, "Name", 26, False)
        self.field("name", 236, 405, 27, 675)
        self.txt(85, 447, "Nationality", 26, False)
        self.field("nationality", 236, 447, width=420)
        for x, label, key in [
            (85, "Date of Birth", "date_of_birth"),
            (332, "Blood Group", "blood_group"),
            (602, "Organ Donor", "organ_donor"),
        ]:
            self.txt(x, 489, label, 26, False, SOFT)
            self.field(key, x, 522, width=205)
        self.txt(85, 572, "Address", 26, False)
        self.field("address", 205, 572, 25, 706)
        for x, label, key in [
            (85, "Emergency Contact Number", "emergency_number"),
            (673, "Mobile Number", "mobile_number"),
        ]:
            self.txt(x, 663, label, 26, False, SOFT)
            self.field(key, x, 698, 26, 390)
        # Solid neutral placeholder instead of a person, photograph or matching template.
        d = self.d
        d.rounded_rectangle(
            (945, 243, 1198, 544), radius=13, fill="#ecf1f2", outline="#566473", width=2
        )
        d.ellipse((1018, 287, 1125, 413), fill="#9cb1be")
        d.pieslice((970, 418, 1172, 571), start=180, end=360, fill="#9cb1be")
        d.rectangle((970, 489, 1172, 497), fill="#9cb1be")
        self.txt(1072, 511, "NO PHOTO", 19, color="#4a6273", center=True)
        side = Image.new("RGBA", (470, 40))
        dr = ImageDraw.Draw(side)
        self_key = "date_of_first_issue"
        a = draw_text(dr, 1, 6, "Date of First Issue", 24, bold=False)
        b = draw_text(dr, a[2] + 15, 6, self.data[self_key], 24)
        top, left = 174, 1210
        rot = side.transpose(Image.Transpose.ROTATE_90)
        self.im.paste(rot, (left, top), rot)
        self.boxes[self_key] = [left + b[1], top + 470 - b[2], left + b[3], top + 470 - b[0]]
        self.footer()

    def back(self):
        self.txt(65, 61, "DL NO :", 44, width=186)
        self.field("licence_number", 240, 61, 44, 660)
        self.txt(65, 131, "Adapted Vehicle (Regn. Numbers)", 26, False)
        self.field("adapted_vehicle", 65, 164, 25, 550)
        for x, label, key in [
            (65, "Hazardous Validity", "hazardous_validity"),
            (526, "Hill Validity", "hill_validity"),
        ]:
            self.txt(x, 217, label, 26, False)
            self.field(key, x, 250, 25, 250)
        self.d.rounded_rectangle(
            (997, 65, 1173, 241), radius=12, fill="#f9f8ed", outline=INK, width=4
        )
        self.txt(1085, 90, "TEST", 40, color=RED, center=True)
        self.txt(1085, 154, "NO CODE", 21, color=INK, center=True)
        self.txt(1085, 196, self.id, 20, color=SOFT, center=True)
        columns = [79, 311, 440, 609, 721, 860, 1030, 1176]
        header = [
            "Class of Vehicle",
            "Issued by",
            "Date\nof Issue",
            "Vehicle\nType",
            "Badge\nNumber",
            "Badge\nIssued Date",
            "Badge\nIssued by",
        ]
        keys = (
            "class",
            "issued_by",
            "date_of_issue",
            "vehicle_type",
            "badge_number",
            "badge_date",
            "badge_issued_by",
        )
        grid = [295, 378, 428, 478, 528, 578, 628, 678]
        self.d.rectangle((columns[0], grid[0], columns[-1], grid[-1]), fill="#e3f3fa")
        for y in grid:
            self.d.line((columns[0], y, columns[-1], y), fill="#6c92a6", width=2)
        for x in columns:
            self.d.line((x, grid[0], x, grid[-1]), fill="#6c92a6", width=2)
        for n, (a, b) in enumerate(zip(columns, columns[1:], strict=False)):
            x = (a + b) // 2
            lines = header[n].split("\n")
            for row, line in enumerate(lines):
                self.txt(
                    x,
                    312 + 29 * row + (14 if len(lines) == 1 else 0),
                    line,
                    23,
                    width=b - a - 10,
                    center=True,
                )
            for j in range(6):
                key = f"vehicles.{j}.{keys[n]}"
                if key not in self.data:
                    continue
                self.field(key, x, grid[j + 1] + 15, 22, b - a - 10, True)
        self.txt(72, 705, "NOT VALID  /  NO SIGNATURE", 20, color=RED)
        self.txt(732, 701, "Issuing unit", 24, False)
        self.field("issuing_unit", 900, 701, 24, 295)
        self.footer()


def transform(src, dst):
    """Forward planar homography taking (x,y) in clean card to (u,v) in output."""
    mat = []
    target = []
    for (x, y), (u, v) in zip(src, dst, strict=True):
        mat.extend([[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]])
        target.extend([u, v])
    return np.append(np.linalg.solve(mat, target), 1.0).reshape((3, 3))


def polygons(boxes, matrix):
    values = {}
    for key, (left, top, right, bottom) in boxes.items():
        p = (
            np.array([[left, top, 1], [right, top, 1], [right, bottom, 1], [left, bottom, 1]])
            @ matrix.T
        )
        values[key] = np.round(p[:, :2] / p[:, 2:3], 2).tolist()
    return values


def render(c, variant, seed):
    image = c.im
    rng = np.random.default_rng(seed)
    if variant == "clean":
        return image, np.eye(3)
    if variant == "small":
        target = (634, 400)
        return image.resize(target, Image.Resampling.LANCZOS).filter(
            ImageFilter.GaussianBlur(0.73)
        ), np.diag([0.5, 0.5, 1])
    if variant == "copy":
        target = (1014, 640)
        m = np.diag([target[0] / W, target[1] / H, 1.0])
        im = image.convert("L").resize(target, Image.Resampling.LANCZOS)
        gray = np.asarray(im).astype(float)
        x = np.arange(im.width)[None, :]
        gray = (
            35
            + 0.83 * gray
            + rng.normal(0, 4.8, gray.shape)
            - 12 * np.exp(-(((x - 870) / 33) ** 2))
        )
        return Image.fromarray(gray.clip(0, 255).astype("uint8")), m
    target = (1400, 960)
    dest = [[104, 53], [1330, 98], [1249, 912], [43, 825]]
    m = transform([[0, 0], [W, 0], [W, H], [0, H]], dest)
    inv = np.linalg.inv(m)
    inv /= inv[2, 2]
    phone = image.transform(
        target,
        Image.Transform.PERSPECTIVE,
        inv.flatten()[:8],
        Image.Resampling.BICUBIC,
        fillcolor="#4d565e",
    )
    y, x = np.mgrid[: phone.height, : phone.width].astype("float32")
    shade = 0.70 + 0.28 * x / phone.width + 0.06 * y / phone.height
    glare = 0.33 * np.exp(-(((x - 835 + y * 0.38) / 88) ** 2))
    pixels = np.asarray(phone).astype("float32") * shade[:, :, None]
    pixels = (
        pixels * (1 - glare[:, :, None])
        + 255 * glare[:, :, None]
        + rng.normal(0, 2.0, pixels.shape)
    )
    return Image.fromarray(pixels.clip(0, 255).astype("uint8")).filter(
        ImageFilter.GaussianBlur(0.52)
    ), m


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=3, choices=range(1, 100), metavar="1..99")
    parser.add_argument("--out", type=Path, required=True, help="new directory (must not exist)")
    parser.add_argument("--values", choices=VALUE_MODES, default="fictional")
    args = parser.parse_args()
    annotations = build(args.out, args.count, args.values)
    fields = sum(len(r["fields"]) for r in annotations)
    sys.stdout.write(
        f"{args.count} synthetic cases ({args.values}); {len(annotations)} images; "
        f"{fields} annotations.\n"
    )


def build(out, count, values_mode="fictional"):
    """Write expected.json/csv, images and manifest.jsonl under `out`; return annotations."""
    args = argparse.Namespace(out=out, count=count)
    args.out.mkdir(parents=True, exist_ok=False)
    for variant in VARIANTS:
        (args.out / "images" / variant).mkdir(parents=True)
    records = [
        record(i, canary_values(i) if values_mode == "canary" else None)
        for i in range(1, args.count + 1)
    ]
    (args.out / "expected.json").write_text(
        json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    annotations = []
    with (args.out / "expected.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("case_id", "side", "field", "printed_value", "is_blank"))
        for i, data in enumerate(records):
            for j, side in enumerate(("front", "back")):
                card = Card(data, side)
                for k, v in card.data.items():
                    # Keep telephones as strings when imported into spreadsheet software.
                    writer.writerow(
                        [
                            card.id,
                            side,
                            k,
                            ("'" + v if v and v.startswith("+") else v),
                            int(v is None),
                        ]
                    )
                for v, variant in enumerate(VARIANTS):
                    seed = 20261217 + 8 * i + 4 * j + v
                    im, m = render(card, variant, seed)
                    file = f"images/{variant}/{card.id}_{side}." + (
                        "png" if variant == "clean" else "jpg"
                    )
                    path = args.out / file
                    if variant == "clean":
                        im.save(path, optimize=True)
                    else:
                        im.save(
                            path,
                            quality={"small": 36, "phone": 79, "copy": 61}[variant],
                            subsampling=2,
                        )
                    fields = {}
                    for k, p in polygons(card.boxes, m).items():
                        fields[k] = {
                            "value": card.data[k],
                            "polygon_px": p,
                            "upright_rotate_cw": 90 if k == "date_of_first_issue" else 0,
                        }
                        if not all(0 <= x <= im.width and 0 <= y <= im.height for x, y in p):
                            raise ValueError(f"Polygon outside image: {k}")
                    annotations.append(
                        dict(
                            file=file,
                            case_id=card.id,
                            side=side,
                            variant=variant,
                            width=im.width,
                            height=im.height,
                            seed=seed,
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            fields=fields,
                        )
                    )
    with (args.out / "manifest.jsonl").open("w", encoding="utf8") as f:
        for row in annotations:
            f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    return annotations


if __name__ == "__main__":
    main()
