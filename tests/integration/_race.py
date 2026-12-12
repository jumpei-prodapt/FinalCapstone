"""Deterministic interleaving for race tests.

A hook runs a second action just before a chosen SQL statement of a first request, usually
its first write, so the first request acts on what it read before the second one landed.
Use with SQLite only: reads take no locks there, so the interleaving is possible. On
PostgreSQL the claim row lock would make the second action wait (and the single-threaded
hook would deadlock); threaded PostgreSQL tests are tracked in docs/weaknesses.md W2.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event

from app.db import Database


def first_write(statement: str) -> bool:
    return statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))


def containing(needle: str) -> Callable[[str], bool]:
    return lambda statement: needle in statement


@contextmanager
def before_statement(
    db: Database, matches: Callable[[str], bool], action: Callable[[], None]
) -> Iterator[None]:
    """Run action once, just before the first SQL statement that matches."""
    fired = False

    def hook(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        nonlocal fired
        if not fired and matches(statement):
            fired = True
            action()

    event.listen(db.engine, "before_cursor_execute", hook)
    try:
        yield
    finally:
        event.remove(db.engine, "before_cursor_execute", hook)
