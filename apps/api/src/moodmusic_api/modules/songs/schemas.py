"""Response models. A fact is either known with its source, or says there is not enough data."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from moodmusic_api.modules.feedback.schemas import ListenerMood, listener_mood
from moodmusic_api.modules.feedback.service import MoodSummary, SongMood
from moodmusic_api.modules.songs.repository import StoredSong
from moodmusic_api.modules.songs.service import Freshness, ReportOutcome, SearchOutcome

NOT_ENOUGH_DATA = "not enough data yet"
STALE_NOTICE = "MusicBrainz is not answering right now, so this is the copy we saved earlier."


class FactSource(BaseModel):
    name: Literal["musicbrainz"]
    label: Literal["MusicBrainz"]
    url: str
    retrieved_at: datetime


class TextFact(BaseModel):
    status: Literal["known", "not_enough_data"]
    value: str | None
    message: str | None
    source: FactSource | None


class NumberFact(BaseModel):
    status: Literal["known", "not_enough_data"]
    value: int | None
    message: str | None
    source: FactSource | None


class SongArtist(BaseModel):
    mbid: UUID
    name: str


class SongSummary(BaseModel):
    mbid: UUID
    title: str
    artist: str
    artists: list[SongArtist]
    version: str | None
    album: str | None
    first_release_year: int | None
    source: FactSource


class Notice(BaseModel):
    code: Literal["provider_unavailable"]
    message: str


class SongSearchResponse(BaseModel):
    items: list[SongSummary]
    freshness: Freshness
    retrieved_at: datetime
    notice: Notice | None


class SongSuggestion(BaseModel):
    mbid: UUID
    title: str
    artist: str


class SongSuggestions(BaseModel):
    items: list[SongSuggestion]


class SongFactsResponse(BaseModel):
    title: TextFact
    artist: TextFact
    album: TextFact
    first_release_year: NumberFact
    duration_ms: NumberFact


class SongReportResponse(BaseModel):
    mbid: UUID
    artists: list[SongArtist]
    version: str | None
    facts: SongFactsResponse
    listener_mood: ListenerMood
    your_mood_rating: SongMood | None
    freshness: Freshness
    notice: Notice | None


def search_response(outcome: SearchOutcome) -> SongSearchResponse:
    return SongSearchResponse(
        items=[_summary(song) for song in outcome.songs],
        freshness=outcome.freshness,
        retrieved_at=outcome.retrieved_at,
        notice=_notice(outcome.freshness),
    )


def report_response(outcome: ReportOutcome, moods: MoodSummary) -> SongReportResponse:
    song = outcome.song.facts
    source = _source(outcome.song)
    return SongReportResponse(
        mbid=song.mbid,
        artists=_artists(outcome.song),
        version=song.disambiguation,
        facts=SongFactsResponse(
            title=_text(song.title, source),
            artist=_text(song.artist_credit, source),
            album=_text(song.album.title if song.album else None, source),
            first_release_year=_number(_year(song.first_release_date), source),
            duration_ms=_number(song.duration_ms, source),
        ),
        listener_mood=listener_mood(moods),
        your_mood_rating=moods.your_mood,
        freshness=outcome.freshness,
        notice=_notice(outcome.freshness),
    )


def _summary(stored: StoredSong) -> SongSummary:
    song = stored.facts
    return SongSummary(
        mbid=song.mbid,
        title=song.title,
        artist=song.artist_credit,
        artists=_artists(stored),
        version=song.disambiguation,
        album=song.album.title if song.album else None,
        first_release_year=_year(song.first_release_date),
        source=_source(stored),
    )


def _artists(stored: StoredSong) -> list[SongArtist]:
    return [SongArtist(mbid=artist.mbid, name=artist.name) for artist in stored.facts.artists]


def _source(stored: StoredSong) -> FactSource:
    return FactSource(
        name="musicbrainz",
        label="MusicBrainz",
        url=f"https://musicbrainz.org/recording/{stored.facts.mbid}",
        retrieved_at=stored.retrieved_at,
    )


def _text(value: str | None, source: FactSource) -> TextFact:
    if value is None:
        return TextFact(status="not_enough_data", value=None, message=NOT_ENOUGH_DATA, source=None)
    return TextFact(status="known", value=value, message=None, source=source)


def _number(value: int | None, source: FactSource) -> NumberFact:
    if value is None:
        return NumberFact(
            status="not_enough_data", value=None, message=NOT_ENOUGH_DATA, source=None
        )
    return NumberFact(status="known", value=value, message=None, source=source)


def _year(partial_date: str | None) -> int | None:
    return int(partial_date[:4]) if partial_date else None


def _notice(freshness: Freshness) -> Notice | None:
    if freshness is not Freshness.STALE:
        return None
    return Notice(code="provider_unavailable", message=STALE_NOTICE)
