# ADR-011: Song reports for mainstream music; MusicBrainz for search, Jamendo for training

- **Status:** Accepted in direction by the product owner (2026-12-22). PRD and roadmap updated; schema and API specification follow in M1a.
- **Context links:** [ADR-005](0005-provider-adapters-no-spotify-mvp.md), [DATA_SOURCES.md](../../DATA_SOURCES.md)

## Context

The product owner wants users to search for mainstream songs (for example by Arijit Singh) and get a report on each one. Jamendo has independent artists only. Spotify's policy forbids analysing its content or training on it, and a Premium account does not change that.

## Decision

- **Main feature:** search for a song, get a report.
- **MusicBrainz** supplies search and song identity: title, artist, album, year.
- **Jamendo** music is the training side, through the MTG-Jamendo research dataset (mood/theme tags), next to DEAM (valence/arousal ratings). It also stays the source of full in-app playback.
- **Mainstream songs** open in the user's own music app through outbound links. We do not play or analyse their audio. *(Changed by [ADR-012](0012-youtube-player-for-songs.md): they also play in YouTube's own player.)*
- **Report content:** MusicBrainz facts; AcousticBrainz features where they exist, labelled as estimates; listener mood ratings; the user's own check-in patterns, worded as patterns and not causes. Missing data is shown as "not enough data yet".

## Consequences

- The trained model needs audio, so it cannot score mainstream songs. It covers Jamendo tracks only, unless we get lawful access to other audio.
- Audio from the Jamendo API is not analysed until Jamendo confirms it is allowed. Models trained on DEAM or MTG-Jamendo are for non-commercial use.
- Reports on new or less-covered songs will be thin until users add ratings.

## Open checks

- AcousticBrainz: **measured 2026-12-22** ([SPIKE-M1A](../experiments/SPIKE-M1A.md)). It covers 23 of 51 well-known songs, only 2 of 17 Punjabi ones and none from 2022 on, and some moods are plainly wrong. Recommendation: do not show its moods.
- MusicBrainz knew all 51 songs, but its live API refused more than half of our requests. Recommendation: search a local copy of its CC0 canonical metadata (2 GB) and use the API only for details such as the year. **Built 2026-12-30**, ranked by ListenBrainz listen counts (CC0).
