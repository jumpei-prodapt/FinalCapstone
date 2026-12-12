# Synthetic data generator (v1)

Needs the Roboflow dataset (see the top-level README). Everything is synthetic except the photos.

```bash
uv run python -m scripts.datagen                                # into data/synthetic/
uv run python -m scripts.datagen --out tests/fixtures/synthetic # refresh the committed fixtures
```

`--photos-source DIR` points at the dataset folder when it is not under `data/`.
Ground truth is in `labels/` only: never feed it to the application, prompts or retrieval.
`manifest.json` lists the SHA-256 of every file.
