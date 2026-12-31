"""Use cases: take your data with you, delete your account, change your mind."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine

from moodmusic_api.core.access_tokens import Pseudonyms
from moodmusic_api.core.db import transaction
from moodmusic_api.core.logging import get_logger
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.feedback.service import OwnRating
from moodmusic_api.modules.identity.consents import ConsentService
from moodmusic_api.modules.identity.service import Client, IdentityService, SignedIn
from moodmusic_api.modules.playback.history import PlayExport
from moodmusic_api.modules.privacy import repository
from moodmusic_api.modules.privacy.audit import AuditAction, AuditLog
from moodmusic_api.modules.privacy.schemas import AccountExport

_EXPORT_PER_USER = Limit("export-user", 3, 24 * 3600)
_PURGE_EVERY_SECONDS = 3600

log = get_logger(__name__)


class Plays(Protocol):
    async def export(self, user_id: UUID) -> list[PlayExport]: ...


class Ratings(Protocol):
    async def list_own(self, user_id: UUID) -> list[OwnRating]: ...


class PrivacyService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        identity: IdentityService,
        consents: ConsentService,
        ratings: Ratings,
        plays: Plays,
        audit: AuditLog,
        pseudonyms: Pseudonyms,
        limiter: RateLimiter,
    ) -> None:
        self._engine = engine
        self._identity = identity
        self._consents = consents
        self._ratings = ratings
        self._plays = plays
        self._audit = audit
        self._pseudonyms = pseudonyms
        self._limiter = limiter

    async def export(self, user_id: UUID) -> AccountExport:
        """Every table that references a user must be part of this (a test checks it)."""
        profile, sign_ins = await self._identity.details(user_id)
        self._limiter.check(_EXPORT_PER_USER, str(user_id))
        consents = await self._consents.history(user_id)
        ratings = await self._ratings.list_own(user_id)
        plays = await self._plays.export(user_id)
        async with transaction(self._engine) as conn:
            await self._audit.record(conn, AuditAction.EXPORT_COMPLETED, user_id)
            requests = await repository.list_requests(conn, user_id)
            events = await self._audit.list_for(conn, user_id)
        return AccountExport.model_validate(
            {
                "exported_at": datetime.now(UTC),
                "profile": profile,
                "sign_ins": sign_ins,
                "consents": consents,
                "song_mood_ratings": ratings,
                "plays": plays,
                "privacy_requests": requests,
                "security_events": events,
            }
        )

    async def request_deletion(self, user_id: UUID, password: str) -> datetime:
        """Close the account now. Returns when its data will be deleted."""
        await self._identity.confirm_password(user_id, password)
        async with transaction(self._engine) as conn:
            grace_period_ends = await self._identity.deactivate(conn, user_id)
            await repository.add_deletion(
                conn,
                user_id=user_id,
                subject_ref=self._pseudonyms.of(user_id),
                scheduled_for=grace_period_ends,
            )
            await self._audit.record(conn, AuditAction.DELETION_REQUESTED, user_id)
        return grace_period_ends

    async def cancel_deletion(self, *, email: str, password: str, client: Client) -> SignedIn:
        """Open the account again and sign in. For an open account this is a plain sign-in."""
        user_id = await self._identity.authenticate(email=email, password=password, client=client)
        async with transaction(self._engine) as conn:
            if await self._identity.reactivate(conn, user_id):
                await repository.close_deletion(conn, user_id, "cancelled")
                await self._audit.record(conn, AuditAction.DELETION_CANCELLED, user_id)
            return await self._identity.open_session(conn, user_id, client)

    async def purge_deleted_accounts(self) -> int:
        """Delete every account whose grace period is over. Safe to repeat or run twice at once."""
        async with transaction(self._engine) as conn:
            due = await repository.users_due_for_deletion(conn)
        purged = 0
        for user_id in due:
            try:
                async with transaction(self._engine) as conn:
                    if not await self._identity.lock_deactivated(conn, user_id):
                        continue
                    # Closed first: the delete removes the request's link to the user.
                    await repository.close_deletion(conn, user_id, "completed")
                    await self._identity.delete(conn, user_id)
                    await self._audit.record(conn, AuditAction.DELETION_COMPLETED, user_id)
                purged += 1
            except Exception as exc:  # one account must not hold up the others
                log.error("privacy.purge_account_failed", error_type=type(exc).__name__)
        return purged

    async def keep_purging(self) -> None:
        """Runs next to the API until a scheduler exists. A failed run is tried again later."""
        while True:
            try:
                purged = await self.purge_deleted_accounts()
                if purged:
                    log.info("privacy.accounts_purged", count=purged)
            except Exception as exc:
                log.warning("privacy.purge_failed", error_type=type(exc).__name__)
            await asyncio.sleep(_PURGE_EVERY_SECONDS)
