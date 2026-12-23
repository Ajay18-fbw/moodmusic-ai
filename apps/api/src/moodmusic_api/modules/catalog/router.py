from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from moodmusic_api.core.access import require_catalogue_access
from moodmusic_api.core.errors import NotFoundError
from moodmusic_api.modules.catalog.queries import CatalogQueries
from moodmusic_api.modules.catalog.schemas import (
    Album,
    Artist,
    LabelList,
    Track,
    TrackPage,
    album_response,
    artist_response,
    decode_cursor,
    labels_response,
    page_response,
    track_response,
)

_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"description": "Not signed in (problem details)"},
    503: {"description": "The database is not reachable (problem details)"},
}
_NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Not in the catalogue"}}

router = APIRouter(
    tags=["catalogue"],
    dependencies=[Depends(require_catalogue_access)],
    responses=_RESPONSES,
)


def get_catalog_queries(request: Request) -> CatalogQueries:
    queries: CatalogQueries = request.app.state.catalog
    return queries


def _offset(
    cursor: Annotated[str | None, Query(max_length=40, description="From `next_cursor`")] = None,
) -> int:
    return decode_cursor(cursor)


Catalog = Annotated[CatalogQueries, Depends(get_catalog_queries)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Depends(_offset)]
Slug = Annotated[str | None, Query(min_length=1, max_length=80)]


@router.get("/search", summary="Search playable tracks by title, artist, album or tag")
async def search_tracks(
    catalog: Catalog,
    offset: Offset,
    q: Annotated[str, Query(min_length=1, max_length=120)],
    limit: Limit = 20,
) -> TrackPage:
    return page_response(await catalog.search(q, limit=limit, offset=offset))


@router.get("/browse/tracks", summary="Playable tracks, optionally of one genre or tag")
async def browse_tracks(
    catalog: Catalog, offset: Offset, genre: Slug = None, tag: Slug = None, limit: Limit = 20
) -> TrackPage:
    return page_response(await catalog.browse(genre=genre, tag=tag, limit=limit, offset=offset))


@router.get("/browse/genres", summary="Genres that have playable tracks")
async def browse_genres(catalog: Catalog) -> LabelList:
    return labels_response(await catalog.genres())


@router.get("/browse/tags", summary="Tags that have playable tracks")
async def browse_tags(
    catalog: Catalog,
    category: Literal["mood", "theme", "instrument", "genre", "other"] | None = None,
) -> LabelList:
    return labels_response(await catalog.tags(category))


@router.get("/tracks/{track_id}", summary="One track", responses=_NOT_FOUND)
async def get_track(catalog: Catalog, track_id: UUID) -> Track:
    row = await catalog.track(track_id)
    if row is None:
        raise NotFoundError("There is no track with this ID.")
    return track_response(row)


@router.get("/artists/{artist_id}", summary="One artist", responses=_NOT_FOUND)
async def get_artist(catalog: Catalog, artist_id: UUID) -> Artist:
    artist = await catalog.artist(artist_id)
    if artist is None:
        raise NotFoundError("There is no artist with this ID.")
    return artist_response(artist)


@router.get("/artists/{artist_id}/tracks", summary="Playable tracks by one artist")
async def get_artist_tracks(
    catalog: Catalog, offset: Offset, artist_id: UUID, limit: Limit = 20
) -> TrackPage:
    return page_response(await catalog.artist_tracks(artist_id, limit=limit, offset=offset))


@router.get("/albums/{album_id}", summary="One album", responses=_NOT_FOUND)
async def get_album(catalog: Catalog, album_id: UUID) -> Album:
    album = await catalog.album(album_id)
    if album is None:
        raise NotFoundError("There is no album with this ID.")
    return album_response(album)


@router.get("/albums/{album_id}/tracks", summary="Playable tracks we have from one album")
async def get_album_tracks(
    catalog: Catalog, offset: Offset, album_id: UUID, limit: Limit = 50
) -> TrackPage:
    return page_response(await catalog.album_tracks(album_id, limit=limit, offset=offset))
