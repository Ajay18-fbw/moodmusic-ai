from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from moodmusic_api.modules.feedback.items import ItemKind
from moodmusic_api.modules.feedback.likes import FeedbackType, Rating
from moodmusic_api.modules.feedback.service import SongMood
from moodmusic_api.modules.identity.passwords import MAX_LENGTH
from moodmusic_api.modules.mood.schemas import Checkin

EXPORT_SCHEMA_PATH = "/schemas/export-v1.json"


class DeleteAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Annotated[str, Field(min_length=1, max_length=MAX_LENGTH)]


class DeletionResponse(BaseModel):
    status: Literal["pending_deletion"] = "pending_deletion"
    grace_period_ends: Annotated[
        datetime, Field(description="Until then the user can cancel. Everything is deleted after.")
    ]


class _Exported(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class ExportedProfile(_Exported):
    id: UUID
    email: str
    display_name: str | None
    timezone: str
    age_confirmed_at: datetime
    email_verified_at: datetime | None
    onboarding_completed_at: datetime | None
    created_at: datetime


class ExportedSignIn(_Exported):
    device: str | None
    signed_in_at: datetime
    last_renewed_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    end_reason: str | None


class ExportedConsent(_Exported):
    purpose: str
    granted: bool
    policy_version: str
    decided_at: datetime


class ExportedSongMoodRating(_Exported):
    song_mbid: Annotated[UUID, Field(description="MusicBrainz recording ID")]
    title: str
    artist: str
    mood: SongMood
    rated_at: datetime
    changed_at: datetime


class ExportedPlay(_Exported):
    title: Annotated[str | None, Field(description="Null if the track has left the catalogue")]
    artist: str | None
    source: str
    started_at: datetime
    ended_at: datetime | None
    ms_played: int | None
    end_reason: str | None


class ExportedTrack(_Exported):
    kind: Annotated[ItemKind, Field(description="A catalogue track or a song with a report")]
    title: Annotated[str | None, Field(description="Null if the track has left the catalogue")]
    artist: str | None
    at: Annotated[datetime, Field(description="When it was saved, added, rated or changed")]


class ExportedTrackRating(ExportedTrack):
    rating: Rating


class ExportedTrackFeedback(ExportedTrack):
    type: FeedbackType


class ExportedPlaylist(_Exported):
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    tracks: list[ExportedTrack]


class ExportedPrivacyRequest(_Exported):
    type: str
    status: str
    requested_at: datetime
    scheduled_for: datetime | None
    completed_at: datetime | None


class ExportedSecurityEvent(_Exported):
    action: str
    happened_at: datetime


class AccountExport(_Exported):
    """Everything MoodMusic stores about one user, except the password and session hashes."""

    schema_version: Literal[1] = 1
    exported_at: datetime
    profile: ExportedProfile
    sign_ins: list[ExportedSignIn]
    consents: Annotated[
        list[ExportedConsent], Field(description="Every answer ever given, oldest first")
    ]
    song_mood_ratings: list[ExportedSongMoodRating]
    plays: list[ExportedPlay]
    track_ratings: list[ExportedTrackRating]
    track_feedback: Annotated[
        list[ExportedTrackFeedback], Field(description="Every like and save, also those taken back")
    ]
    saved_tracks: list[ExportedTrack]
    playlists: list[ExportedPlaylist]
    mood_checkins: Annotated[list[Checkin], Field(description="With readable notes")]
    privacy_requests: list[ExportedPrivacyRequest]
    security_events: list[ExportedSecurityEvent]
