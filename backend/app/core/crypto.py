"""Encryption at rest for connector credentials (Fernet: AES-CBC + HMAC).

The key is derived from JWT_SECRET, so there is no second secret to manage. Rotating JWT_SECRET makes
stored credentials unreadable; the connector then reports that its credential must be entered again.
"""
from __future__ import annotations

import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings


class SecretUnreadable(ValueError):
    pass


def _fernet() -> Fernet:
    key = HKDF(hashes.SHA256(), 32, salt=None, info=b"incidentpilot/integration-secrets").derive(get_settings().jwt_secret.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise SecretUnreadable("Stored credential cannot be decrypted (JWT_SECRET changed); delete and re-add this integration") from exc
