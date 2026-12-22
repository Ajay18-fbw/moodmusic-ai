"""M1a coverage test: how much is known about songs people actually search for (ADR-011).

Looks a fixed song list up in MusicBrainz (identity: title, artist, album, year) and checks which
matching recordings have AcousticBrainz features. Metadata only; no audio is touched.
"""

from __future__ import annotations

import csv
import json
import re
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

MUSICBRAINZ = "https://musicbrainz.org/ws/2/recording"
ACOUSTICBRAINZ = "https://acousticbrainz.org/api/v1"
MIN_INTERVAL_SECONDS = 1.1
"""MusicBrainz allows about one request per second per IP address."""
MAX_ATTEMPTS = 25
MAX_WAIT_SECONDS = 4.0
BULK_LIMIT = 25
GENERIC_USER_AGENT = "song-coverage-check/0.1"
LOW_LEVEL_FEATURES = "rhythm.bpm;tonal.key_key;tonal.key_scale"
MOODS = ("mood_happy", "mood_sad", "mood_relaxed", "mood_aggressive")


@dataclass(frozen=True, slots=True)
class Song:
    language: str
    title: str
    artist: str
    year: int


def read_songs(path: Path) -> list[Song]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            Song(row["language"], row["title"], row["artist"], int(row["year"]))
            for row in csv.DictReader(handle)
        ]


def words(text: str) -> list[str]:
    """Lower-case words without accents or punctuation; other scripts are kept."""
    plain = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )
    return re.sub(r"[^\w\s]|_", " ", re.sub(r"['\u2019.]", "", plain)).split()


def closeness(song: Song, recording: Mapping[str, Any]) -> int:
    """0: the same title. 1: the same title plus a note in brackets or after a dash. 2: longer.

    Level 1 is often a remix or live version, and level 2 can be another song ("Happy Gru"), so
    facts come from the closest level that exists.
    """
    title, wanted = str(recording.get("title", "")), words(song.title)
    if words(title) == wanted:
        return 0
    base = re.split(r"\s[-\u2013]\s|[(\[]", title, maxsplit=1)[0]
    return 1 if words(base) == wanted else 2


def matches(song: Song, recording: Mapping[str, Any]) -> bool:
    """The title starts with the wanted words, and a credited artist has the wanted name.

    Titles often carry extras ("... (from Aashiqui 2)"), so a prefix is enough. Artists are also
    compared by alias and without spaces, because spellings vary ("Sidhu Moosewala").
    """
    wanted = words(song.title)
    if words(str(recording.get("title", "")))[: len(wanted)] != wanted:
        return False
    target = "".join(words(song.artist))
    names: list[str] = []
    for credit in recording.get("artist-credit") or []:
        artist = credit.get("artist") or {}
        names += [credit.get("name", ""), artist.get("name", "")]
        names += [alias.get("name", "") for alias in artist.get("aliases") or []]
    return any(target in "".join(words(name)) for name in names if name)


def _quoted(text: str) -> str:
    return '"' + re.sub(r'(["\\])', r"\\\1", text) + '"'


def exact_query(song: Song) -> str:
    return f"recording:{_quoted(song.title)} AND artist:{_quoted(song.artist)}"


def title_query(song: Song) -> str:
    """Leaves the artist to ``matches``: MusicBrainz tells "A.R. Rahman" and "A. R. Rahman" apart."""
    return f"recording:{_quoted(song.title)}"


def loose_query(song: Song) -> str:
    """Fuzzy words, for spelling differences ("Raatan" / "Raataan")."""
    title = " AND ".join(f"recording:{w}~" for w in words(song.title))
    artist = " AND ".join(f"artist:{w}~" for w in words(song.artist))
    return f"{title} AND {artist}"


class ServerBusyError(RuntimeError):
    pass


@dataclass(slots=True)
class PoliteClient:
    """One request at a time, spaced out, with patient retries when the server is busy."""

    http: httpx.Client
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    statuses: Counter[str] = field(default_factory=Counter)
    _last: float | None = None

    def get(self, url: str, params: Mapping[str, str]) -> Any:
        host = httpx.URL(url).host
        for attempt in range(MAX_ATTEMPTS):
            if self._last is not None:
                self.sleep(max(0.0, self._last + MIN_INTERVAL_SECONDS - self.clock()))
            try:
                response = self.http.get(url, params=dict(params))
            except httpx.TransportError as error:
                self.statuses[f"{host} {type(error).__name__}"] += 1
                response = None
            self._last = self.clock()
            if response is not None:
                self.statuses[f"{host} {response.status_code}"] += 1
                if response.status_code == 200:
                    return response.json()
                if response.status_code not in (429, 503):
                    response.raise_for_status()
            header = response.headers.get("Retry-After", "") if response is not None else ""
            asked = float(header) if header.isdigit() else 0.0
            self.sleep(max(asked, min(2.0**attempt, MAX_WAIT_SECONDS)))
        raise ServerBusyError(f"{host} stayed busy for {MAX_ATTEMPTS} attempts")


def look_up(client: PoliteClient, song: Song) -> dict[str, Any]:
    """Every matching recording, from the strictest query that finds one."""
    routes = (
        ("exact", exact_query(song)),
        ("title", title_query(song)),
        ("loose", loose_query(song)),
    )
    for route, query in routes:
        answer = client.get(MUSICBRAINZ, {"query": query, "fmt": "json", "limit": "100"})
        found = [r for r in answer.get("recordings", []) if matches(song, r)]
        if found:
            return {"route": route, "recordings": found}
    return {"route": None, "recordings": []}


def facts(song: Song, recordings: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """What a report could show, and whether the earliest year is right within one year."""
    closest = min((closeness(song, r) for r in recordings), default=0)
    years = [
        int(str(r["first-release-date"])[:4])
        for r in recordings
        if closeness(song, r) == closest and str(r.get("first-release-date") or "")[:4].isdigit()
    ]
    year = min(years) if years else None
    return {
        "recordings": len(recordings),
        "has_album": any(r.get("releases") for r in recordings),
        "year": year,
        "year_right": year is not None and abs(year - song.year) <= 1,
    }


def _batches(ids: Sequence[str]) -> Iterable[Sequence[str]]:
    return (ids[i : i + BULK_LIMIT] for i in range(0, len(ids), BULK_LIMIT))


def submission_counts(client: PoliteClient, ids: Sequence[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for batch in _batches(ids):
        answer = client.get(f"{ACOUSTICBRAINZ}/count", {"recording_ids": ";".join(batch)})
        counts |= {
            key: int(value["count"])
            for key, value in answer.items()
            if isinstance(value, dict) and "count" in value
        }
    return counts


def features_for(client: PoliteClient, ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Tempo, key and mood estimates of the first submission of each recording."""
    found: dict[str, dict[str, Any]] = defaultdict(dict)
    for batch in _batches(ids):
        joined = {"recording_ids": ";".join(batch)}
        low = client.get(f"{ACOUSTICBRAINZ}/low-level", {**joined, "features": LOW_LEVEL_FEATURES})
        high = client.get(f"{ACOUSTICBRAINZ}/high-level", joined)
        for mbid in batch:
            answer = (low.get(mbid) or {}).get("0") or {}
            rhythm, tonal = answer.get("rhythm") or {}, answer.get("tonal") or {}
            if "bpm" in rhythm:
                found[mbid]["bpm"] = round(float(rhythm["bpm"]), 1)
            if "key_key" in tonal:
                found[mbid]["key"] = f"{tonal['key_key']} {tonal['key_scale']}"
            moods = ((high.get(mbid) or {}).get("0") or {}).get("highlevel") or {}
            for mood in MOODS:
                if mood in moods:
                    name = mood.removeprefix("mood_")
                    found[mbid][name] = round(float(moods[mood]["all"][name]), 2)
    return dict(found)


def run(
    client: PoliteClient, songs: Sequence[Song], cache: Path, echo: Callable[[str], None]
) -> list[dict[str, Any]]:
    """Look every song up. Lookups are cached, so an interrupted run continues where it stopped.

    A song that cannot be looked up is not "missing": the run stops without totals until all are.
    """
    saved: dict[str, Any] = json.loads(cache.read_text(encoding="utf-8")) if cache.is_file() else {}
    for song in songs:
        key = f"{song.artist} - {song.title}"
        if key not in saved:
            before = client.statuses.copy()
            try:
                entry = look_up(client, song)
            except ServerBusyError as error:
                echo(f"  busy, skipped for now  {key} ({error})")
                continue
            saved[key] = {**entry, "http": dict(client.statuses - before)}
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
            echo(f"{len(saved[key]['recordings']):3d} recordings  {key}")
    waiting = [s for s in songs if f"{s.artist} - {s.title}" not in saved]
    if waiting:
        raise ServerBusyError(
            f"{len(waiting)} of {len(songs)} songs not looked up yet; run it again"
        )
    ids = sorted({r["id"] for s in songs for r in saved[f"{s.artist} - {s.title}"]["recordings"]})
    counts = submission_counts(client, ids)
    rows = []
    for song in songs:
        entry = saved[f"{song.artist} - {song.title}"]
        levels = {r["id"]: closeness(song, r) for r in entry["recordings"]}
        closest = min(levels.values(), default=0)
        # A longer title counts only when it is all there is: it may be another song.
        usable = [i for i, level in levels.items() if level < 2 or closest == 2]
        analysed = [mbid for mbid in usable if counts.get(mbid, 0) > 0]
        best = min(analysed, key=lambda mbid: (levels[mbid], -counts[mbid]), default=None)
        rows.append(
            {
                "language": song.language,
                "title": song.title,
                "artist": song.artist,
                "expected_year": song.year,
                "route": entry["route"],
                "http": entry.get("http", {}),
                **facts(song, entry["recordings"]),
                "analysed_recordings": len(analysed),
                "best": best,
            }
        )
    features = features_for(client, [row["best"] for row in rows if row["best"]])
    for row in rows:
        row["features"] = features.get(row["best"], {})
    return rows


def summarise(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[row["language"]].append(row)
        groups["All"].append(row)
    return {
        name: {
            "songs": len(group),
            "found": sum(r["recordings"] > 0 for r in group),
            "with_album": sum(r["has_album"] for r in group),
            "with_year": sum(r["year"] is not None for r in group),
            "year_right": sum(r["year_right"] for r in group),
            "with_tempo_and_key": sum({"bpm", "key"} <= set(r["features"]) for r in group),
            "with_mood": sum("happy" in r["features"] for r in group),
        }
        for name, group in groups.items()
    }
