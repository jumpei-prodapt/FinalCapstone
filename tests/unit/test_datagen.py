"""The synthetic data generator: deterministic, canary-only, labels kept apart.

CI has no dataset, so the generator runs on blank stand-in photos here.
"""

import json
import re
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

from app.schemas import POLICY_CLAUSE_PATTERN, ClaimForm
from scripts.datagen import photos
from scripts.datagen.build import build
from tests.support.forms import CANARIES, cl_30418_form

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
TEXT_SUFFIXES = {".json", ".eml", ".txt", ".md"}


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, dict[str, str]]:
    source = tmp_path_factory.mktemp("source")
    for entry in photos.SOURCES.values():
        path = source / entry.path
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (640, 640), (90, 90, 100)).save(path)
    out = tmp_path_factory.mktemp("out")
    return source, out, build(out, source)


def _json(root: Path, name: str) -> dict:
    return json.loads((root / name).read_text(encoding="utf-8"))


def test_two_runs_give_the_same_bytes(
    built: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    source, _out, first = built
    assert build(tmp_path, source) == first


def test_committed_text_fixtures_match_the_generator(
    built: tuple[Path, Path, dict[str, str]],
) -> None:
    _source, out, hashes = built
    committed = _json(FIXTURES, "manifest.json")
    assert set(committed) == set(hashes)
    for name in hashes:
        if Path(name).suffix in TEXT_SUFFIXES:
            assert (FIXTURES / name).read_bytes() == (out / name).read_bytes(), name


def test_json_form_is_accepted_and_matches_the_sample_claim() -> None:
    form = _json(FIXTURES, "claims/CL-30418/form.json")
    assert form == cl_30418_form()
    for path in FIXTURES.glob("claims/*/form.json"):
        ClaimForm.model_validate_json(path.read_text(encoding="utf-8"))


def test_forms_use_only_canary_values() -> None:
    known = {canary.value for canary in CANARIES}
    for path in FIXTURES.glob("claims/*/form.json"):
        form = json.loads(path.read_text(encoding="utf-8"))
        values = [form["policy_number"], form["vehicle_reg"], form["vin"]]
        values += [*form["claimant"].values(), *form["payee"].values()]
        assert set(values) <= known, path.parent.name


@pytest.mark.parametrize("name", ["email.eml", "transcript.txt"])
def test_free_text_carries_every_sensitive_class(name: str) -> None:
    text = (FIXTURES / "claims/CL-30418" / name).read_text(encoding="utf-8")
    present = {canary.data_class for canary in CANARIES if canary.value in text}
    assert present == {canary.data_class for canary in CANARIES}


def test_scan_has_page_images_and_no_text_layer() -> None:
    pages = PdfReader(FIXTURES / "claims/CL-30418/scan.pdf").pages
    assert len(pages) == 2
    for page in pages:
        assert not page.extract_text().strip()
        assert len(page.images) == 1


def test_labels_are_only_in_the_labels_folder() -> None:
    leaked = re.compile(r"gt_|fraud|inflated|photo_reuse|not_met|duplicate", re.IGNORECASE)
    for path in FIXTURES.rglob("*"):
        relative = path.relative_to(FIXTURES)
        if path.suffix in TEXT_SUFFIXES and relative.parts[0] not in {"labels", "manifest.json"}:
            assert not leaked.search(path.read_text(encoding="utf-8")), relative


def test_every_claim_has_both_labels() -> None:
    claims = {path.name for path in (FIXTURES / "claims").iterdir() if path.is_dir()}
    assert set(_json(FIXTURES, "labels/gt_fraud.json")) == claims
    assert set(_json(FIXTURES, "labels/gt_coverage.json")) == claims


def test_clauses_are_on_the_page_they_cite() -> None:
    wording = _json(FIXTURES, "policy/motor_package_2026_1.json")
    pages = [
        p.extract_text() for p in PdfReader(FIXTURES / "policy/motor_package_2026_1.pdf").pages
    ]
    assert len(pages) == wording["pages"]
    for clause in wording["clauses"]:
        assert re.fullmatch(POLICY_CLAUSE_PATTERN, clause["clause_code"])
        assert f"{clause['clause_code']}  {clause['title']}" in pages[clause["page_start"] - 1]
    assert any("flood" in clause["text"].lower() for clause in wording["clauses"])


def test_photos_have_plate_boxes_and_one_has_location_metadata() -> None:
    boxes = _json(FIXTURES, "labels/plate_boxes.json")
    images = {p.relative_to(FIXTURES).as_posix() for p in FIXTURES.rglob("*.jpg")}
    assert set(boxes) == images
    with_gps = []
    for name, (x0, y0, x1, y1) in boxes.items():
        with Image.open(FIXTURES / name) as image:
            assert 0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height, name
            if image.getexif().get_ifd(0x8825):
                with_gps.append(name)
    assert sorted(with_gps) == ["claims/CL-30418/photo_1.jpg", "claims/CL-30431/photo_1.jpg"]


def test_fixtures_stay_small() -> None:
    assert sum(p.stat().st_size for p in FIXTURES.rglob("*") if p.is_file()) < 4_000_000
