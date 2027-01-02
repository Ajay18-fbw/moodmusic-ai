# ADR-013: Playlists play YouTube songs one after another

- **Status:** Accepted. The product owner chose playlist playback with a visible video (2027-01-02); the script below is how it is built
- **Context links:** [ADR-012](0012-youtube-player-for-songs.md), [DATA_SOURCES.md](../../DATA_SOURCES.md) §5.4

## Context

Playlists can hold catalogue tracks and songs from song reports. ADR-012 plays a song only on its report page, so each song of a playlist had to be opened by hand.

## Decision

- A playlist with songs has its own player on the playlist page. It follows the playlist's order. Songs open in YouTube's player there, and tracks go to our player bar.
- To know when a video ends, we load **YouTube's own script** (`https://www.youtube.com/iframe_api`), the documented way. Like the player, it is loaded only after the listener presses Play on a playlist with songs. Song report pages still do without it.
- The next video starts only while the browser tab can be seen, and the page scrolls to the player first. YouTube asks that a player be visible before it starts by itself.

## Consequences

- YouTube songs stop when the page is left, and the playlist waits at the next YouTube song while another tab is in front. Listening in the background is not possible, by YouTube's rules.
- YouTube's script runs inside our page. It could read what the page shows, unlike the player, which is shut off in its frame. The Content-Security-Policy must allow `https://www.youtube.com` in `script-src` for this.
- If the script is blocked, for example by an ad blocker, the songs still play, and the listener presses Next.
- Each song that nobody played in the last 28 days costs one of the 100 searches a day, when its turn comes. Songs without a video are skipped, and three failures in a row stop the playlist.

## Considered instead

- **YouTube's own playlists in the player:** cannot mix in catalogue tracks, or try another video when one is blocked.
- **Reading the frame's messages without the script:** works today, but is not documented.
