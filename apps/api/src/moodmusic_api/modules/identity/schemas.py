from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from moodmusic_api.core.access_tokens import ACCESS_TOKEN_LIFETIME
from moodmusic_api.modules.identity.passwords import MAX_LENGTH, MIN_LENGTH
from moodmusic_api.modules.identity.repository import User
from moodmusic_api.modules.identity.service import SignedIn

Email = Annotated[EmailStr, Field(max_length=254)]


@lru_cache(maxsize=1)
def _timezones() -> frozenset[str]:
    return frozenset(available_timezones())


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: Annotated[str, Field(min_length=MIN_LENGTH, max_length=MAX_LENGTH)]
    display_name: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00-\x1f\x7f]+$"
            ),
        ]
        | None
    ) = None
    timezone: Annotated[str, Field(max_length=64, description="IANA name")] = "UTC"
    age_confirmed: Annotated[Literal[True], Field(description="The user is 18 or older")]

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        if value not in _timezones():
            raise ValueError("unknown time zone")
        return value


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: Annotated[str, Field(min_length=1, max_length=MAX_LENGTH)]


class UserResponse(BaseModel):
    id: UUID
    email: str
    display_name: str | None
    timezone: str
    onboarding_completed: bool

    @classmethod
    def of(cls, user: User) -> UserResponse:
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            timezone=user.timezone,
            onboarding_completed=user.onboarding_completed,
        )


class SessionResponse(BaseModel):
    user: UserResponse
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105  # a scheme name, not a secret
    expires_in: int

    @classmethod
    def of(cls, signed_in: SignedIn) -> SessionResponse:
        return cls(
            user=UserResponse.of(signed_in.user),
            access_token=signed_in.access_token,
            expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
        )
