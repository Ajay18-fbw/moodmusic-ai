"""Provider-neutral interfaces and data (SYSTEM_ARCHITECTURE.md section 4.3).

An adapter only translates a provider's response into these types. Whether a track may enter the
catalogue is decided in `modules/catalog`, so the licence rules are the same for every provider.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol


class ProviderError(RuntimeError):
    """The provider could not be read. The message never contains credentials."""


@dataclass(frozen=True, slots=True)
class ProviderTrack:
    """One track as the provider describes it. `None` means the provider did not say."""

    external_id: str | None
    title: str | None
    artist_external_id: str | None
    artist_name: str | None
    album_external_id: str | None
    album_title: str | None
    album_image_url: str | None
    duration_ms: int | None
    release_date: date | None
    license_url: str | None  # exactly as the provider sent it
    source_page_url: str | None
    source_kind: Literal["stream", "file", "embed"]
    has_audio: bool  # the audio URL itself is never kept: it can expire or embed credentials
    download_allowed: bool | None
    genres: tuple[str, ...] = ()
    instruments: tuple[str, ...] = ()
    other_tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PlayableStream:
    """Where the browser can play a track right now. Never stored: it can expire."""

    url: str
    mime: str


class PlaybackProvider(Protocol):
    @property
    def name(self) -> str: ...

    async def resolve(self, external_ref: str) -> PlayableStream | None:
        """None when the provider no longer offers the track. Raises ProviderError if it is down."""
        ...


class CatalogProvider(Protocol):
    @property
    def name(self) -> str:
        """Stable key stored in the database, e.g. "jamendo"."""
        ...

    @property
    def display_name(self) -> str:
        """Name used in attribution, e.g. "Jamendo"."""
        ...

    @property
    def analysis_permitted(self) -> bool:
        """Whether the provider's terms let us fetch its audio for analysis."""
        ...

    def iter_pages(self, *, max_tracks: int) -> AsyncIterator[Sequence[ProviderTrack]]:
        """Yield up to `max_tracks` tracks, one page per provider request."""
        ...

    async def get_track(self, external_id: str) -> ProviderTrack | None: ...
