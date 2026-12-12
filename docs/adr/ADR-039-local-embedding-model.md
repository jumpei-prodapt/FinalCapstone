---
id: ADR-039
title: Local embeddings use BAAI/bge-small-en-v1.5 (MIT, 384 dimensions) through fastembed on ONNX Runtime, loaded on first use, with library telemetry off
importance: high
criteria: [external_commitment]
decided_by: human
status: accepted
approved_in: Owner in chat in the I3 llm-gateway session on 2026-12-12 ("fastembed + bge-small", as recommended)
date: 2026-12-12
sources:
  - docs/adr/ADR-004-local-ocr-and-embeddings.md (local model, 384 dimensions, choice recorded in its own ADR after running it)
  - "command: uv pip install --dry-run fastembed openai (Python 3.13, 2026-12-12): 38 packages, fastembed 0.9.1, onnxruntime 1.32.0, openai 3.68.0; also resolves with --python-platform x86_64-manylinux_2_28 (the CI runner)"
  - "command: uv pip install --dry-run sentence-transformers (2026-12-12): 47 packages with torch 2.15.0 on macOS; on x86_64-manylinux_2_28, 51 packages including nvidia-cublas, nvidia-cudnn-cu13 and other CUDA wheels"
  - "command: python -c 'import importlib.metadata as m; print(m.metadata(\"fastembed\")[\"License-Expression\"])' and the same for onnxruntime, openai, tokenizers, huggingface-hub (Apache-2.0, MIT, Apache-2.0, Apache-2.0, Apache-2.0; 2026-12-12)"
  - "command: TextEmbedding.list_supported_models() in fastembed 0.9.1: BAAI/bge-small-en-v1.5 dim 384, license mit, 0.067 GB, source Qdrant/bge-small-en-v1.5-onnx-Q; sentence-transformers/all-MiniLM-L6-v2 dim 384, license apache-2.0, 0.09 GB"
  - "command: scratch script on the owner's Mac (arm64, 2026-12-12): first load 36.5 s including the download (64 MB on disk), later load 0.09 s, 2 short texts embedded in 16 ms, 384 float32 numbers per text, unit length; the download needed HF_HUB_DISABLE_XET=1 behind the sandbox proxy"
  - "command: python -c 'import onnxruntime' prints a warning from telemetry_1ds.cc; onnxruntime.disable_telemetry_events() exists in 1.32.0; no outbound connection was attempted in the sandboxed run (no sandbox violation reported)"
revisit_when: Search quality on the evaluation set is too low, a non-English channel arrives, the model files cannot be fetched in the demo environment, or ONNX Runtime changes its telemetry
---

## Context

ADR-004 fixed local embeddings with 384 dimensions and left the model and library to be
chosen after running them. The choice commits the project to a library, a model licence
and a download source, so it is high under `external_commitment`. CI never loads the model
(tests use a fake, ADR-003); the demo and the evaluation do.

## Options

1. **fastembed with BAAI/bge-small-en-v1.5 (recommended).** ONNX Runtime, no torch. MIT
   model, Apache/MIT libraries, 38 packages together with the OpenAI SDK, about 67 MB of
   model files. Measured on the owner's Mac: 0.09 s to load once downloaded, 16 ms for two
   short texts.
2. fastembed with sentence-transformers/all-MiniLM-L6-v2. Same libraries, Apache-2.0,
   about 90 MB. Commonly reported as slightly weaker than bge-small on English retrieval
   (not measured here).
3. sentence-transformers with torch. The reference implementation, but 51 packages on
   Linux including CUDA wheels: a much heavier demo image and lock file for no gain at
   this size.

## Decision

Option 1, as the owner approved. `app/llm/embeddings.LocalEmbedder` loads the model on
its first call under a lock, from `FASTEMBED_CACHE_PATH` when set. Before loading it sets
`HF_HUB_DISABLE_TELEMETRY=1` and calls `onnxruntime.disable_telemetry_events()`. Every
text it receives has passed the gateway's checks; vectors are checked for count, length
384 and finite numbers. The model version stored beside each vector is
`fastembed:BAAI/bge-small-en-v1.5`.

## Consequences

- The demo needs the model files once (download from Hugging Face, about 64 MB on disk);
  behind a strict proxy set `HF_HUB_DISABLE_XET=1`, or pre-fill the cache in the image.
- The OpenAI SDK and fastembed are runtime dependencies of `make check`'s environment even
  though CI uses neither (176 MB for a virtual environment holding only these two and
  their dependencies, measured with du -sh).
- Search quality is unmeasured; it is an item of the evaluation (PLAN.md 7.2).
