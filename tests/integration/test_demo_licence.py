"""The seed can never replay an incomplete or stand-in supplementary recording."""

from pathlib import Path

from scripts.demo import recorded


def test_validate_both_seed_recordings(tmp_path: Path) -> None:
    path = tmp_path / "recording.json"
    replies = {"key": {"reply": "synthetic"}}
    for extra in ({"model": "stand-in", "complete": True}, {"model": "m", "complete": False}):
        for key in ("additional_seed_recording", "investigation_recording"):
            meta = {"model": "m", "complete": True, key: extra}
            recorded.save(replies, meta, path)
            assert recorded.load(path) == {}
