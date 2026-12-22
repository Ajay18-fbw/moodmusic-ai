"""Spike A: Jamendo catalogue feasibility (DEVELOPMENT_ROADMAP.md item 0.8).

Metadata only, through the official v3.0 API, within its non-commercial terms (DATA_SOURCES.md
section 3). No audio is downloaded here. The client ID comes from MM_JAMENDO_CLIENT_ID, is never
logged or written to reports, and is redacted from error messages. Stream URLs returned by the
API can embed it, so the playback test page is written under the git-ignored data/ folder only.
"""

from __future__ import annotations

import html
import logging
import re
import statistics
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

API_BASE = "https://api.jamendo.com/v3.0"
MAX_PAGE_SIZE = 200
REDACTED = "[REDACTED]"

# Licence codes seeded by apps/api migrations 0001 and 0003 (catalog.licenses). Kept in sync by hand for the
# spike; the spike reports any licence the catalogue uses that is not seeded yet.
SEEDED_LICENCE_CODES = frozenset(
    {"CC0-1.0"}
    | {
        f"CC-{kind}-{version}"
        for kind in ("BY", "BY-SA", "BY-ND", "BY-NC", "BY-NC-SA", "BY-NC-ND")
        for version in ("4.0", "3.0", "2.5", "2.0", "1.0")
    }
)

_CC_LICENCE = re.compile(
    r"creativecommons\.org/licenses/(?P<kind>by(?:-nc)?(?:-sa|-nd)?)/(?P<version>\d\.\d)", re.I
)
_CC0 = re.compile(r"creativecommons\.org/publicdomain/zero/1\.0", re.I)


class JamendoError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class LicenceInfo:
    code: str
    commercial_use: bool
    url: str


def parse_cc_licence(url: str | None) -> LicenceInfo | None:
    if not url:
        return None
    if _CC0.search(url):
        return LicenceInfo("CC0-1.0", commercial_use=True, url=url)
    match = _CC_LICENCE.search(url)
    if match is None:
        return None
    kind = match.group("kind").upper()
    return LicenceInfo(
        code=f"CC-{kind}-{match.group('version')}",
        commercial_use="NC" not in kind.split("-"),
        url=url,
    )


def _is_web_url(value: object) -> bool:
    return isinstance(value, str) and urlparse(value).scheme in {"http", "https"}


@dataclass(frozen=True, slots=True)
class TrackAssessment:
    track_id: str
    licence: LicenceInfo | None
    has_attribution: bool
    has_source_page: bool
    has_stream: bool
    download_allowed: bool | None
    duration_s: float | None
    genre_tag_count: int
    other_tag_count: int
    vocal_instrumental: str | None
    rejection_reasons: tuple[str, ...] = field(default_factory=tuple)

    @property
    def accepted(self) -> bool:
        return not self.rejection_reasons


def assess_track(raw: Mapping[str, Any]) -> TrackAssessment:
    """Apply the M1 ingestion rules (FR-CAT-04): licence, attribution and source page required."""
    licence = parse_cc_licence(raw.get("license_ccurl"))
    has_attribution = bool(str(raw.get("artist_name") or "").strip())
    has_source_page = _is_web_url(raw.get("shareurl")) or _is_web_url(raw.get("shorturl"))
    has_stream = _is_web_url(raw.get("audio"))
    musicinfo = raw.get("musicinfo") or {}
    tags = musicinfo.get("tags") or {} if isinstance(musicinfo, Mapping) else {}
    genres = tags.get("genres") or [] if isinstance(tags, Mapping) else []
    others = [
        *(tags.get("instruments") or [] if isinstance(tags, Mapping) else []),
        *(tags.get("vartags") or [] if isinstance(tags, Mapping) else []),
    ]

    reasons = []
    if not raw.get("license_ccurl"):
        reasons.append("missing_licence")
    elif licence is None:
        reasons.append("unrecognised_licence")
    if not has_attribution:
        reasons.append("missing_attribution")
    if not has_source_page:
        reasons.append("missing_source_page")
    if not has_stream:
        reasons.append("missing_stream")

    try:
        duration = float(raw["duration"]) if raw.get("duration") not in (None, "") else None
    except (TypeError, ValueError):
        duration = None
    download = raw.get("audiodownload_allowed")
    return TrackAssessment(
        track_id=str(raw.get("id", "")),
        licence=licence,
        has_attribution=has_attribution,
        has_source_page=has_source_page,
        has_stream=has_stream,
        download_allowed=download if isinstance(download, bool) else None,
        duration_s=duration,
        genre_tag_count=len(genres),
        other_tag_count=len(others),
        vocal_instrumental=(
            musicinfo.get("vocalinstrumental") if isinstance(musicinfo, Mapping) else None
        ),
        rejection_reasons=tuple(reasons),
    )


@dataclass
class FetchStats:
    requests: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    http_statuses: Counter[int] = field(default_factory=Counter)


def redact(text: str, secret: str) -> str:
    return text.replace(secret, REDACTED) if secret else text


def fetch_tracks(
    client: httpx.Client,
    client_id: str,
    *,
    total: int,
    order: str = "popularity_total",
    page_size: int = MAX_PAGE_SIZE,
    pause_s: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[dict[str, Any]], FetchStats]:
    """Page through /tracks politely (one request per ``pause_s``). Raises JamendoError on failure."""
    if not client_id:
        raise JamendoError("MM_JAMENDO_CLIENT_ID is not set")
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be 1..{MAX_PAGE_SIZE}")
    # httpx logs full request URLs at INFO, and ours carry the client ID.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    stats = FetchStats()
    tracks: list[dict[str, Any]] = []
    while len(tracks) < total:
        limit = min(page_size, total - len(tracks))
        params: dict[str, str | int] = {
            "client_id": client_id,
            "format": "json",
            "limit": limit,
            "offset": len(tracks),
            "order": order,
            "include": "musicinfo licenses",
            "audioformat": "mp32",
        }
        started = time.perf_counter()
        try:
            response = client.get(f"{API_BASE}/tracks/", params=params)
        except httpx.HTTPError as error:
            raise JamendoError(f"request failed: {type(error).__name__}") from None
        stats.requests += 1
        stats.latencies_ms.append(round((time.perf_counter() - started) * 1000, 1))
        stats.http_statuses[response.status_code] += 1
        if response.status_code != httpx.codes.OK:
            raise JamendoError(f"HTTP {response.status_code} from Jamendo")

        payload = response.json()
        headers = payload.get("headers") or {}
        if headers.get("status") != "success":
            message = redact(str(headers.get("error_message") or ""), client_id)
            raise JamendoError(f"Jamendo error {headers.get('code')}: {message}")
        page = payload.get("results") or []
        tracks.extend(page)
        if len(page) < limit or len(tracks) >= total:
            break
        sleep(pause_s)
    return tracks[:total], stats


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def summarise(
    assessments: Sequence[TrackAssessment], stats: FetchStats | None = None
) -> dict[str, Any]:
    total = len(assessments)
    accepted = [a for a in assessments if a.accepted]
    licences = Counter(a.licence.code for a in assessments if a.licence)
    durations = [a.duration_s for a in assessments if a.duration_s is not None]

    def share(count: int) -> float | None:
        return round(count / total, 4) if total else None

    summary: dict[str, Any] = {
        "tracks": total,
        "accepted": len(accepted),
        "accepted_share": share(len(accepted)),
        "rejections": dict(
            Counter(reason for a in assessments for reason in a.rejection_reasons).most_common()
        ),
        "licences": dict(licences.most_common()),
        "licences_not_seeded": sorted(set(licences) - SEEDED_LICENCE_CODES),
        "commercial_use_share": share(
            sum(1 for a in assessments if a.licence and a.licence.commercial_use)
        ),
        "download_allowed_share": share(sum(1 for a in assessments if a.download_allowed)),
        "with_genre_tags_share": share(sum(1 for a in assessments if a.genre_tag_count)),
        "vocal_instrumental": dict(
            Counter(a.vocal_instrumental or "unknown" for a in assessments).most_common()
        ),
        "duration_s": {
            "min": min(durations) if durations else None,
            "median": statistics.median(durations) if durations else None,
            "max": max(durations) if durations else None,
        },
    }
    if stats is not None:
        summary["api"] = {
            "requests": stats.requests,
            "latency_ms_p50": _percentile(stats.latencies_ms, 0.5),
            "latency_ms_p95": _percentile(stats.latencies_ms, 0.95),
            "http_statuses": {str(k): v for k, v in sorted(stats.http_statuses.items())},
        }
    return summary


def playback_check_html(tracks: Sequence[Mapping[str, Any]], *, count: int = 3) -> str:
    """A local test page: stream a few accepted tracks with full attribution (FR-CAT-04).

    Every value from the API is HTML-escaped and only http(s) URLs are used, so a hostile title
    or URL cannot inject markup or script. A strict CSP allows nothing except https media.
    """
    rows = []
    for raw in tracks:
        assessment = assess_track(raw)
        if not assessment.accepted or assessment.licence is None:
            continue
        source_page = (
            raw.get("shareurl") if _is_web_url(raw.get("shareurl")) else raw.get("shorturl")
        )
        title = html.escape(str(raw.get("name") or "Untitled"))
        artist = html.escape(str(raw.get("artist_name")))
        rows.append(
            "<li>"
            f'<audio controls preload="none" src="{html.escape(str(raw["audio"]))}"></audio>'
            f"<p><strong>{title}</strong> by {artist}. "
            f'Licence: <a href="{html.escape(assessment.licence.url)}" rel="noreferrer">'
            f"{html.escape(assessment.licence.code)}</a>. "
            f'Via Jamendo: <a href="{html.escape(str(source_page))}" rel="noreferrer">source page</a>.'
            "</p></li>"
        )
        if len(rows) >= count:
            break
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; media-src https:; style-src 'unsafe-inline'\">\n"
        '<meta name="referrer" content="no-referrer">\n'
        "<title>Jamendo playback check (local only)</title>\n"
        "<style>body{font-family:system-ui;max-width:44rem;margin:2rem auto;padding:0 1rem}"
        "li{margin:1.5rem 0}</style></head><body>\n"
        "<h1>Jamendo playback check</h1>\n"
        "<p>Local spike page. Do not commit or share it: stream URLs may contain the client ID.</p>\n"
        f"<ol>{''.join(rows) or '<li>No accepted tracks with a stream URL.</li>'}</ol>\n"
        "</body></html>\n"
    )
