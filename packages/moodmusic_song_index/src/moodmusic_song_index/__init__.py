"""Local song search on MusicBrainz's canonical metadata (ADR-011).

The ML package builds the search file and measures it; the API only reads it. Both use this
package, so the measured search is exactly the one users get.
"""

from moodmusic_song_index.build import BuildReport, SourceSong, build
from moodmusic_song_index.search import Hit, IndexFormatError, SongIndex

__all__ = ["BuildReport", "Hit", "IndexFormatError", "SongIndex", "SourceSong", "build"]
