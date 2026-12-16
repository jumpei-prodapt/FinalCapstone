"""Pages as layouts, rendered as a digital PDF or as a degraded scan (W144).

A page is a list of rows of positioned cells, so the same content gives the ground-truth
text, a text PDF and a scan. Scans are drawn with Pillow at 150 dpi and degraded at one of
four stated levels (LEVELS): skew, blur, faded ink (low contrast), sensor noise, a lower
scan resolution, JPEG compression, a rubber stamp (in the margin, over text, or over the
filled-in values), handwriting-like filled-in values, a shadow from the book spine and
fold marks. Handwriting is simulated portably: each glyph of Bitstream Vera Oblique (in
reportlab, so CI has it) drawn in blue ink with its own size, slant and baseline jitter.
Same seed, same bytes.
"""

from __future__ import annotations

import io
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

import reportlab
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

FONTS = Path(reportlab.__file__).parent / "fonts"
REGULAR = FONTS / "Vera.ttf"
BOLD = FONTS / "VeraBd.ttf"
OBLIQUE = FONTS / "VeraIt.ttf"
PAGE = (1240, 1754)  # A4 at 150 dpi
PAPER = (250, 250, 248)
INK = (25, 25, 25)
_FIXED_DATE = time.gmtime(1_796_083_200)  # 2026-12-01: PDF bytes do not change per run


@dataclass(frozen=True)
class Level:
    name: str
    skew_degrees: float  # the largest tilt; each page draws within +-this
    blur_radius: float
    noise: float  # share of random grey blended in
    contrast: float  # 1 = black ink; lower = faded
    resolution: float  # 1 = 150 dpi; lower = scanned coarser, then shown at 150 dpi
    jpeg_quality: int | None
    stamp: str | None  # None, "margin", "over_text", "over_values"
    handwriting_share: float  # share of filled-in values written by hand
    shadow: float  # darkness of the spine shadow at the page edge
    folds: int
    paper_tint: bool


LEVELS: dict[int, Level] = {
    0: Level("clean", 0.0, 0.0, 0.0, 1.0, 1.0, None, None, 0.0, 0.0, 0, False),
    1: Level("mild", 1.0, 0.5, 0.04, 0.9, 1.0, 80, "margin", 0.3, 0.0, 0, False),
    2: Level("moderate", 2.5, 0.9, 0.08, 0.7, 0.75, 55, "over_text", 0.6, 0.35, 1, True),
    3: Level("severe", 4.0, 1.3, 0.12, 0.5, 0.55, 35, "over_values", 1.0, 0.55, 2, True),
}


@dataclass(frozen=True)
class Cell:
    text: str
    x: int  # pixels at 150 dpi from the left edge
    value: bool = False  # a filled-in value (may be handwritten on a scan)
    bold: bool = False
    size: int = 26


@dataclass
class Row:
    cells: list[Cell]
    rule_below: bool = False
    gap: int = 46


@dataclass
class Layout:
    rows: list[Row]
    top: int = 120
    boxes: list[tuple[int, int, int, int]] = field(default_factory=list)  # table frames

    def text(self) -> str:
        """The page's text as a reader would type it: cells of a row joined by spaces."""
        return "\n".join(" ".join(c.text for c in row.cells if c.text) for row in self.rows)

    def values(self) -> list[str]:
        return [c.text for row in self.rows for c in row.cells if c.value and c.text]


# --- digital PDF ---


def text_pdf(path: Path, pages: list[Layout], title: str) -> None:
    """A digital PDF with a text layer; invariant=1 keeps the bytes the same per run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    pdf.setTitle(title)
    scale = A4[0] / PAGE[0]
    for layout in pages:
        y = layout.top
        for row in layout.rows:
            for cell in row.cells:
                if not cell.text:
                    continue
                pdf.setFont(
                    "Helvetica-Bold" if cell.bold else "Helvetica", cell.size * scale * 1.05
                )
                pdf.drawString(cell.x * scale, A4[1] - (y + cell.size) * scale, _ascii(cell.text))
            if row.rule_below:
                pdf.setLineWidth(0.5)
                pdf.line(
                    60 * scale,
                    A4[1] - (y + row.gap - 8) * scale,
                    1180 * scale,
                    A4[1] - (y + row.gap - 8) * scale,
                )
            y += row.gap
        for x0, y0, x1, y1 in layout.boxes:
            pdf.setLineWidth(0.6)
            pdf.rect(x0 * scale, A4[1] - y1 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
        pdf.showPage()
    pdf.save()


def _ascii(text: str) -> str:
    return text.encode("latin-1", "replace").decode("latin-1")


# --- scan ---


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def _handwritten(
    page: Image.Image, xy: tuple[int, int], text: str, size: int, rng: random.Random
) -> None:
    """Draw text glyph by glyph in blue ink, each with its own size, slant and baseline."""
    x, y = xy
    ink = (rng.randint(20, 45), rng.randint(30, 60), rng.randint(110, 150))
    for ch in text:
        if ch == " ":
            x += int(size * rng.uniform(0.3, 0.45))
            continue
        glyph_size = max(12, int(size * rng.uniform(0.92, 1.18)))
        font = _font(OBLIQUE, glyph_size)
        width = int(font.getlength(ch)) + 8
        tile = Image.new("L", (width + 8, glyph_size + 16), 0)
        ImageDraw.Draw(tile).text(
            (4, 4), ch, font=font, fill=255, stroke_width=rng.choice((0, 0, 1)), stroke_fill=255
        )
        tile = tile.rotate(rng.uniform(-7, 7), resample=Image.Resampling.BILINEAR, expand=True)
        page.paste(Image.new("RGB", tile.size, ink), (x, y + rng.randint(-3, 3)), tile)
        x += int(font.getlength(ch) * rng.uniform(0.95, 1.12))


def _stamp(
    page: Image.Image, centre: tuple[int, int], words: tuple[str, str], rng: random.Random
) -> None:
    radius = rng.randint(85, 115)
    colour = rng.choice(((180, 30, 40), (40, 60, 170), (120, 40, 130)))
    tile = Image.new("L", (radius * 2 + 20, radius * 2 + 20), 0)
    draw = ImageDraw.Draw(tile)
    c = radius + 10
    draw.ellipse((c - radius, c - radius, c + radius, c + radius), outline=255, width=5)
    draw.ellipse(
        (c - radius + 14, c - radius + 14, c + radius - 14, c + radius - 14), outline=255, width=2
    )
    for offset, word in zip((-22, 18), words, strict=True):
        font = _font(BOLD, 26 if offset < 0 else 20)
        w = font.getlength(word)
        draw.text((c - w / 2, c + offset - 12), word, font=font, fill=255)
    tile = tile.rotate(rng.uniform(-25, 25), resample=Image.Resampling.BILINEAR)
    # Ink is never even: some of the stamp is missing.
    speckle = Image.frombytes("L", tile.size, rng.randbytes(tile.size[0] * tile.size[1]))
    tile = ImageChops.multiply(tile, speckle.point(lambda v: 255 if v > 70 else 90))
    tile = tile.point(lambda v: int(v * 0.6))
    page.paste(Image.new("RGB", tile.size, colour), (centre[0] - c, centre[1] - c), tile)


def _signature(page: Image.Image, xy: tuple[int, int], rng: random.Random) -> None:
    draw = ImageDraw.Draw(page)
    x, y = xy
    points = [(x + i * 9, y + int(18 * rng.uniform(-1, 1))) for i in range(rng.randint(14, 22))]
    draw.line(points, fill=(30, 40, 130), width=3, joint="curve")


def render(
    layout: Layout, level: int, seed: int, stamp_words: tuple[str, str] = ("RECEIVED", "")
) -> tuple[Image.Image, dict[str, object]]:
    """The page as a scanner would give it at the level; and what was applied."""
    spec = LEVELS[level]
    rng = random.Random(seed)  # noqa: S311 - repeatable test data
    page = Image.new("RGB", PAGE, PAPER)
    draw = ImageDraw.Draw(page)
    value_boxes: list[tuple[int, int]] = []
    handwritten = 0
    y = layout.top
    for row in layout.rows:
        for cell in row.cells:
            if not cell.text:
                continue
            if cell.value and rng.random() < spec.handwriting_share:
                _handwritten(page, (cell.x, y), cell.text, cell.size + 4, rng)
                handwritten += 1
            else:
                draw.text(
                    (cell.x, y),
                    cell.text,
                    font=_font(BOLD if cell.bold else REGULAR, cell.size),
                    fill=INK,
                )
            if cell.value:
                value_boxes.append((cell.x + 60, y + cell.size // 2))
        if row.rule_below:
            draw.line((60, y + row.gap - 8, 1180, y + row.gap - 8), fill=(90, 90, 90), width=2)
        y += row.gap
    for box in layout.boxes:
        draw.rectangle(box, outline=(70, 70, 70), width=2)
    applied: dict[str, object] = {
        "level": level,
        "level_name": spec.name,
        "handwritten_values": handwritten,
    }
    if level > 0:
        _signature(page, (820, min(PAGE[1] - 160, y + 60)), rng)
    if spec.stamp:
        if spec.stamp == "margin":
            centre = (PAGE[0] - 170, PAGE[1] - 200)
        elif spec.stamp == "over_text" or not value_boxes:
            centre = (
                rng.randint(300, 900),
                rng.randint(layout.top + 100, max(layout.top + 101, y - 50)),
            )
        else:
            centre = rng.choice(value_boxes)
        _stamp(page, centre, stamp_words, rng)
        applied["stamp"] = spec.stamp
    if spec.paper_tint:
        page = ImageChops.multiply(page, Image.new("RGB", PAGE, (250, 244, 228)))
    if spec.contrast < 1.0:
        low = int(255 * (1 - spec.contrast) * 0.9)
        page = page.point(lambda v: low + v * (255 - low) // 255)
        applied["contrast"] = spec.contrast
    if spec.shadow:
        mask = Image.linear_gradient("L").rotate(90).resize(PAGE)  # dark on the left edge
        mask = mask.point(lambda v: int(255 - spec.shadow * 255 * ((255 - v) / 255) ** 3))
        page = ImageChops.multiply(page, Image.merge("RGB", (mask, mask, mask)))
        applied["shadow"] = spec.shadow
    for fold in range(spec.folds):
        page = _fold(page, horizontal=fold == 0, rng=rng)
    applied["folds"] = spec.folds
    if spec.skew_degrees:
        angle = rng.uniform(-spec.skew_degrees, spec.skew_degrees)
        page = page.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=(235, 235, 232))
        applied["skew_degrees"] = round(angle, 2)
    if spec.blur_radius:
        page = page.filter(ImageFilter.GaussianBlur(spec.blur_radius))
        applied["blur_radius"] = spec.blur_radius
    if spec.resolution < 1.0:
        small = page.resize(
            (int(PAGE[0] * spec.resolution), int(PAGE[1] * spec.resolution)),
            Image.Resampling.BILINEAR,
        )
        page = small.resize(PAGE, Image.Resampling.BILINEAR)
        applied["effective_dpi"] = round(150 * spec.resolution)
    if spec.noise:
        noise = Image.frombytes("L", PAGE, rng.randbytes(PAGE[0] * PAGE[1])).convert("RGB")
        page = Image.blend(page, noise, spec.noise)
        applied["noise"] = spec.noise
    if spec.jpeg_quality:
        out = io.BytesIO()
        page.save(out, "JPEG", quality=spec.jpeg_quality)
        page = Image.open(io.BytesIO(out.getvalue())).convert("RGB")
        applied["jpeg_quality"] = spec.jpeg_quality
    return page, applied


def _fold(page: Image.Image, horizontal: bool, rng: random.Random) -> Image.Image:
    """A crease: a dark line, a slightly darker half and a one- or two-pixel shift."""
    w, h = page.size
    at = int((h if horizontal else w) * rng.uniform(0.35, 0.65))
    box = (0, at, w, h) if horizontal else (at, 0, w, h)
    half = page.crop(box).point(lambda v: int(v * 0.94))
    shift = rng.choice((1, 2))
    page = page.copy()
    page.paste(half, (box[0] + (0 if horizontal else shift), box[1] + (shift if horizontal else 0)))
    draw = ImageDraw.Draw(page)
    line = (0, at, w, at) if horizontal else (at, 0, at, h)
    draw.line(line, fill=(150, 150, 145), width=3)
    return page


def scan_pdf(path: Path, pages: list[Image.Image]) -> None:
    """A PDF of page images only (no text layer): reading it needs OCR."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(
        path,
        "PDF",
        resolution=150,
        save_all=True,
        append_images=pages[1:],
        creationDate=_FIXED_DATE,
        modDate=_FIXED_DATE,
        title="scan",
        producer="datagen",
    )


def scan_bytes(pages: list[Image.Image]) -> bytes:
    out = io.BytesIO()
    pages[0].save(
        out,
        "PDF",
        resolution=150,
        save_all=True,
        append_images=pages[1:],
        creationDate=_FIXED_DATE,
        modDate=_FIXED_DATE,
        title="scan",
        producer="datagen",
    )
    return out.getvalue()
