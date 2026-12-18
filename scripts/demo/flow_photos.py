"""Make the photos of the demo's business-flow claims: `python -m scripts.demo.flow_photos`.

Public photos of Car Damages Kaggle v1 (CC BY 4.0, scripts/demo/flow/ATTRIBUTION.md): two
from evidence/datagen-v2/sample/photos, the others from the dataset's valid split (a local
download, `--dataset`), with the synthetic test plate painted on the plate holder, as data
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
# The dataset as Roboflow exports it (git-ignored; the main checkout's data/ folder).
DATASET = ROOT / "data" / "Car Damages Kaggle.v1i.coco-segmentation" / "valid"
FLOW_DIR = Path(__file__).resolve().parent / "flow"
# output name: (source photo, plate centre, plate width, tilt in degrees anticlockwise)
PHOTOS = {
    "front_collision.jpg": ("CL-300043_1.jpg", (70, 365), 90, -10.0),
    "rear_hatchback.jpg": ("CL-100052_1.jpg", (77, 288), 60, 10.0),
}
# From the dataset's valid split, by file name prefix (the rest is Roboflow's hash).
DATASET_PHOTOS = {
    "rear_saloon.jpg": ("Car-damages-1170_png", (150, 310), 90, -15.0),
    # Not Car-damages-1243: the batch's CL-30613 holds that picture (photo_reuse).
    "rear_corner_crushed.jpg": ("Car-damages-634_png", (150, 300), 80, -5.0),
    "front_corner_scrape.jpg": ("Car-damages-1340_jpg", (545, 395), 80, 15.0),
    "front_bumper_torn.jpg": ("Car-damages-1203_png", (95, 405), 70, 15.0),
}


def _source(name: str, dataset: Path) -> Path:
    if name in PHOTOS:
        return SAMPLE / PHOTOS[name][0]
    [path] = sorted(dataset.glob(DATASET_PHOTOS[name][0] + ".rf.*.jpg"))
    return path


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(prog="flow_photos")
    parser.add_argument("--dataset", type=Path, default=DATASET, help="the valid split")
    args = parser.parse_args(argv)
    plate_text = load_canaries()["vehicle.plate"][0]
    for name, (_source_name, centre, width, tilt) in {**PHOTOS, **DATASET_PHOTOS}.items():
        with Image.open(_source(name, args.dataset)) as opened:
            photo = opened.convert("RGB")
        plate = _plate(plate_text, width).rotate(
            tilt, expand=True, resample=Image.Resampling.BICUBIC
        )
        photo.paste(plate, (centre[0] - plate.width // 2, centre[1] - plate.height // 2), plate)
        save(photo, FLOW_DIR / name)
        print(f"wrote {name}")  # noqa: T201 - a command-line tool reports its steps


if __name__ == "__main__":
    main()
