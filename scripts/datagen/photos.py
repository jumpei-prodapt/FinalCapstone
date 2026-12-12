"""Damage photos: dataset images with a synthetic number plate and its ground-truth box."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import reportlab
from PIL import Image, ImageDraw, ImageFont

FONT_FILE = Path(reportlab.__file__).parent / "fonts" / "VeraBd.ttf"

DATASET = "Car Damages Kaggle v1 (AI Proyect, Roboflow Universe), CC BY 4.0"
DATASET_URL = "https://universe.roboflow.com/ai-proyect/car-damages-kaggle"


@dataclass(frozen=True)
class Source:
    path: str  # relative to the dataset folder
    plate_centre: tuple[int, int]
    plate_width: int
    tilt: float  # degrees, anticlockwise


def _source(
    split: str, number: int, digest: str, centre: tuple[int, int], width: int, tilt: float
) -> Source:
    return Source(f"{split}/Car-damages-{number}_png.rf.{digest}.jpg", centre, width, tilt)


SOURCES = {
    "rear_left": _source("train", 635, "60cef7a57c7965cfea5cc7dc889015cd", (476, 330), 62, 14),
    "rear_right": _source("valid", 645, "15e09dd9719e93d629720ec321c55306", (150, 325), 70, -16),
    "rear_estate": _source("valid", 772, "", (320, 420), 120, 0),
    "other_a": _source("valid", 616, "", (170, 330), 70, -8),
    "other_b": _source("valid", 1073, "", (135, 175), 90, -14),
    "other_c": _source("valid", 1243, "", (540, 340), 60, -10),
    "other_d": _source("valid", 303, "", (130, 340), 126, -21),
}


def resolve(source_dir: Path, source: Source) -> Path:
    """The dataset file. Entries without a digest match the single copy of a valid image."""
    path = source_dir / source.path
    if path.is_file():
        return path
    stem = Path(source.path).name.split(".rf.")[0]
    matches = sorted((source_dir / source.path).parent.glob(f"{stem}.rf.*.jpg"))
    if not matches:
        raise FileNotFoundError(f"dataset image not found: {source.path}")
    return matches[0]


def _plate(text: str, width: int) -> Image.Image:
    """A two-line rear plate, drawn large and scaled down."""
    words = text.split()
    lines = [" ".join(words[:2]), " ".join(words[2:])]
    plate = Image.new("RGBA", (400, 240), (245, 245, 240, 255))
    draw = ImageDraw.Draw(plate)
    draw.rectangle((0, 0, 399, 239), outline=(20, 20, 20, 255), width=10)
    font = ImageFont.truetype(str(FONT_FILE), 88)
    for index, line in enumerate(lines):
        draw.text((200, 68 + index * 104), line, font=font, fill=(15, 15, 15, 255), anchor="mm")
    return plate.resize((width, width * 240 // 400), Image.Resampling.LANCZOS)


def with_plate(source_dir: Path, key: str, plate_text: str) -> tuple[Image.Image, list[int]]:
    """The photo with a plate painted on it, and the plate box [x0, y0, x1, y1]."""
    source = SOURCES[key]
    with Image.open(resolve(source_dir, source)) as opened:
        photo = opened.convert("RGB")
    plate = _plate(plate_text, source.plate_width).rotate(
        source.tilt, expand=True, resample=Image.Resampling.BICUBIC
    )
    x = source.plate_centre[0] - plate.width // 2
    y = source.plate_centre[1] - plate.height // 2
    photo.paste(plate, (x, y), plate)
    return photo, [x, y, x + plate.width, y + plate.height]


def close_up(
    photo: Image.Image, box: list[int], region: tuple[int, int, int, int]
) -> tuple[Image.Image, list[int]]:
    """A square crop scaled back to the photo size, with the plate box moved to match."""
    x0, y0, x1, _y1 = region
    scale = photo.width / (x1 - x0)
    cropped = photo.crop(region).resize(photo.size, Image.Resampling.LANCZOS)
    moved = [
        round((box[0] - x0) * scale),
        round((box[1] - y0) * scale),
        round((box[2] - x0) * scale),
        round((box[3] - y0) * scale),
    ]
    return cropped, moved


def gps_exif() -> Image.Exif:
    """Synthetic camera metadata with a location (Adyar, Chennai), for Exif removal tests."""
    exif = Image.Exif()
    exif[0x010F] = "SyntheticCam"
    exif[0x0110] = "Model S1"
    exif[0x0132] = "2026:12:01 18:42:10"
    exif[0x8825] = {
        1: "N",
        2: (13.0, 0.0, 24.0),
        3: "E",
        4: (80.0, 15.0, 25.0),
    }
    return exif


def save(image: Image.Image, path: Path, quality: int = 88, exif: Image.Exif | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exif is None:
        image.save(path, "JPEG", quality=quality)
    else:
        image.save(path, "JPEG", quality=quality, exif=exif)
