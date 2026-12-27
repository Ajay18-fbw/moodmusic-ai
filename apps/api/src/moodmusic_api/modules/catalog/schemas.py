"""Response models. Every track carries its licence, credit and source page (FR-CAT-04)."""

from __future__ import annotations

import base64
import binascii
from datetime import date
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel

from moodmusic_api.core.errors import InvalidInputError
from moodmusic_api.modules.catalog.licensing import normalise_licence_url
from moodmusic_api.modules.catalog.queries import AlbumRow, LabelCount, NamedRef, Page, TrackRow

PROVIDER_LABELS = {"jamendo": "Jamendo", "local_file": "MoodMusic demo files"}
MAX_OFFSET = 10_000


class ArtistRef(BaseModel):
    id: UUID
    name: str


class AlbumRef(BaseModel):
    id: UUID
    title: str


class LicenseInfo(BaseModel):
    code: str
    label: str
    url: str


class Attribution(BaseModel):
    text: str
    provider: str
    source_page_url: str
    license: LicenseInfo


class Track(BaseModel):
    id: UUID
    title: str
    artists: list[ArtistRef]
    album: AlbumRef | None
    image_url: str | None
    duration_ms: int
    release_date: date | None
    playable: bool
    attribution: Attribution


class TrackPage(BaseModel):
    items: list[Track]
    next_cursor: str | None


class Artist(BaseModel):
    id: UUID
    name: str


class Album(BaseModel):
    id: UUID
    title: str
    artist: ArtistRef | None
    image_url: str | None


class Label(BaseModel):
    slug: str
    name: str
    track_count: int


class LabelList(BaseModel):
    items: list[Label]


def attribution(row: TrackRow) -> Attribution:
    licence = normalise_licence_url(row.license_url)
    return Attribution(
        text=row.attribution_text,
        provider=PROVIDER_LABELS.get(row.provider, row.provider),
        source_page_url=row.source_page_url,
        license=LicenseInfo(
            code=row.license_code,
            label=licence.label if licence else row.license_code,
            url=row.license_url,
        ),
    )


def track_response(row: TrackRow) -> Track:
    return Track(
        id=row.id,
        title=row.title,
        artists=[ArtistRef(id=artist.id, name=artist.name) for artist in row.artists],
        album=AlbumRef(id=row.album.id, title=row.album.name) if row.album else None,
        image_url=_image(row.album_image_url),
        duration_ms=row.duration_ms,
        release_date=row.release_date,
        playable=row.playable,
        attribution=attribution(row),
    )


def page_response(page: Page) -> TrackPage:
    return TrackPage(
        items=[track_response(row) for row in page.tracks],
        next_cursor=encode_cursor(page.next_offset),
    )


def artist_response(artist: NamedRef) -> Artist:
    return Artist(id=artist.id, name=artist.name)


def album_response(row: AlbumRow) -> Album:
    return Album(
        id=row.id,
        title=row.title,
        artist=ArtistRef(id=row.artist.id, name=row.artist.name) if row.artist else None,
        image_url=_image(row.image_url),
    )


def labels_response(rows: list[LabelCount]) -> LabelList:
    return LabelList(
        items=[Label(slug=row.slug, name=row.name, track_count=row.tracks) for row in rows]
    )


def encode_cursor(offset: int | None) -> str | None:
    if offset is None or offset > MAX_OFFSET:
        return None
    return base64.urlsafe_b64encode(f"o{offset}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if cursor is None:
        return 0
    try:
        value = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii")
        if value.startswith("o") and value[1:].isdigit() and int(value[1:]) <= MAX_OFFSET:
            return int(value[1:])
    except (binascii.Error, ValueError):
        pass
    raise InvalidInputError(
        "The request did not pass validation.",
        errors=[{"loc": ["query", "cursor"], "msg": "Unknown cursor.", "code": "bad_cursor"}],
    )


def _image(url: str | None) -> str | None:
    """Only Jamendo's own image hosts, which the content security policy will allow."""
    parts = urlsplit(url or "")
    trusted = parts.scheme == "https" and (parts.hostname or "").endswith(".jamendo.com")
    return url if trusted else None
