"""Short-lived access tokens (JWT, ADR-006) and the keys behind them."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pydantic import SecretStr

from moodmusic_api.core.config import Settings
from moodmusic_api.core.errors import UnauthenticatedError

ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
_ALGORITHM = "HS256"
_ISSUER = "moodmusic-api"
_AUDIENCE = "moodmusic-web"


@dataclass(frozen=True, slots=True)
class Principal:
    """Who is calling, as stated by a valid access token."""

    user_id: UUID
    session_id: UUID
    role: str


class AccessTokens:
    """Signs with the current key and also accepts the previous one during a rotation."""

    def __init__(self, signing_key: str, previous_key: str | None = None) -> None:
        self._signing_kid = _key_id(signing_key)
        self._keys = {self._signing_kid: signing_key}
        if previous_key is not None:
            self._keys.setdefault(_key_id(previous_key), previous_key)

    @classmethod
    def from_settings(cls, settings: Settings) -> AccessTokens:
        previous = settings.jwt_previous_secret
        return cls(
            _secret_or_random(settings.jwt_secret),
            previous.get_secret_value() if previous else None,
        )

    def issue(self, principal: Principal) -> str:
        now = datetime.now(UTC)
        claims = {
            "sub": str(principal.user_id),
            "sid": str(principal.session_id),
            "role": principal.role,
            "iss": _ISSUER,
            "aud": _AUDIENCE,
            "iat": now,
            "exp": now + ACCESS_TOKEN_LIFETIME,
        }
        return jwt.encode(
            claims,
            self._keys[self._signing_kid],
            algorithm=_ALGORITHM,
            headers={"kid": self._signing_kid},
        )

    def verify(self, token: str) -> Principal:
        try:
            key = self._keys[str(jwt.get_unverified_header(token).get("kid"))]
            claims = jwt.decode(
                token,
                key,
                algorithms=[_ALGORITHM],
                issuer=_ISSUER,
                audience=_AUDIENCE,
                options={"require": ["sub", "sid", "role", "iss", "aud", "iat", "exp"]},
            )
            return Principal(UUID(claims["sub"]), UUID(claims["sid"]), str(claims["role"]))
        except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
            raise UnauthenticatedError("The access token is invalid or has expired.") from exc


class Pseudonyms:
    """Keyed references to users, for records that outlive the account (audit events)."""

    def __init__(self, key: str) -> None:
        self._key = key.encode()

    @classmethod
    def from_settings(cls, settings: Settings) -> Pseudonyms:
        return cls(_secret_or_random(settings.pseudonym_key))

    def of(self, user_id: UUID) -> str:
        return hmac.new(self._key, user_id.bytes, hashlib.sha256).hexdigest()


def _secret_or_random(secret: SecretStr | None) -> str:
    # Only local development gets here without a secret (Settings enforces it elsewhere). After a
    # restart, browsers get a new access token through their refresh cookie.
    return secret.get_secret_value() if secret else secrets.token_urlsafe(48)


def _key_id(key: str) -> str:
    return hashlib.sha256(b"kid:" + key.encode()).hexdigest()[:12]
