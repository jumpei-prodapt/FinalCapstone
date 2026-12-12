"""Staff accounts and bearer tokens (a stand-in for SSO in the prototype).

Only a hash of each token is stored. The user is re-read on every request, so revoking a
user stops access at once, including through tokens that are already issued.
"""

from __future__ import annotations

import hashlib
import secrets

from sqlalchemy import select

from app.db import Database
from app.domain import Role
from app.models import User


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_user(db: Database, username: str, role: str) -> str:
    """Create a user and return a new bearer token (shown once, stored only as a hash)."""
    Role(role)  # unknown roles fail here
    token = secrets.token_urlsafe(32)
    with db.session() as session:
        session.add(User(username=username, role=role, token_hash=hash_token(token), active=True))
    return token


def revoke_user(db: Database, username: str) -> None:
    with db.session() as session:
        user = session.scalars(select(User).where(User.username == username)).one()
        user.active = False


def find_by_token(db: Database, token: str) -> User | None:
    with db.session() as session:
        return session.scalars(select(User).where(User.token_hash == hash_token(token))).first()
