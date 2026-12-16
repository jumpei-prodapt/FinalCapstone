"""Download the local embedding model once: `make demo-warm` (W202, about 64 MB).

The model goes to FASTEMBED_CACHE_PATH, by default data/models/fastembed/ (git-ignored,
outside data/demo/, so a re-seed keeps it). `make demo` points the API at the same folder,
so the first document search in the demo does not download anything. Needs the network
once; embeds one fixed word and prints only the folder and the vector size.
"""

from __future__ import annotations

import os
import sys

from scripts.demo.launch import FASTEMBED_DIR


def main() -> int:
    os.environ.setdefault("FASTEMBED_CACHE_PATH", str(FASTEMBED_DIR))
    folder = os.environ["FASTEMBED_CACHE_PATH"]
    sys.stdout.write(f"demo-warm: loading the embedding model into {folder}\n")
    sys.stdout.flush()
    from app.llm.embeddings import LocalEmbedder

    try:
        [vector] = LocalEmbedder().embed(["warm-up"])
    except Exception as error:  # noqa: BLE001 - name the error class, never its text
        sys.stdout.write(f"demo-warm: failed ({type(error).__name__}); is the network up?\n")
        return 1
    sys.stdout.write(f"demo-warm: ready ({len(vector)} dimensions) in {folder}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
