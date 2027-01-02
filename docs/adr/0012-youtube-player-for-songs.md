# ADR-012: Famous songs play in YouTube's own player

- **Status:** Accepted by the product owner (2026-12-23); extended to playlist pages by [ADR-013](0013-playlists-with-youtube-songs.md)
- **Context links:** [ADR-005](0005-provider-adapters-no-spotify-mvp.md), [ADR-011](0011-song-reports-musicbrainz-jamendo.md), [DATA_SOURCES.md](../../DATA_SOURCES.md) §5.4

## Context

Song reports cover mainstream songs, but MusicBrainz has no audio, so ADR-011 only linked to other apps. The product owner wants to play these songs inside the app.

## Decision

- A song page has a Play button that opens **YouTube's embedded player** on that page.
- Our server finds the videos with the YouTube Data API and the operator's own key (`MM_YOUTUBE_API_KEY`), and only when somebody presses Play.
- This changes one line of ADR-011: we now play mainstream songs, but only through YouTube. We still never fetch, store or analyse their audio.

## Considered instead

- **Apple's 30-second previews:** only for promoting the song, next to a store badge. Not full songs.
- **Spotify's embed:** its documentation does not say when full songs play, and its guidelines restrict linking (DATA_SOURCES.md §5.3).
- **Taking the audio out of YouTube:** forbidden by its policies.

## Consequences

- The video must stay visible, so these songs cannot join the queue or the player bar, and they stop when the page is left. Ads can appear.
- Google allows 100 new searches a day for the whole app. A found song is remembered for 28 days, because YouTube's data may be kept for 30 at most.
- The match is a guess from title, artist and length, so the page offers the other videos YouTube found.
- YouTube sees the listener's IP address, but only after they press Play.
- Before a public launch: a privacy policy that names YouTube, consent to it, and a look at the "made for kids" rule.
