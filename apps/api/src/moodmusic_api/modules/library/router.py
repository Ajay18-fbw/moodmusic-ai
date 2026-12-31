from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from moodmusic_api.core.access import CurrentUser
from moodmusic_api.modules.catalog.router import Limit, Offset
from moodmusic_api.modules.catalog.schemas import TrackPage, page_response, track_response
from moodmusic_api.modules.feedback.tracks import TrackFeedbackService, TrackRating
from moodmusic_api.modules.library.schemas import (
    AddedTracks,
    AddTracks,
    Marks,
    NewPlaylist,
    Playlist,
    PlaylistChange,
    PlaylistList,
    PlaylistSummary,
    RatingRequest,
    TrackOrder,
)
from moodmusic_api.modules.library.service import LibraryService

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


def get_track_feedback(request: Request) -> TrackFeedbackService:
    service: TrackFeedbackService = request.app.state.track_feedback
    return service


Library = Annotated[LibraryService, Depends(get_library)]
Feedback = Annotated[TrackFeedbackService, Depends(get_track_feedback)]


@router.get("/me/marks", summary="IDs of every track the user liked, disliked or saved")
async def get_marks(user: CurrentUser, library: Library) -> Marks:
    return await library.marks(user.user_id)


@router.get("/me/ratings", summary="Liked or disliked tracks, the latest first")
async def list_rated_tracks(
    user: CurrentUser,
    library: Library,
    offset: Offset,
    rating: Annotated[TrackRating, Query()],
    limit: Limit = 20,
) -> TrackPage:
    return page_response(await library.rated_page(user.user_id, rating, limit=limit, offset=offset))


@router.put(
    "/me/ratings/{track_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Like a track, or say that it is not for you",
    responses=_NOT_FOUND,
)
async def rate_track(
    track_id: UUID, body: RatingRequest, user: CurrentUser, feedback: Feedback
) -> None:
    await feedback.rate(user.user_id, track_id, body.rating)


@router.delete(
    "/me/ratings/{track_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Take back a like or dislike",
)
async def remove_track_rating(track_id: UUID, user: CurrentUser, feedback: Feedback) -> None:
    await feedback.take_back(user.user_id, track_id)


@router.get("/me/library/tracks", summary="Saved tracks, the latest first")
async def list_saved_tracks(
    user: CurrentUser, library: Library, offset: Offset, limit: Limit = 20
) -> TrackPage:
    return page_response(await library.saved_page(user.user_id, limit=limit, offset=offset))


@router.put(
    "/me/library/tracks/{track_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Save a track",
    responses=_NOT_FOUND,
)
async def save_track(track_id: UUID, user: CurrentUser, library: Library) -> None:
    await library.save(user.user_id, track_id)


@router.delete(
    "/me/library/tracks/{track_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Take a track out of the saved ones",
)
async def unsave_track(track_id: UUID, user: CurrentUser, library: Library) -> None:
    await library.unsave(user.user_id, track_id)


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


@router.get("/playlists/{playlist_id}", summary="A playlist and its tracks", responses=_NOT_FOUND)
async def get_playlist(playlist_id: UUID, user: CurrentUser, library: Library) -> Playlist:
    opened = await library.open(user.user_id, playlist_id)
    summary = PlaylistSummary.model_validate(opened.playlist)
    return Playlist(
        **summary.model_dump(),
        tracks=[track_response(track) for track in opened.tracks],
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
    "/playlists/{playlist_id}/tracks",
    summary="Add tracks at the end",
    responses=_NOT_FOUND | _CONFLICT,
)
async def add_playlist_tracks(
    playlist_id: UUID, body: AddTracks, user: CurrentUser, library: Library
) -> AddedTracks:
    return AddedTracks(added=await library.add_tracks(user.user_id, playlist_id, body.track_ids))


@router.put(
    "/playlists/{playlist_id}/tracks/order",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Put the tracks in a new order",
    responses=_NOT_FOUND | _CONFLICT,
)
async def order_playlist_tracks(
    playlist_id: UUID, body: TrackOrder, user: CurrentUser, library: Library
) -> None:
    await library.reorder(user.user_id, playlist_id, body.track_ids)


@router.delete(
    "/playlists/{playlist_id}/tracks/{track_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Take a track out of a playlist",
    responses=_NOT_FOUND,
)
async def remove_playlist_track(
    playlist_id: UUID, track_id: UUID, user: CurrentUser, library: Library
) -> None:
    await library.remove_track(user.user_id, playlist_id, track_id)
