"""Make the photos of the demo's business-flow claims: `python -m scripts.demo.flow_photos`.

Three public photos (evidence/datagen-v2/sample/photos, CC BY 4.0, scripts/demo/flow/
ATTRIBUTION.md) with the synthetic test plate painted on the plate holder, as data
generator v1 does (scripts/datagen/photos.py). Without a plate the plate detector cannot
vouch for the photo and the damage stage holds it (`image_detection_uncertain`, ADR-160);
with one, intake blurs it before any model sees the photo. The plate is the canary
`vehicle.plate`, so a leak scan finds it if it is ever sent unblurred.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from scripts.datagen.common import load_canaries
from scripts.datagen.photos import _plate, save

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "evidence" / "datagen-v2" / "sample" / "photos"
FLOW_DIR = Path(__file__).resolve().parent / "flow"
# output name: (source photo, plate centre, plate width, tilt in degrees anticlockwise)
PHOTOS = {
    "parking.jpg": ("CL-100051_1.jpg", (65, 321), 112, -16.0),
    "front_collision.jpg": ("CL-300043_1.jpg", (70, 365), 90, -10.0),
    "rear_hatchback.jpg": ("CL-100052_1.jpg", (77, 288), 60, 10.0),
}


def main() -> None:
    plate_text = load_canaries()["vehicle.plate"][0]
    for name, (source, centre, width, tilt) in PHOTOS.items():
        with Image.open(SAMPLE / source) as opened:
            photo = opened.convert("RGB")
        plate = _plate(plate_text, width).rotate(
            tilt, expand=True, resample=Image.Resampling.BICUBIC
        )
        photo.paste(plate, (centre[0] - plate.width // 2, centre[1] - plate.height // 2), plate)
        save(photo, FLOW_DIR / name)
        print(f"wrote {name}")  # noqa: T201 - a command-line tool reports its steps


if __name__ == "__main__":
    main()
