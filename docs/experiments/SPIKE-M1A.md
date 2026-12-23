# SPIKE-M1a: Is there enough data for song reports?

- **Status:** Done (2026-12-22). All numbers are **real**, from the live services.
- **Question:** if a user searches for a well-known Hindi, Punjabi or English song, what can a report show? ([ADR-011](../adr/0011-song-reports-musicbrainz-jamendo.md))
- **Songs:** 51, 17 per language, released 1964–2024 ([`ml/configs/coverage_songs.csv`](../../ml/configs/coverage_songs.csv)). The list was fixed before the first lookup. Metadata only; no audio was touched.

```powershell
py -m uv run mm-ml spike coverage   # resumes where it stopped; about 12 minutes on a busy day
```

## 1. Results

| Songs with... | Hindi | Punjabi | English | All |
|---|---|---|---|---|
| **MusicBrainz:** song found | 17 of 17 | 17 of 17 | 17 of 17 | **51 of 51** |
| album | 17 | 17 | 17 | 51 |
| a year | 16 | 17 | 17 | 50 |
| the expected year (±1) | 15 | 16 | 17 | 48 |
| **AcousticBrainz:** tempo, key and mood estimates | 8 | **2** | 13 | **23 of 51** |

## 2. MusicBrainz: the data is good, the live search is not

1. **Every song was found**, but these are famous songs. Lesser-known ones will do worse.
2. **The live service refused more than half of our requests.** Of 114 search attempts, 49 were answered; 61 got "server busy" (HTTP 503) and 4 lost the connection. A first run had already given up after 3 songs. The limit it reported was global, not ours. A search box that calls it live would often be slow or fail.
3. **Spelling matters.** "A.R. Rahman" found nothing, because MusicBrainz writes "A. R. Rahman". Search must ignore punctuation and spacing.
4. **The first date is not always the right one.** One title often covers the original, remixes, live versions and even other songs ("Happy Gru" for "Happy"). The command prefers the exact title, but "Lag Ja Gale" still shows 2006, because the 1960s original is filed as "Lag Ja Gale Se". "Yeh Shaam Mastani" has no date at all. The third mismatch, "Dil Luteya" (2008, expected 2011), may be a mistake in our list: its expected years come from memory.

## 3. AcousticBrainz: too few songs, and moods we should not show

1. **Nothing after mid-2022.** Collection stopped then, so none of the 10 songs from 2022 or later has data. Punjabi has only 2 songs of 17.
2. **The mood estimates are visibly wrong for well-known songs.** Adele's heartbreak ballad "Someone Like You" gets "happy" 1.00. Pharrell's "Happy" gets "happy" 0.40 and "relaxed" 0.70. This is a look at a few songs, not a measured error rate, but it agrees with MetaBrainz no longer standing behind the data.
3. **Tempo can be half or double.** "Someone Like You" shows 135 BPM and "Blinding Lights" 85.5; a listener would tap about half and twice that.

## 4. What this means for song reports

| Decision | Recommendation |
|---|---|
| MusicBrainz for song identity | **Go**, with a local copy instead of live search |
| Mood in a report | **Listener ratings only.** No estimate is available that we can trust. |
| AcousticBrainz moods (FR-REP-08) | **Drop them.** Tempo and key could stay as labelled estimates later. |
| Most reports at launch | Title, artist, album, usually a year, and "not enough data yet" for mood until people rate songs (PRD R15) |

**The local copy.** MetaBrainz publishes [canonical metadata](https://musicbrainz.org/doc/Canonical_MusicBrainz_data) for this purpose: CC0, 2 GB compressed, new files twice a month. It has title, artist, album, MusicBrainz IDs and a `combined_lookup` column without punctuation, which also solves the "A. R. Rahman" problem. **It has no year**, so the year still comes from one API call per song, made in the background and then stored. Section 5 tests it.

## 5. Test of the local copy (2026-12-22)

The dump of 2026-12-17 (2,379,578,851 bytes) matches the SHA-256 that MetaBrainz publishes ([manifest](../../data/manifests/musicbrainz_canonical.yaml)). The index holds 32,314,037 songs in a 7.2 GB SQLite file and took 15.7 minutes to build on a developer laptop.

```powershell
py -m uv run mm-ml spike song-index <canonical_musicbrainz_data.csv> <songs.db>   # keep both outside the repository
py -m uv run mm-ml spike song-search <songs.db>
```

| Typed | Searches | Right song first | In the first ten | Median time | Slowest |
|---|---|---|---|---|---|
| Title and artist | 51 | **50** | **50** | 6.7 ms | 2,326 ms |
| Title only | 51 | **15** | **34** | 32.0 ms | 340 ms |
| Misspelled | 17 | **4** | **4** | 1.5 ms | 258 ms |

A second run found the same songs, with medians of 1.8, 11.3 and 1.9 ms and a slowest search of 2,531 ms. The index had just been built, so neither run shows the speed right after a restart.

1. **Title and artist works.** The one miss is "Don't Look" by Karan Aujla; the search returned only "Don't Look 2".
2. **Title only ranks badly.** 17 songs were not in the first ten, among them "Yesterday", "Someone Like You" and "Flowers". Many songs share these titles, and the dump's priority score does not follow popularity.
3. **Misspellings mostly fail:** 13 of 17. The search needs every typed word to match, so one wrong letter usually gives no result. The scoring is strict too: "kal ho na ho" did list a Sonu Nigam recording third, under a different spelling, and counts as a miss.
4. **One search is slow.** "Dil Luteya Jazzy B" took over two seconds; the next slowest with title and artist took 67 ms in a separate check. The likely cause: the last word may be unfinished, so "B" matches every word that starts with b.

**Conclusion:** a local copy can replace live search when people type title and artist. Before it goes into the API it needs a popularity signal for title-only searches and typo tolerance (for example trigram matching). These are 51 famous songs and 17 hand-written misspellings, so treat the numbers as a first check.
