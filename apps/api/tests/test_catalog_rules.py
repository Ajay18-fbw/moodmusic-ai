"""Licence normalisation and the rules that decide what enters the catalogue."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from moodmusic_api.core.ids import uuid7
from moodmusic_api.modules.catalog.licensing import normalise_licence_url
from moodmusic_api.modules.catalog.rules import CatalogTrack, Rejection, evaluate
from moodmusic_api.providers.base import ProviderTrack

LICENCES = {"CC-BY-SA-4.0": True, "CC-BY-NC-SA-2.0": False}

TRACK = ProviderTrack(
    external_id="101",
    title="Slow Harbour",
    artist_external_id="11",
    artist_name="Lumen Fields",
    album_external_id="21",
    album_title="Tides",
    album_image_url="https://usercontent.jamendo.com/a.jpg",
    duration_ms=214_000,
    release_date=date(2020, 5, 1),
    license_url="https://creativecommons.org/licenses/by-sa/4.0/",
    source_page_url="https://www.jamendo.com/track/101",
    source_kind="stream",
    has_audio=True,
    download_allowed=True,
)


def _evaluate(
    track: ProviderTrack, *, analysis_permitted: bool = False
) -> CatalogTrack | tuple[Rejection, ...]:
    return evaluate(
        track,
        provider_display_name="Jamendo",
        analysis_permitted=analysis_permitted,
        known_licences=LICENCES,
    )


@pytest.mark.parametrize(
    ("url", "code", "canonical", "label"),
    [
        (
            "http://creativecommons.org/licenses/by-nc-sa/3.0/",
            "CC-BY-NC-SA-3.0",
            "https://creativecommons.org/licenses/by-nc-sa/3.0/",
            "CC BY-NC-SA 3.0",
        ),
        (
            "http://creativecommons.org/licenses/by-nc-sa/2.0/fr/",
            "CC-BY-NC-SA-2.0",
            "https://creativecommons.org/licenses/by-nc-sa/2.0/fr/",
            "CC BY-NC-SA 2.0 FR",
        ),
        (
            "https://www.creativecommons.org/licenses/BY/2.5/deed.pt_BR",
            "CC-BY-2.5",
            "https://creativecommons.org/licenses/by/2.5/",
            "CC BY 2.5",
        ),
        (
            "http://creativecommons.org/licenses/by-nd-nc/1.0",
            "CC-BY-NC-ND-1.0",
            "https://creativecommons.org/licenses/by-nd-nc/1.0/",
            "CC BY-NC-ND 1.0",
        ),
        (
            "http://creativecommons.org/publicdomain/zero/1.0/deed.en",
            "CC0-1.0",
            "https://creativecommons.org/publicdomain/zero/1.0/",
            "CC0 1.0",
        ),
    ],
)
def test_normalises_creative_commons_urls(url: str, code: str, canonical: str, label: str) -> None:
    licence = normalise_licence_url(url)
    assert licence is not None
    assert (licence.code, licence.url, licence.label) == (code, canonical, label)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://artlibre.org/licence/lal/en/",  # Free Art License: not accepted (yet)
        "http://creativecommons.org/licenses/sampling+/1.0/",
        "http://creativecommons.org/licenses/nc-sa/1.0/",
        "https://creativecommons.org/licenses/by/4.0/something-else",
        "https://example.com/creativecommons.org/licenses/by/4.0/",
        "https://creativecommons.org.example.com/licenses/by/4.0/",
        "javascript:creativecommons.org/licenses/by/4.0/",
        "http://[broken/licenses/by/4.0/",
    ],
)
def test_other_licences_are_not_guessed(url: str) -> None:
    assert normalise_licence_url(url) is None


def test_accepted_track_carries_licence_and_attribution() -> None:
    result = _evaluate(TRACK)
    assert isinstance(result, CatalogTrack)
    assert result.license_code == "CC-BY-SA-4.0"
    assert result.commercial_use_allowed is True
    assert result.attribution_text == (
        '"Slow Harbour" by Lumen Fields, licensed CC BY-SA 4.0, via Jamendo'
    )
    assert result.source_page_url == "https://www.jamendo.com/track/101"


@pytest.mark.parametrize(
    ("track", "reason"),
    [
        (replace(TRACK, external_id=None), Rejection.MISSING_ID),
        (replace(TRACK, license_url=None), Rejection.MISSING_LICENCE),
        (replace(TRACK, license_url="http://artlibre.org/"), Rejection.UNRECOGNISED_LICENCE),
        (
            replace(TRACK, license_url="http://creativecommons.org/licenses/by/2.1/jp/"),
            Rejection.LICENCE_NOT_SEEDED,
        ),
        (replace(TRACK, title=None), Rejection.MISSING_TITLE),
        (replace(TRACK, artist_name=None), Rejection.MISSING_ATTRIBUTION),
        (replace(TRACK, artist_external_id=None), Rejection.MISSING_ATTRIBUTION),
        (replace(TRACK, source_page_url=None), Rejection.MISSING_SOURCE_PAGE),
        (replace(TRACK, has_audio=False), Rejection.MISSING_AUDIO),
        (replace(TRACK, duration_ms=None), Rejection.INVALID_DURATION),
    ],
)
def test_each_rule_rejects_with_its_reason(track: ProviderTrack, reason: Rejection) -> None:
    assert _evaluate(track) == (reason,)


def test_every_reason_is_reported() -> None:
    result = _evaluate(replace(TRACK, license_url=None, artist_name=None, has_audio=False))
    assert result == (
        Rejection.MISSING_LICENCE,
        Rejection.MISSING_ATTRIBUTION,
        Rejection.MISSING_AUDIO,
    )


@pytest.mark.parametrize(
    ("permitted", "download", "expected"),
    [
        (False, True, False),
        (True, True, True),
        (True, False, False),
        (True, None, False),
    ],
)
def test_analysis_needs_provider_permission_and_the_artists_download_flag(
    permitted: bool, download: bool | None, expected: bool
) -> None:
    result = _evaluate(replace(TRACK, download_allowed=download), analysis_permitted=permitted)
    assert isinstance(result, CatalogTrack)
    assert result.analysis_allowed is expected
    assert result.provider_download_allowed is download


def test_uuid7_has_the_right_version_and_variant() -> None:
    ids = [uuid7() for _ in range(200)]
    assert len(set(ids)) == 200
    assert {(i.version, i.variant) for i in ids} == {(7, "specified in RFC 4122")}
    assert [i.int >> 80 for i in ids] == sorted(i.int >> 80 for i in ids)
