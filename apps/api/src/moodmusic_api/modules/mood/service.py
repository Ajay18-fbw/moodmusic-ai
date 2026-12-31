"""Use cases: keep a check-in if the user allows it, look back at them, and forget them again."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.db import transaction
from moodmusic_api.core.encryption import FieldCipher
from moodmusic_api.core.errors import NotFoundError, ServiceUnavailableError
from moodmusic_api.core.ids import uuid7
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.identity.consents import ConsentPurpose, ConsentService
from moodmusic_api.modules.mood import repository
from moodmusic_api.modules.mood.repository import CheckinRow
from moodmusic_api.modules.mood.schemas import (
    Checkin,
    CheckinChange,
    CheckinRequest,
    Desired,
    stored_values,
)

_WRITES_PER_USER = Limit("checkin-user", 60, 60)


@dataclass(frozen=True, slots=True)
class CheckinPage:
    items: list[Checkin]
    next_before_id: UUID | None


class MoodService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        consents: ConsentService,
        cipher: FieldCipher,
        limiter: RateLimiter,
    ) -> None:
        self._engine = engine
        self._consents = consents
        self._cipher = cipher
        self._limiter = limiter

    @property
    def can_save_notes(self) -> bool:
        return self._cipher.can_encrypt

    async def add(self, user_id: UUID, body: CheckinRequest) -> Checkin:
        self._limiter.check(_WRITES_PER_USER, str(user_id))
        checkin_id = uuid7()
        values = stored_values(body) | self._sealed_note(user_id, checkin_id, body.note)
        async with transaction(self._engine) as conn:
            await self._consents.require(conn, user_id, ConsentPurpose.MOOD_TRACKING)
            row = await repository.add_checkin(
                conn, {"id": checkin_id, "user_id": user_id} | values
            )
        return self._open(row)

    async def change(self, user_id: UUID, checkin_id: UUID, body: CheckinChange) -> Checkin:
        """A change stores something new about the user, so it needs the consent too."""
        self._limiter.check(_WRITES_PER_USER, str(user_id))
        values = stored_values(body)
        if "note" in body.model_fields_set:
            values |= self._sealed_note(user_id, checkin_id, body.note)
        async with transaction(self._engine) as conn:
            await self._consents.require(conn, user_id, ConsentPurpose.MOOD_TRACKING)
            if values:
                row = await repository.update_checkin(conn, user_id, checkin_id, values)
            else:
                row = await repository.get_checkin(conn, user_id, checkin_id)
        return self._open(_found(row))

    async def get(self, user_id: UUID, checkin_id: UUID) -> Checkin:
        async with transaction(self._engine) as conn:
            row = await repository.get_checkin(conn, user_id, checkin_id)
        return self._open(_found(row))

    async def page(
        self,
        user_id: UUID,
        *,
        since: datetime | None,
        until: datetime | None,
        before_id: UUID | None,
        limit: int,
    ) -> CheckinPage:
        async with transaction(self._engine) as conn:
            rows = await repository.list_checkins(
                conn,
                user_id,
                since=since,
                until=until,
                before_id=before_id,
                limit=limit + 1,  # one more says whether there is another page
            )
        return CheckinPage(
            items=[self._open(row) for row in rows[:limit]],
            next_before_id=rows[limit - 1].id if len(rows) > limit else None,
        )

    async def forget(self, user_id: UUID, checkin_id: UUID) -> None:
        async with transaction(self._engine) as conn:
            if not await repository.delete_checkin(conn, user_id, checkin_id):
                raise NotFoundError("There is no such check-in.")

    async def forget_all(self, user_id: UUID) -> None:
        async with transaction(self._engine) as conn:
            await self.delete_all(conn, user_id)

    async def delete_all(self, conn: AsyncConnection, user_id: UUID) -> None:
        await repository.delete_all_checkins(conn, user_id)

    async def export(self, user_id: UUID) -> Sequence[Checkin]:
        """Oldest first, with readable notes."""
        async with transaction(self._engine) as conn:
            rows = await repository.list_checkins(conn, user_id)
        return [self._open(row) for row in reversed(rows)]

    def _sealed_note(
        self, user_id: UUID, checkin_id: UUID, note: str | None
    ) -> dict[str, bytes | str | None]:
        if not note:
            return {"note_ciphertext": None, "note_key_id": None}
        if not self._cipher.can_encrypt:
            raise ServiceUnavailableError("Notes cannot be saved here. Leave the note empty.")
        ciphertext, key_id = self._cipher.encrypt(note, _note_context(user_id, checkin_id))
        return {"note_ciphertext": ciphertext, "note_key_id": key_id}

    def _open(self, row: CheckinRow) -> Checkin:
        note = None
        if row.note_ciphertext is not None and row.note_key_id is not None:
            context = _note_context(row.user_id, row.id)
            note = self._cipher.decrypt(row.note_ciphertext, row.note_key_id, context)
        return Checkin.model_validate(
            {
                "id": row.id,
                "created_at": row.created_at,
                "valence": row.valence,
                "arousal": row.arousal,
                "energy": row.energy,
                "stress": row.stress,
                "focus": row.focus,
                "labels": row.labels,
                "note": note,
                "is_note_unreadable": row.note_ciphertext is not None and note is None,
                "desired": Desired.model_validate(
                    {
                        "goal": row.desired_goal,
                        "valence": row.desired_valence,
                        "arousal": row.desired_arousal,
                    }
                ),
                "activity": row.activity,
            }
        )


def _found(row: CheckinRow | None) -> CheckinRow:
    if row is None:
        raise NotFoundError("There is no such check-in.")
    return row


def _note_context(user_id: UUID, checkin_id: UUID) -> str:
    return f"wellbeing.mood_checkins:note_ciphertext:{checkin_id}:{user_id}"
