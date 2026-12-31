"""Use cases: the privacy choices of a user. Everything is off until the user turns it on."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.db import transaction
from moodmusic_api.core.errors import ConsentRequiredError, UnauthenticatedError
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.identity import repository
from moodmusic_api.modules.identity.repository import ConsentRecord, User
from moodmusic_api.modules.privacy.audit import AuditAction, AuditLog

# Change this when the wording of a choice changes in a way that matters.
POLICY_VERSION = "privacy-2026-12"
_CHANGES_PER_USER = Limit("consent-user", 30, 60)


class ConsentPurpose(StrEnum):
    """The purposes users are asked about today (SECURITY_AND_PRIVACY.md section 5.1)."""

    MOOD_TRACKING = "mood_tracking"
    WELLBEING_INSIGHTS = "wellbeing_insights"
    PRODUCT_ANALYTICS = "product_analytics"


@dataclass(frozen=True, slots=True)
class ConsentState:
    purpose: ConsentPurpose
    granted: bool
    decided_at: datetime | None  # None: never asked, which counts as no
    delete_after: datetime | None = None  # when what was saved with this consent is deleted


class Withdrawal(Protocol):
    """What follows when the consent to keep check-ins is taken back, or given again."""

    async def schedule(self, conn: AsyncConnection, user_id: UUID) -> None: ...

    async def cancel(self, conn: AsyncConnection, user_id: UUID) -> None: ...

    async def due(self, conn: AsyncConnection, user_id: UUID) -> datetime | None: ...


class ConsentService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        audit: AuditLog,
        withdrawal: Withdrawal,
        limiter: RateLimiter,
    ) -> None:
        self._engine = engine
        self._audit = audit
        self._withdrawal = withdrawal
        self._limiter = limiter

    async def current(self, user_id: UUID) -> list[ConsentState]:
        async with transaction(self._engine) as conn:
            await _active_user(conn, user_id)
            return await self._current(conn, user_id)

    async def require(self, conn: AsyncConnection, user_id: UUID, purpose: ConsentPurpose) -> None:
        """For the caller's transaction: a withdrawal at the same time waits until it is done."""
        await _active_user(conn, user_id, lock=True)
        last = (await repository.current_consents(conn, user_id)).get(purpose.value)
        if last is None or not last.granted:
            raise ConsentRequiredError(
                f"This needs the '{purpose.value}' consent, which is off.", purpose=purpose.value
            )

    async def choose(self, user_id: UUID, purpose: ConsentPurpose, granted: bool) -> ConsentState:
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            await _active_user(conn, user_id, lock=True)
            await self._record(conn, user_id, {purpose: granted}, source="settings")
            states = await self._current(conn, user_id)
        return next(state for state in states if state.purpose == purpose)

    async def finish_onboarding(
        self, user_id: UUID, choices: Mapping[ConsentPurpose, bool]
    ) -> User:
        """Record every answer of the welcome screen, also each no."""
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            await _active_user(conn, user_id, lock=True)
            await self._record(conn, user_id, choices, source="onboarding")
            await repository.complete_onboarding(conn, user_id)
            return await _active_user(conn, user_id)

    async def history(self, user_id: UUID) -> list[ConsentRecord]:
        async with transaction(self._engine) as conn:
            return await repository.list_consents(conn, user_id)

    async def _record(
        self,
        conn: AsyncConnection,
        user_id: UUID,
        choices: Mapping[ConsentPurpose, bool],
        *,
        source: str,
    ) -> None:
        known = await repository.current_consents(conn, user_id)
        for purpose, granted in choices.items():
            last = known.get(purpose.value)
            if last and (last.granted, last.policy_version) == (granted, POLICY_VERSION):
                continue
            await repository.add_consent(
                conn,
                {
                    "user_id": user_id,
                    "purpose": purpose.value,
                    "granted": granted,
                    "policy_version": POLICY_VERSION,
                    "source": source,
                },
            )
            await self._audit.record(conn, AuditAction.CONSENT_CHANGED, user_id)
            if purpose is ConsentPurpose.MOOD_TRACKING:
                if granted:
                    await self._withdrawal.cancel(conn, user_id)
                elif last and last.granted:
                    await self._withdrawal.schedule(conn, user_id)

    async def _current(self, conn: AsyncConnection, user_id: UUID) -> list[ConsentState]:
        known = await repository.current_consents(conn, user_id)
        checkins_due = await self._withdrawal.due(conn, user_id)
        states = []
        for purpose in ConsentPurpose:
            last = known.get(purpose.value)
            states.append(
                ConsentState(
                    purpose=purpose,
                    granted=last.granted if last else False,
                    decided_at=last.decided_at if last else None,
                    delete_after=checkins_due if purpose is ConsentPurpose.MOOD_TRACKING else None,
                )
            )
        return states


async def _active_user(conn: AsyncConnection, user_id: UUID, *, lock: bool = False) -> User:
    user = await repository.get_user(conn, user_id, lock=lock)
    if user is None or user.status != "active":
        raise UnauthenticatedError("This account no longer exists.")
    return user
