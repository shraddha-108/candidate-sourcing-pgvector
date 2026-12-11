"""Encryption and hashing of candidate phone numbers and emails.

* encrypt / decrypt: AES-256-GCM. The stored bytes are  version (1 byte) + nonce (12) + ciphertext.
  Version 1 uses CONTACT_ENCRYPTION_KEY from .env (development). Before real clients this
  moves to an AWS KMS data key; the version byte lets old and new values live side by side.
* contact_hash: HMAC-SHA256 with CONTACT_HASH_KEY, so the database can find "who has this
  phone/email" without ever storing it readable. The same value always gives the same hash.

Generate both keys once with:  python -m scripts.generate_contact_keys
Losing CONTACT_ENCRYPTION_KEY means stored phones/emails can no longer be read.
"""

import base64
import hashlib
import hmac
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

_VERSION_ENV_KEY = b"\x01"


def _key(value: str | None, name: str) -> bytes:
    if not value:
        raise RuntimeError(f"{name} is not set in backend/.env (run: python -m scripts.generate_contact_keys)")
    key = base64.b64decode(value)
    if len(key) != 32:
        raise RuntimeError(f"{name} must be 32 bytes, base64-encoded")
    return key


@lru_cache
def _aes() -> AESGCM:
    return AESGCM(_key(get_settings().contact_encryption_key, "CONTACT_ENCRYPTION_KEY"))


@lru_cache
def _hash_key() -> bytes:
    return _key(get_settings().contact_hash_key, "CONTACT_HASH_KEY")


def encrypt(plain: str) -> bytes:
    nonce = os.urandom(12)
    return _VERSION_ENV_KEY + nonce + _aes().encrypt(nonce, plain.encode("utf-8"), None)


def decrypt(stored: bytes) -> str:
    stored = bytes(stored)
    if stored[:1] != _VERSION_ENV_KEY:
        raise ValueError("Unknown contact encryption version")
    nonce, ciphertext = stored[1:13], stored[13:]
    return _aes().decrypt(nonce, ciphertext, None).decode("utf-8")


def contact_hash(kind: str, normalized_value: str) -> str:
    """kind is 'phone' or 'email'; the value must already be normalized (+91..., lower-case email)."""
    message = f"{kind}:{normalized_value}".encode("utf-8")
    return hmac.new(_hash_key(), message, hashlib.sha256).hexdigest()


def new_key() -> str:
    """A fresh random 32-byte key, base64-encoded, for .env."""
    return base64.b64encode(os.urandom(32)).decode("ascii")
