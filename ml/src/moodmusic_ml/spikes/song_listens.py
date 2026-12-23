"""How often songs are listened to, from ListenBrainz (CC0), to rank the local song search.

ListenBrainz offers no download of these counts, and asking for all 32 million songs would take
too many requests. So the counts of the artists come first, and then only the songs of the most
played artists are asked for. MusicBrainz often keeps several recordings of one song, and
ListenBrainz counts each on its own, so their counts are added up.

ListenBrainz has few listeners in India, so that selection alone would leave out Hindi and Punjabi
music. Every other song gets an estimate: the artist's listens, shared out over the artist's songs,
with a larger share for songs that have more recordings.

Every answer is stored at once; a run that stops continues where it was.
"""

from __future__ import annotations

import csv
import re
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from itertools import batched, islice
from pathlib import Path
from typing import Literal

import httpx

API = "https://api.listenbrainz.org/1/popularity"
USER_AGENT = "song-listens/0.1"
BATCH = 1000  # the most the API accepts
WORKERS = 4
MIN_INTERVAL_SECONDS = 0.4  # the published limit is 30 requests per 10 seconds
MAX_REFUSALS = 8  # "busy" answers in a row; each wait is twice as long
MAX_LOST_CONNECTIONS = 40  # about half of the connections failed on 2026-12-23
MAX_SONGS = 1_000_000

Kind = Literal["artist", "recording"]
_MBID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


@dataclass(frozen=True, slots=True)
class ListensReport:
    artists: int
    songs_asked: int
    songs_with_listens: int
    songs_estimated: int
    least_played_artist: int  # listens of the last artist whose songs were asked for


class ListenBrainz:
    """Listen counts by ID. Shares one rate limit between threads."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx.Client(
            timeout=60, headers={"User-Agent": USER_AGENT}, transport=transport
        )
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_request = 0.0

    def close(self) -> None:
        self._client.close()

    def counts(self, kind: Kind, mbids: list[str]) -> dict[str, int]:
        """Listens per ID; 0 when ListenBrainz has none."""
        refusals = lost_connections = 0
        problem = ""
        while refusals < MAX_REFUSALS and lost_connections < MAX_LOST_CONNECTIONS:
            self._wait_for_turn()
            try:
                response = self._client.post(f"{API}/{kind}", json={f"{kind}_mbids": mbids})
            except httpx.TransportError as exc:
                problem = type(exc).__name__
                lost_connections += 1
                self._sleep(1)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                problem = f"HTTP {response.status_code}"
                refusals += 1
                self._sleep(
                    max(2**refusals, _seconds(response.headers.get("X-RateLimit-Reset-In")))
                )
                continue
            response.raise_for_status()
            listens = {
                row[f"{kind}_mbid"]: int(row["total_listen_count"] or 0) for row in response.json()
            }
            return {mbid: listens.get(mbid, 0) for mbid in mbids}
        raise RuntimeError(f"ListenBrainz did not answer: {problem}")

    def _wait_for_turn(self) -> None:
        with self._lock:
            now = time.monotonic()
            turn = max(now, self._next_request)
            self._next_request = turn + MIN_INTERVAL_SECONDS
        if turn > now:
            self._sleep(turn - now)


def collect(
    canonical_csv: Path,
    redirects_csv: Path,
    output: Path,
    *,
    source: ListenBrainz,
    max_songs: int = MAX_SONGS,
    progress: Callable[[str], None] = print,
) -> ListensReport:
    """Write `recording_mbid,listens,measured`; `measured` is 0 for an estimate."""
    output.parent.mkdir(parents=True, exist_ok=True)
    store = sqlite3.connect(output.with_suffix(".progress.db"))
    try:
        for kind in ("artist", "recording"):
            store.execute(
                f"CREATE TABLE IF NOT EXISTS {kind} "
                "(mbid TEXT PRIMARY KEY, listens INTEGER) WITHOUT ROWID"
            )
        songs_by_artist: Counter[str] = Counter()
        for _, artists in _songs(canonical_csv):
            songs_by_artist.update(artists)
        progress(f"{len(songs_by_artist):,} artists")
        _fetch(store, source, "artist", songs_by_artist, progress)

        chosen: set[str] = set()
        room, least = max_songs, 0
        for artist, listens in store.execute(
            "SELECT mbid, listens FROM artist WHERE listens > 0 ORDER BY listens DESC, mbid"
        ):
            if songs_by_artist[artist] > room:
                continue
            room -= songs_by_artist[artist]
            chosen.add(artist)
            least = listens
        artist_listens = dict(store.execute("SELECT mbid, listens FROM artist WHERE listens > 0"))
        songs = {mbid for mbid, artists in _songs(canonical_csv) if not chosen.isdisjoint(artists)}
        progress(f"{len(songs):,} songs by {len(chosen):,} artists with {least:,} or more listens")

        recordings = dict(_redirects(redirects_csv, songs)) | {mbid: mbid for mbid in songs}
        _fetch(store, source, "recording", recordings, progress)

        totals: Counter[str] = Counter()
        for mbid, listens in store.execute("SELECT mbid, listens FROM recording WHERE listens > 0"):
            if (song := recordings.get(mbid)) is not None:
                totals[song] += listens
    finally:
        store.close()

    estimated = 0
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["recording_mbid", "listens", "measured"])
        writer.writerows((mbid, listens, 1) for mbid, listens in totals.items())
        for mbid, listens in _estimates(canonical_csv, redirects_csv, artist_listens):
            if mbid not in songs:
                writer.writerow((mbid, listens, 0))
                estimated += 1
    return ListensReport(len(songs_by_artist), len(songs), len(totals), estimated, least)


def _estimates(
    canonical_csv: Path, redirects_csv: Path, artist_listens: dict[str, int]
) -> Iterator[tuple[str, int]]:
    """Each song's share of its artist's listens, by its number of recordings."""
    with redirects_csv.open(encoding="utf-8", newline="") as handle:
        others = Counter(row["canonical_recording_mbid"] for row in csv.DictReader(handle))
    recordings: Counter[str] = Counter()
    for mbid, artists in _songs(canonical_csv):
        for artist in artists:
            recordings[artist] += 1 + others[mbid]
    for mbid, artists in _songs(canonical_csv):
        shares = [artist_listens.get(artist, 0) / recordings[artist] for artist in artists]
        listens = round(max(shares, default=0) * (1 + others[mbid]))
        if listens > 0:
            yield mbid, listens


def _songs(canonical_csv: Path) -> Iterator[tuple[str, list[str]]]:
    with canonical_csv.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            yield row["recording_mbid"], _MBID.findall(row["artist_mbids"])


def _redirects(redirects_csv: Path, songs: set[str]) -> Iterator[tuple[str, str]]:
    with redirects_csv.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["canonical_recording_mbid"] in songs:
                yield row["recording_mbid"], row["canonical_recording_mbid"]


def _fetch(
    store: sqlite3.Connection,
    source: ListenBrainz,
    kind: Kind,
    mbids: Iterable[str],
    progress: Callable[[str], None],
) -> None:
    known = {mbid for (mbid,) in store.execute(f"SELECT mbid FROM {kind}")}  # noqa: S608
    missing = [mbid for mbid in mbids if mbid not in known]
    batches = batched(missing, BATCH)
    total = -(-len(missing) // BATCH)
    progress(f"{kind}: {len(known):,} known, {total:,} requests to make")
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        running: set[Future[dict[str, int]]] = set()
        while True:
            for batch in islice(batches, WORKERS * 2 - len(running)):
                running.add(pool.submit(source.counts, kind, list(batch)))
            if not running:
                return
            finished, running = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                store.executemany(
                    f"INSERT OR REPLACE INTO {kind} VALUES (?, ?)",  # noqa: S608
                    future.result().items(),
                )
                done += 1
                if done % 100 == 0:
                    progress(f"{kind}: {done:,} of {total:,}")
            store.commit()


def _seconds(header: str | None) -> float:
    try:
        return float(header or 0)
    except ValueError:
        return 0.0
