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

These commands now build the improved search of section 6, so they no longer reproduce this table.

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

## 6. Popularity ranking and misspellings (2026-12-30)

Same dump, same song lists. Two things are new.

**Popularity: how often a song is listened to on ListenBrainz** (CC0). There is no ready-made download of these counts, so `mm-ml spike song-listens` asks the public API, within its published limit.

- It has a total for each of the 1,998,397 artists. It then asked for the songs of every artist with at least 3,000 listens, up to 2,000 songs each: 13,767,541 songs, of which 10,675,805 have listens.
- The counts of a song's other recordings are added. The Beatles' "Yesterday" has 2,675 listens on its main ID and about 2 million on the others.
- 12,621,210 more songs have an **estimate**: their artist's listens, shared out over the artist's songs. Estimates alone are weaker. Among songs with the same title they put 33 of the 51 wanted songs first; real counts put 39 first.

**Misspellings:** a typed word also stands for words that sound alike in romanised Hindi and Punjabi ("chana", "channa"), or that differ by one letter. One space too many or too few is tried when nothing matches as typed.

The index has 32,314,037 songs in 6.9 GB and took 47.7 minutes to build.

| Typed | Test songs: first | first ten | Held-out songs: first | first ten |
|---|---|---|---|---|
| Title and artist | **49 of 51** (was 50) | 50 | **29 of 30** | 30 |
| Title only | **39 of 51** (was 15) | 46 | **18 of 30** | 25 |
| Misspelled | **16 of 17** (was 4) | 16 | **26 of 30** | 27 |

The [30 held-out songs](../../ml/configs/song_search_holdout_songs.csv) and [misspellings](../../ml/configs/song_search_holdout_typos.csv) were written before any result was seen, and were not used to choose the ranking values. The test songs were, so the held-out numbers are the fairer ones.

**Speed** on a developer laptop running on battery with a slowed processor: medians of 73 to 98 ms, slowest 427 ms. For 705 unfinished searches, as somebody types, the median is 56 ms, 95% take under 174 ms and the slowest took 963 ms ("Birds of a Feat"). The files had been read before, so this is not the speed right after a restart. The search got slower than in section 5 because it also looks for other spellings.

1. **Common titles stay hard for Punjabi songs.** "Lover", "Levels", "Insane" and "Lemonade" are also titles of songs with far more ListenBrainz listens, whose users are mostly not in India. The title with the first letters of the artist finds the Punjabi song.
2. **Title and artist lost one first place** to a better answer: "Yeh Sham Mastani", the same Kishore Kumar song under a more popular spelling.
3. **"Don't Look" by Karan Aujla is not in the dump**, so no ranking can find it.
4. **Still missed:** "chaiya chaiya", and in the held-out list "tumse hi" (for "Tum Se Hi"), "dil diya gallan" and "karan ojla", each typed with the rest of the name.

**Ranking values.** 5,880 combinations were compared on the test songs. 3,290 of them give the best result, so the exact values matter little; round ones from the middle of the good range were taken.

**Conclusion:** good enough for the API, which uses it when `MM_SONG_INDEX` is set. A preference for the user's own language would help the common titles most.
