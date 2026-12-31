"""Use cases: take your data with you, delete your account, change your mind."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.access_tokens import Pseudonyms
from moodmusic_api.core.db import transaction
from moodmusic_api.core.logging import get_logger
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.feedback.service import OwnRating
from moodmusic_api.modules.identity.consents import ConsentService
from moodmusic_api.modules.identity.service import Client, IdentityService, SignedIn
from moodmusic_api.modules.library.service import LibraryExport
from moodmusic_api.modules.mood.schemas import Checkin
from moodmusic_api.modules.playback.history import PlayExport
from moodmusic_api.modules.privacy import repository
from moodmusic_api.modules.privacy.audit import AuditAction, AuditLog
from moodmusic_api.modules.privacy.repository import RequestType
from moodmusic_api.modules.privacy.schemas import AccountExport

_EXPORT_PER_USER = Limit("export-user", 3, 24 * 3600)
_PURGE_EVERY_SECONDS = 3600

log = get_logger(__name__)


class Plays(Protocol):
    async def export(self, user_id: UUID) -> list[PlayExport]: ...


class Ratings(Protocol):
    async def list_own(self, user_id: UUID) -> list[OwnRating]: ...


class Library(Protocol):
    async def export(self, user_id: UUID) -> LibraryExport: ...


class Checkins(Protocol):
    async def export(self, user_id: UUID) -> Sequence[Checkin]: ...

    async def delete_all(self, conn: AsyncConnection, user_id: UUID) -> None: ...


class PrivacyService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        identity: IdentityService,
        consents: ConsentService,
        ratings: Ratings,
        plays: Plays,
        library: Library,
        checkins: Checkins,
        audit: AuditLog,
        pseudonyms: Pseudonyms,
        limiter: RateLimiter,
    ) -> None:
        self._engine = engine
        self._identity = identity
        self._consents = consents
        self._ratings = ratings
        self._plays = plays
        self._library = library
        self._checkins = checkins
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
        library = await self._library.export(user_id)
        checkins = await self._checkins.export(user_id)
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
                "track_ratings": library.track_ratings,
                "track_feedback": library.track_feedback,
                "saved_tracks": library.saved_tracks,
                "playlists": library.playlists,
                "mood_checkins": checkins,
                "privacy_requests": requests,
                "security_events": events,
            }
        )

    async def request_deletion(self, user_id: UUID, password: str) -> datetime:
        """Close the account now. Returns when its data will be deleted."""
        await self._identity.confirm_password(user_id, password)
        async with transaction(self._engine) as conn:
            grace_period_ends = await self._identity.deactivate(conn, user_id)
            await repository.add_request(
                conn,
                RequestType.DELETION,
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
                await repository.close_request(
                    conn, RequestType.DELETION, user_id, status="cancelled"
                )
                await self._audit.record(conn, AuditAction.DELETION_CANCELLED, user_id)
            return await self._identity.open_session(conn, user_id, client)

    async def purge_deleted_accounts(self) -> int:
        """Delete every account whose grace period is over. Safe to repeat or run twice at once."""
        return await self._purge(RequestType.DELETION, self._purge_account)

    async def purge_withdrawn_checkins(self) -> int:
        """Delete the check-ins of everyone who took back the consent to keep them 30 days ago."""
        return await self._purge(RequestType.WELLBEING_DELETION, self._purge_checkins)

    async def _purge(
        self, kind: RequestType, purge_one: Callable[[AsyncConnection, UUID], Awaitable[bool]]
    ) -> int:
        async with transaction(self._engine) as conn:
            due = await repository.users_due(conn, kind)
        purged = 0
        for user_id in due:
            try:
                async with transaction(self._engine) as conn:
                    purged += await purge_one(conn, user_id)
            except Exception as exc:  # one user must not hold up the others
                log.error("privacy.purge_one_failed", kind=kind, error_type=type(exc).__name__)
        return purged

    async def _purge_account(self, conn: AsyncConnection, user_id: UUID) -> bool:
        if not await self._identity.lock_deactivated(conn, user_id):
            return False
        # Closed first: the delete removes the requests' link to the user.
        await repository.close_request(conn, RequestType.DELETION, user_id, status="completed")
        await repository.close_request(
            conn, RequestType.WELLBEING_DELETION, user_id, status="completed"
        )
        await self._identity.delete(conn, user_id)
        await self._audit.record(conn, AuditAction.DELETION_COMPLETED, user_id)
        return True

    async def _purge_checkins(self, conn: AsyncConnection, user_id: UUID) -> bool:
        # Closing locks the request. If the user has just allowed saving again, nothing is pending.
        if not await repository.close_request(
            conn, RequestType.WELLBEING_DELETION, user_id, status="completed"
        ):
            return False
        await self._checkins.delete_all(conn, user_id)
        return True

    async def keep_purging(self) -> None:
        """Runs next to the API until a scheduler exists. A failed run is tried again later."""
        while True:
            try:
                accounts = await self.purge_deleted_accounts()
                checkins = await self.purge_withdrawn_checkins()
                if accounts or checkins:
                    log.info("privacy.purged", accounts=accounts, checkins_of_users=checkins)
            except Exception as exc:
                log.warning("privacy.purge_failed", error_type=type(exc).__name__)
            await asyncio.sleep(_PURGE_EVERY_SECONDS)
