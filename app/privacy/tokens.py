"""Deterministic tokenisation with an encrypted vault.

token = HMAC-SHA256(pepper, data_class + normalised value). The same account number gives
the same token on every claim, so fraud checks can match shared accounts and phones
without seeing them. The clear value is kept only in vault_entries, encrypted with Fernet.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re

from cryptography.fernet import Fernet
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models import VaultEntry

# Short, stable prefixes so a token says what kind of value it stands for.
CLASS_PREFIX = {
    "personal.name": "name",
    "personal.phone": "phone",
    "personal.email": "email",
    "personal.address": "addr",
    "personal.licence": "lic",
    "personal.pan": "pan",
    "personal.aadhaar": "aadhaar",
    "policy.number": "pol",
    "vehicle.plate": "plate",
    "vehicle.vin": "vin",
    "vehicle.engine": "eng",
    "financial.account": "acct",
    "financial.ifsc": "ifsc",
    "financial.upi": "upi",
    "health.diagnosis": "health",
    # Hospital identifiers (ADR-181): letters only, so a token keeps its three parts.
    "medical.uhid": "uhid",
    "medical.ip_number": "ipno",
    "medical.mlc_number": "mlc",
    "medical.registration": "mreg",
}
_TOKEN_CHARS = 20
_CLASS_OF_PREFIX = {prefix: data_class for data_class, prefix in CLASS_PREFIX.items()}


def class_of_token(token: str) -> str:
    """The data class a token stands for, read from its prefix ("tok_pan_..." -> PAN)."""
    parts = token.split("_")
    if len(parts) != 3 or parts[0] != "tok" or parts[1] not in _CLASS_OF_PREFIX:
        raise ValueError("not a token")
    return _CLASS_OF_PREFIX[parts[1]]


def normalise(data_class: str, value: str) -> str:
    """Canonical form, so formatting differences do not create different tokens."""
    text = value.strip()
    if data_class in {"personal.phone"}:
        return re.sub(r"\D", "", text)[-10:]
    if data_class in {"financial.account", "personal.aadhaar"}:
        return re.sub(r"\D", "", text)
    if data_class in {
        "vehicle.plate",
        "vehicle.vin",
        "vehicle.engine",
        "financial.ifsc",
        "personal.licence",
        "personal.pan",
        "policy.number",
        "medical.uhid",
        "medical.ip_number",
        "medical.mlc_number",
        "medical.registration",
    }:
        return re.sub(r"[^0-9A-Za-z]", "", text).upper()
    if data_class in {"personal.email", "financial.upi"}:
        return text.casefold()
    return " ".join(text.casefold().split())


class Tokenizer:
    def __init__(self, pepper: str, vault_key: str) -> None:
        self._pepper = pepper.encode()
        self._fernet = Fernet(vault_key.encode())

    def mac(self, payload: bytes) -> str:
        """Keyed hash for request fingerprints (an unkeyed hash of personal data is guessable)."""
        return hmac.new(self._pepper, payload, hashlib.sha256).hexdigest()

    def token_for(self, data_class: str, value: str) -> str:
        if data_class not in CLASS_PREFIX:
            raise ValueError(f"unknown data class {data_class!r}")
        message = f"{data_class}\x1f{normalise(data_class, value)}".encode()
        digest = hmac.new(self._pepper, message, hashlib.sha256).digest()
        body = base64.b32encode(digest).decode().rstrip("=").lower()[:_TOKEN_CHARS]
        return f"tok_{CLASS_PREFIX[data_class]}_{body}"

    def tokenise(self, session: Session, data_class: str, value: str) -> str:
        """Return the token and make sure the vault holds the encrypted value. Safe when two
        requests store the same value at once (insert-if-absent, not read-then-insert)."""
        token = self.token_for(data_class, value)
        if session.get(VaultEntry, token) is None:
            dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
            session.execute(
                dialect.insert(VaultEntry)
                .values(
                    token=token,
                    data_class=data_class,
                    ciphertext=self._fernet.encrypt(value.strip().encode()),
                )
                .on_conflict_do_nothing(index_elements=["token"])
            )
        return token

    def reveal(self, session: Session, token: str) -> str:
        """Clear value for an entitled, audited unmask in the UI. Callers must audit it."""
        entry = session.get(VaultEntry, token)
        if entry is None:
            raise KeyError("unknown token")
        return self._fernet.decrypt(entry.ciphertext).decode()
