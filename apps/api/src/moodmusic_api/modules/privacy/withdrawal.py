"""What happens to saved check-ins when the user withdraws the consent to keep them."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from moodmusic_api.core.access_tokens import Pseudonyms
from moodmusic_api.modules.privacy import repository
from moodmusic_api.modules.privacy.repository import RequestType

KEEP_AFTER_WITHDRAWAL = timedelta(days=30)


class CheckinWithdrawal:
    """Runs in the transaction that records the user's answer."""

    def __init__(self, pseudonyms: Pseudonyms) -> None:
        self._pseudonyms = pseudonyms

    async def schedule(self, conn: AsyncConnection, user_id: UUID) -> None:
        await repository.add_request(
            conn,
            RequestType.WELLBEING_DELETION,
            user_id=user_id,
            subject_ref=self._pseudonyms.of(user_id),
            scheduled_for=datetime.now(UTC) + KEEP_AFTER_WITHDRAWAL,
        )

    async def cancel(self, conn: AsyncConnection, user_id: UUID) -> None:
        await repository.close_request(
            conn, RequestType.WELLBEING_DELETION, user_id, status="cancelled"
        )

    async def due(self, conn: AsyncConnection, user_id: UUID) -> datetime | None:
        """When the check-ins will be deleted, or None if they are not waiting for that."""
        return await repository.pending_until(conn, RequestType.WELLBEING_DELETION, user_id)
