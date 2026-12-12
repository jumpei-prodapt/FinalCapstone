"""What the system has stored, as text for the leak scanner: every row of every table and
every file under the test's directory (the app's working directory during the test).

Vector rows, chunk text and chunk metadata are rows like any other, so this also covers
the vector store (ADR-004). On SQLite the database file itself is read raw, so even freed
pages are seen.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import MetaData, select

if TYPE_CHECKING:
    from app.db import Database


def _cell_text(value: object) -> str:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("latin-1")  # raw bytes, so clear text inside is seen
    return repr(value)


def storage_texts(db: Database, root: Path) -> list[tuple[str, str]]:
    texts = []
    metadata = MetaData()
    metadata.reflect(db.engine)
    with db.engine.connect() as connection:
        for table in metadata.sorted_tables:
            for row in connection.execute(select(table)):
                texts.append((f"db:{table.name}", " ".join(_cell_text(v) for v in row)))
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        texts.append((f"file:{path.relative_to(root)}", path.read_bytes().decode("latin-1")))
    return texts
