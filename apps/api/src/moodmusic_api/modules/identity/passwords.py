"""Password rules and Argon2id hashing (SECURITY_AND_PRIVACY.md section 3)."""

from __future__ import annotations

import asyncio
import gzip
import secrets
import unicodedata
from functools import lru_cache
from importlib.resources import files

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.profiles import RFC_9106_LOW_MEMORY

MIN_LENGTH = 12
MAX_LENGTH = 128
_MIN_LOCAL_PART = 3  # a shorter one appears in most passwords by chance


def password_problem(password: str, email: str) -> tuple[str, str] | None:
    """A code and a message for the user, or None if the password is acceptable."""
    lowered = _normalise(password).lower()
    local_part = email.partition("@")[0].lower()
    if len(local_part) >= _MIN_LOCAL_PART and local_part in lowered:
        return "password_contains_email", "Leave your email name out of the password."
    # "Password2026!" is as guessable as "password", so padding around a common one is ignored
    # when it is at most half of the whole.
    core = lowered.strip("0123456789 !?.,;:@#$%^&*()-_=+")
    if lowered in _common_passwords() or (
        2 * len(core) >= len(lowered) and core in _common_passwords()
    ):
        return "password_too_common", "This password is too easy to guess. Try a few random words."
    return None


@lru_cache(maxsize=1)
def _common_passwords() -> frozenset[str]:
    data = files("moodmusic_api.modules.identity").joinpath("data/common-passwords.txt.gz")
    return frozenset(gzip.decompress(data.read_bytes()).decode().split())


def _normalise(password: str) -> str:
    """The same characters typed on different keyboards must give the same bytes."""
    return unicodedata.normalize("NFKC", password)


class Passwords:
    """Hashes off the event loop, a few at a time: each one uses 64 MiB."""

    def __init__(self, hasher: PasswordHasher | None = None, *, max_parallel: int = 4) -> None:
        self._hasher = hasher or PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)
        self._slots = asyncio.Semaphore(max_parallel)
        self._dummy_hash: str | None = None

    async def hash(self, password: str) -> str:
        async with self._slots:
            return await asyncio.to_thread(self._hasher.hash, _normalise(password))

    async def verify(self, password_hash: str | None, password: str) -> bool:
        """Without a hash (unknown email) this takes as long as a real check, then fails."""
        if password_hash is None:
            if self._dummy_hash is None:
                self._dummy_hash = await self.hash(secrets.token_urlsafe())
            await self._matches(self._dummy_hash, password)
            return False
        return await self._matches(password_hash, password)

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)

    async def _matches(self, password_hash: str, password: str) -> bool:
        async with self._slots:
            try:
                return await asyncio.to_thread(
                    self._hasher.verify, password_hash, _normalise(password)
                )
            except (VerificationError, InvalidHashError):
                return False
