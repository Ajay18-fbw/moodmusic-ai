from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from moodmusic_api.core.access import CurrentUser
from moodmusic_api.modules.catalog.queries import TrackRow
from moodmusic_api.modules.catalog.router import Limit, Offset
from moodmusic_api.modules.catalog.schemas import encode_cursor, track_response
from moodmusic_api.modules.feedback.items import Described, ItemKind, ItemRef
from moodmusic_api.modules.feedback.likes import LikesService, Rating
from moodmusic_api.modules.library.schemas import (
    AddedItems,
    AddItems,
    Item,
    ItemOrder,
    LibraryItem,
    LibraryPage,
    LibrarySong,
    Marks,
    NewPlaylist,
    Playlist,
    PlaylistChange,
    PlaylistList,
    PlaylistSummary,
    RatingRequest,
)
from moodmusic_api.modules.library.service import LibraryService, Page

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "Not there, or not yours (problem details)"}
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"description": "Too many already, or changed since it was read (problem details)"}
}

router = APIRouter(
    tags=["library"],
    responses={
        401: {"description": "Not signed in (problem details)"},
        429: {"description": "Too many requests (problem details, with `Retry-After`)"},
    },
)


def get_library(request: Request) -> LibraryService:
    service: LibraryService = request.app.state.library
    return service


def get_likes(request: Request) -> LikesService:
    service: LikesService = request.app.state.likes
    return service


def _item(described: Described) -> LibraryItem:
    if isinstance(described, TrackRow):
        return LibraryItem(track=track_response(described), song=None)
    return LibraryItem(track=None, song=LibrarySong.model_validate(described))


def _page(page: Page) -> LibraryPage:
    return LibraryPage(
        items=[_item(item) for item in page.items], next_cursor=encode_cursor(page.next_offset)
    )


def _refs(items: list[Item]) -> list[ItemRef]:
    return [ItemRef(item.kind, item.id) for item in items]


Library = Annotated[LibraryService, Depends(get_library)]
Likes = Annotated[LikesService, Depends(get_likes)]


@router.get("/me/marks", summary="IDs of everything the user liked, disliked or saved")
async def get_marks(user: CurrentUser, library: Library) -> Marks:
    return await library.marks(user.user_id)


@router.get("/me/ratings", summary="Liked or disliked tracks and songs, the latest first")
async def list_rated(
    user: CurrentUser,
    library: Library,
    offset: Offset,
    rating: Annotated[Rating, Query()],
    limit: Limit = 20,
) -> LibraryPage:
    return _page(await library.rated_page(user.user_id, rating, limit=limit, offset=offset))


@router.put(
    "/me/ratings/{kind}/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Like a track or song, or say that it is not for you",
    responses=_NOT_FOUND,
)
async def rate_item(
    kind: ItemKind, item_id: UUID, body: RatingRequest, user: CurrentUser, likes: Likes
) -> None:
    await likes.rate(user.user_id, ItemRef(kind, item_id), body.rating)


@router.delete(
    "/me/ratings/{kind}/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Take back a like or dislike",
)
async def remove_item_rating(
    kind: ItemKind, item_id: UUID, user: CurrentUser, likes: Likes
) -> None:
    await likes.take_back(user.user_id, ItemRef(kind, item_id))


@router.get("/me/library", summary="Saved tracks and songs, the latest first")
async def list_saved(
    user: CurrentUser, library: Library, offset: Offset, limit: Limit = 20
) -> LibraryPage:
    return _page(await library.saved_page(user.user_id, limit=limit, offset=offset))


@router.put(
    "/me/library/{kind}/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Save a track or song",
    responses=_NOT_FOUND,
)
async def save_item(kind: ItemKind, item_id: UUID, user: CurrentUser, library: Library) -> None:
    await library.save(user.user_id, ItemRef(kind, item_id))


@router.delete(
    "/me/library/{kind}/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Take a track or song out of the saved ones",
)
async def unsave_item(kind: ItemKind, item_id: UUID, user: CurrentUser, library: Library) -> None:
    await library.unsave(user.user_id, ItemRef(kind, item_id))


@router.get("/playlists", summary="The user's playlists, the last changed first")
async def list_playlists(user: CurrentUser, library: Library) -> PlaylistList:
    rows = await library.playlists(user.user_id)
    return PlaylistList(items=[PlaylistSummary.model_validate(row) for row in rows])


@router.post(
    "/playlists",
    status_code=status.HTTP_201_CREATED,
    summary="Create a private playlist",
    responses=_NOT_FOUND | _CONFLICT,
)
async def create_playlist(
    body: NewPlaylist, user: CurrentUser, library: Library
) -> PlaylistSummary:
    return PlaylistSummary.model_validate(await library.create(user.user_id, body))


@router.get(
    "/playlists/{playlist_id}", summary="A playlist and what is in it", responses=_NOT_FOUND
)
async def get_playlist(playlist_id: UUID, user: CurrentUser, library: Library) -> Playlist:
    opened = await library.open(user.user_id, playlist_id)
    summary = PlaylistSummary.model_validate(opened.playlist)
    return Playlist(
        **summary.model_dump(),
        items=[_item(item) for _, item in opened.items],
        missing_count=opened.missing_count,
    )


@router.patch(
    "/playlists/{playlist_id}", summary="Rename or describe a playlist", responses=_NOT_FOUND
)
async def change_playlist(
    playlist_id: UUID, body: PlaylistChange, user: CurrentUser, library: Library
) -> PlaylistSummary:
    return PlaylistSummary.model_validate(await library.change(user.user_id, playlist_id, body))


@router.delete(
    "/playlists/{playlist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a playlist for good",
    responses=_NOT_FOUND,
)
async def delete_playlist(playlist_id: UUID, user: CurrentUser, library: Library) -> None:
    await library.delete(user.user_id, playlist_id)


@router.post(
    "/playlists/{playlist_id}/items",
    summary="Add tracks and songs at the end",
    responses=_NOT_FOUND | _CONFLICT,
)
async def add_playlist_items(
    playlist_id: UUID, body: AddItems, user: CurrentUser, library: Library
) -> AddedItems:
    return AddedItems(added=await library.add_items(user.user_id, playlist_id, _refs(body.items)))


@router.put(
    "/playlists/{playlist_id}/items/order",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Put a playlist in a new order",
    responses=_NOT_FOUND | _CONFLICT,
)
async def order_playlist_items(
    playlist_id: UUID, body: ItemOrder, user: CurrentUser, library: Library
) -> None:
    await library.reorder(user.user_id, playlist_id, _refs(body.items))


@router.delete(
    "/playlists/{playlist_id}/items/{kind}/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Take a track or song out of a playlist",
    responses=_NOT_FOUND,
)
async def remove_playlist_item(
    playlist_id: UUID, kind: ItemKind, item_id: UUID, user: CurrentUser, library: Library
) -> None:
    await library.remove_item(user.user_id, playlist_id, ItemRef(kind, item_id))
