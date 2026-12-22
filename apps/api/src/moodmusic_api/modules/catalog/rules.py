"""Which provider tracks may enter the catalogue (FR-CAT-04, ADR-005). Pure functions, no I/O."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from moodmusic_api.modules.catalog.licensing import normalise_licence_url
from moodmusic_api.providers.base import ProviderTrack


class Rejection(StrEnum):
    MISSING_ID = "missing_id"
    MISSING_LICENCE = "missing_licence"
    UNRECOGNISED_LICENCE = "unrecognised_licence"
    LICENCE_NOT_SEEDED = "licence_not_seeded"
    MISSING_TITLE = "missing_title"
    MISSING_ATTRIBUTION = "missing_attribution"
    MISSING_SOURCE_PAGE = "missing_source_page"
    MISSING_AUDIO = "missing_audio"
    INVALID_DURATION = "invalid_duration"


@dataclass(frozen=True, slots=True)
class CatalogTrack:
    """A track that passed every rule, ready to store."""

    external_id: str
    title: str
    artist_external_id: str
    artist_name: str
    album_external_id: str | None
    album_title: str | None
    album_image_url: str | None
    duration_ms: int
    release_date: date | None
    license_code: str
    license_url: str
    commercial_use_allowed: bool
    attribution_text: str
    source_page_url: str
    source_kind: str
    provider_download_allowed: bool | None
    analysis_allowed: bool
    genres: tuple[str, ...]
    instruments: tuple[str, ...]
    other_tags: tuple[str, ...]


def evaluate(
    track: ProviderTrack,
    *,
    provider_display_name: str,
    analysis_permitted: bool,
    known_licences: Mapping[str, bool],
) -> CatalogTrack | tuple[Rejection, ...]:
    """Return the storable track, or every reason it is rejected.

    `known_licences` maps the codes in `catalog.licenses` to whether they allow commercial use.
    """
    licence = normalise_licence_url(track.license_url) if track.license_url else None
    reasons: list[Rejection] = []
    if not track.external_id:
        reasons.append(Rejection.MISSING_ID)
    if not track.license_url:
        reasons.append(Rejection.MISSING_LICENCE)
    elif licence is None:
        reasons.append(Rejection.UNRECOGNISED_LICENCE)
    elif licence.code not in known_licences:
        reasons.append(Rejection.LICENCE_NOT_SEEDED)
    if not track.title:
        reasons.append(Rejection.MISSING_TITLE)
    if not track.artist_name or not track.artist_external_id:
        reasons.append(Rejection.MISSING_ATTRIBUTION)
    if not track.source_page_url:
        reasons.append(Rejection.MISSING_SOURCE_PAGE)
    if not track.has_audio:
        reasons.append(Rejection.MISSING_AUDIO)
    if not track.duration_ms:
        reasons.append(Rejection.INVALID_DURATION)

    if (
        reasons
        or licence is None
        or not track.external_id
        or not track.title
        or not track.artist_name
        or not track.artist_external_id
        or not track.source_page_url
        or not track.duration_ms
    ):
        return tuple(reasons)

    has_album = bool(track.album_external_id and track.album_title)
    return CatalogTrack(
        external_id=track.external_id,
        title=track.title,
        artist_external_id=track.artist_external_id,
        artist_name=track.artist_name,
        album_external_id=track.album_external_id if has_album else None,
        album_title=track.album_title if has_album else None,
        album_image_url=track.album_image_url if has_album else None,
        duration_ms=track.duration_ms,
        release_date=track.release_date,
        license_code=licence.code,
        license_url=licence.url,
        commercial_use_allowed=known_licences[licence.code],
        attribution_text=(
            f'"{track.title}" by {track.artist_name}, licensed {licence.label}, '
            f"via {provider_display_name}"
        ),
        source_page_url=track.source_page_url,
        source_kind=track.source_kind,
        provider_download_allowed=track.download_allowed,
        analysis_allowed=analysis_permitted and track.download_allowed is True,
        genres=track.genres,
        instruments=track.instruments,
        other_tags=track.other_tags,
    )
