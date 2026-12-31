"""Encryption of single database fields (SECURITY_AND_PRIVACY.md section 6)."""

from __future__ import annotations

import hashlib
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from moodmusic_api.core.config import Settings

_NONCE_BYTES = 12


class FieldCipher:
    """AES-256-GCM. Writes with the current key and also reads with the previous one.

    `context` names the row and its owner, so a ciphertext copied to another row does not open.
    """

    def __init__(self, key: str | None, previous_key: str | None = None) -> None:
        self._current_id = _key_id(key) if key else None
        self._keys = {_key_id(secret): _derive(secret) for secret in (key, previous_key) if secret}

    @classmethod
    def from_settings(cls, settings: Settings) -> FieldCipher:
        key, previous = settings.notes_key, settings.notes_previous_key
        return cls(
            key.get_secret_value() if key else None,
            previous.get_secret_value() if previous else None,
        )

    @property
    def can_encrypt(self) -> bool:
        return self._current_id is not None

    def encrypt(self, text: str, context: str) -> tuple[bytes, str]:
        """The ciphertext, and the ID of the key it needs."""
        if self._current_id is None:
            raise RuntimeError("no encryption key is configured")
        nonce = secrets.token_bytes(_NONCE_BYTES)
        sealed = self._keys[self._current_id].encrypt(nonce, text.encode(), context.encode())
        return nonce + sealed, self._current_id

    def decrypt(self, ciphertext: bytes, key_id: str, context: str) -> str | None:
        """None if the key is gone or the ciphertext does not belong here."""
        key = self._keys.get(key_id)
        if key is None:
            return None
        nonce, sealed = ciphertext[:_NONCE_BYTES], ciphertext[_NONCE_BYTES:]
        try:
            return key.decrypt(nonce, sealed, context.encode()).decode()
        except InvalidTag:
            return None


def _derive(secret: str) -> AESGCM:
    kdf = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"moodmusic field encryption v1")
    return AESGCM(kdf.derive(secret.encode()))


def _key_id(secret: str) -> str:
    return hashlib.sha256(b"field-kid:" + secret.encode()).hexdigest()[:12]
