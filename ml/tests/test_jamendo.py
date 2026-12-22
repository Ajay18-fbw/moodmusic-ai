import json
from typing import Any

import httpx
import pytest

from moodmusic_ml.spikes.jamendo import (
    JamendoError,
    assess_track,
    fetch_tracks,
    parse_cc_licence,
    playback_check_html,
    summarise,
)

CLIENT_ID = "test-client-id-0001"


def _track(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "1886257",
        "name": "Night Drive",
        "duration": 214,
        "artist_name": "Example Artist",
        "license_ccurl": "http://creativecommons.org/licenses/by-nc-sa/3.0/",
        "shareurl": "https://www.jamendo.com/track/1886257",
        "shorturl": "https://jamen.do/t/1886257",
        "audio": "https://prod-1.storage.jamendo.com/?trackid=1886257&format=mp31",
        "audiodownload_allowed": True,
        "musicinfo": {
            "vocalinstrumental": "instrumental",
            "tags": {"genres": ["electronic"], "instruments": ["synthesizer"], "vartags": ["calm"]},
        },
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("url", "code", "commercial"),
    [
        ("http://creativecommons.org/licenses/by-nc-sa/3.0/", "CC-BY-NC-SA-3.0", False),
        ("https://creativecommons.org/licenses/by/4.0/", "CC-BY-4.0", True),
        ("https://creativecommons.org/licenses/by-nd/4.0/deed.en", "CC-BY-ND-4.0", True),
        ("http://creativecommons.org/licenses/by-nc-nd/2.5/", "CC-BY-NC-ND-2.5", False),
        ("https://creativecommons.org/publicdomain/zero/1.0/", "CC0-1.0", True),
    ],
)
def test_parses_creative_commons_urls(url: str, code: str, commercial: bool) -> None:
    info = parse_cc_licence(url)
    assert info is not None
    assert (info.code, info.commercial_use) == (code, commercial)


@pytest.mark.parametrize(
    "url", [None, "", "https://example.com/licence", "http://creativecommons.org/licenses/xx/4.0/"]
)
def test_unknown_licences_are_not_guessed(url: str | None) -> None:
    assert parse_cc_licence(url) is None


def test_complete_track_is_accepted() -> None:
    assessment = assess_track(_track())
    assert assessment.accepted
    assert assessment.licence is not None
    assert assessment.licence.code == "CC-BY-NC-SA-3.0"
    assert (assessment.genre_tag_count, assessment.other_tag_count) == (1, 2)


def test_ingestion_rules_reject_incomplete_tracks() -> None:
    assessment = assess_track(
        _track(
            license_ccurl="",
            artist_name=" ",
            shareurl="javascript:alert(1)",
            shorturl=None,
            audio="",
        )
    )
    assert set(assessment.rejection_reasons) == {
        "missing_licence",
        "missing_attribution",
        "missing_source_page",
        "missing_stream",
    }
    assert (
        "unrecognised_licence"
        in assess_track(_track(license_ccurl="https://x.test/l")).rejection_reasons
    )


def _transport(pages: list[list[dict[str, Any]]], seen: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        page = pages[len(seen) - 1]
        return httpx.Response(
            200, json={"headers": {"status": "success", "code": 0}, "results": page}
        )

    return httpx.MockTransport(handler)


def test_fetch_pages_politely_until_total() -> None:
    seen: list[httpx.Request] = []
    pages = [[_track(id=str(i)) for i in range(2)], [_track(id=str(i)) for i in range(2, 4)]]
    pauses: list[float] = []
    with httpx.Client(transport=_transport(pages, seen)) as client:
        tracks, stats = fetch_tracks(
            client, CLIENT_ID, total=3, page_size=2, pause_s=0.5, sleep=pauses.append
        )
    assert [t["id"] for t in tracks] == ["0", "1", "2"]
    assert stats.requests == 2
    assert pauses == [0.5]
    assert seen[0].url.params["limit"] == "2"
    assert seen[1].url.params["offset"] == "2"
    assert seen[1].url.params["limit"] == "1"
    assert seen[0].url.params["include"] == "musicinfo licenses"


def test_api_errors_never_leak_the_client_id() -> None:
    def api_error(request: httpx.Request) -> httpx.Response:
        body = {
            "headers": {
                "status": "failed",
                "code": 5,
                "error_message": f"bad client_id {CLIENT_ID}",
            }
        }
        return httpx.Response(200, json=body)

    with (
        httpx.Client(transport=httpx.MockTransport(api_error)) as client,
        pytest.raises(JamendoError) as caught,
    ):
        fetch_tracks(client, CLIENT_ID, total=1)
    assert CLIENT_ID not in str(caught.value)
    assert "[REDACTED]" in str(caught.value)

    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with (
        httpx.Client(transport=httpx.MockTransport(server_error)) as client,
        pytest.raises(JamendoError) as caught,
    ):
        fetch_tracks(client, CLIENT_ID, total=1)
    assert str(caught.value) == "HTTP 503 from Jamendo"

    with pytest.raises(JamendoError, match="not set"):
        fetch_tracks(httpx.Client(), "", total=1)


def test_summary_counts_and_flags_unseeded_licences() -> None:
    tracks = [
        _track(),
        _track(id="2", license_ccurl="http://creativecommons.org/licenses/by/2.1/jp/"),
        _track(id="3", artist_name=""),
    ]
    summary = summarise([assess_track(t) for t in tracks])
    assert summary["tracks"] == 3
    assert summary["accepted"] == 2
    assert summary["rejections"] == {"missing_attribution": 1}
    assert summary["licences_not_seeded"] == ["CC-BY-2.1"]
    assert summary["commercial_use_share"] == pytest.approx(1 / 3, abs=1e-4)
    json.dumps(summary)  # serialisable


def test_playback_page_escapes_api_values_and_drops_unsafe_urls() -> None:
    hostile = _track(name='<script>alert("x")</script>', artist_name="A & B")
    unsafe_audio = _track(id="9", audio="javascript:alert(1)")
    page = playback_check_html([unsafe_audio, hostile])
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert "A &amp; B" in page
    assert "javascript:" not in page
    assert "default-src 'none'" in page
    assert page.count("<audio") == 1
