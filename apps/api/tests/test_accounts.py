"""Sign-up, sign-in, refresh rotation and song mood ratings, from HTTP down to PostgreSQL."""

# ruff: noqa: S608  # the SQL below is built from constants of this file
from __future__ import annotations

import asyncio
import os
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.core.db import MIGRATIONS_DIR
from moodmusic_api.main import create_app
from moodmusic_api.modules.identity.passwords import Passwords, password_problem
from moodmusic_api.modules.privacy.schemas import AccountExport

SONG = "11111111-1111-4111-8111-111111111111"
OLD_SONG = "77777777-7777-4777-8777-777777777777"
UNKNOWN_SONG = "99999999-9999-4999-8999-999999999999"
UNREACHABLE = "postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"
PASSWORD = "plum lantern gravel"
NOTES_KEY = "test-notes-key-that-is-long-enough-too"
SECRET = "test-signing-secret-that-is-long-enough"
APP = {"Origin": "http://testserver", "X-Requested-With": "moodmusic"}
RATING = f"/api/v1/songs/{SONG}/mood-rating"
REPORT = f"/api/v1/songs/{SONG}/report"

Connect = Callable[[], TestClient]


def settings_for(url: str, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": SecretStr(url),
        "environment": Environment.TEST,
        "dev_open_catalogue": False,
        "jwt_secret": SecretStr(SECRET),
        "notes_key": SecretStr(NOTES_KEY),
        "db_connect_timeout_seconds": 1.0,
    }
    return Settings(**(values | overrides), _env_file=None)


def app_for(url: str, **overrides: Any) -> Any:
    fast = Passwords(PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
    return create_app(settings_for(url, **overrides), passwords=fast)


def execute(url: str, sql: str) -> list[Any]:
    async def run() -> list[Any]:
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                result = await conn.execute(text(sql))
                return list(result.all()) if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


@pytest.fixture(scope="module")
def migrated() -> Iterator[str]:
    url = os.environ.get("MM_TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("MM_TEST_DATABASE_URL is not set")
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = url
    config.attributes["skip_logging_config"] = True
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield url
    command.downgrade(config, "base")


@pytest.fixture
def database(migrated: str) -> str:
    execute(
        migrated,
        "TRUNCATE identity.users, catalog.report_songs, ops.audit_events, ops.data_requests CASCADE",
    )
    execute(
        migrated,
        "INSERT INTO catalog.report_songs "
        "(mbid, title, artist_credit, artists, is_complete, retrieved_at, merged_into) VALUES "
        f"('{SONG}', 'Song', 'Singer', '[]', true, now(), NULL), "
        f"('{OLD_SONG}', 'Song', 'Singer', '[]', true, now(), NULL)",
    )
    return migrated


@pytest.fixture
def connect(database: str) -> Iterator[Connect]:
    """Each call is another browser (own cookies, own address) talking to the same app."""
    app = app_for(database)
    with TestClient(app, raise_server_exceptions=False) as first:
        count = 0

        def new_browser() -> TestClient:
            nonlocal count
            count += 1
            browser = TestClient(
                app, raise_server_exceptions=False, client=(f"10.0.0.{count}", 50000)
            )
            browser.portal = first.portal  # share the running event loop and database pool
            return browser

        yield new_browser


def register(browser: TestClient, email: str = "sam@example.com", **extra: Any) -> httpx.Response:
    body = {"email": email, "password": PASSWORD, "age_confirmed": True} | extra
    return browser.post("/api/v1/auth/register", json=body)


def login(browser: TestClient, email: str = "sam@example.com", password: str = PASSWORD) -> Any:
    return browser.post("/api/v1/auth/login", json={"email": email, "password": password})


def refresh(browser: TestClient, headers: dict[str, str] = APP) -> httpx.Response:
    return browser.post("/api/v1/auth/refresh", headers=headers)


def bearer(response: httpx.Response) -> dict[str, str]:
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def problem(response: httpx.Response) -> str:
    return str(response.json()["type"].rsplit("/", 1)[1])


# ------------------------------------------------------------------ no database needed
@pytest.mark.parametrize(
    ("password", "code"),
    [
        ("password1234", "password_too_common"),
        ("Password2026!", "password_too_common"),
        ("1q2w3e4r5t6y", "password_too_common"),
        ("i am SAMANTHA ok", "password_contains_email"),
        (PASSWORD, None),
        ("пароль из трёх слов", None),
    ],
)
def test_password_rules(password: str, code: str | None) -> None:
    found = password_problem(password, "samantha@example.com")
    assert (found[0] if found else None) == code


def test_short_email_names_do_not_block_passwords() -> None:
    assert password_problem(PASSWORD, "a@example.com") is None


def test_default_hashes_are_argon2id_with_64_mib() -> None:
    passwords = Passwords()

    async def run() -> str:
        hashed = await passwords.hash(PASSWORD)
        assert await passwords.verify(hashed, PASSWORD)
        assert not await passwords.verify(hashed, PASSWORD + "x")
        assert not await passwords.verify(None, PASSWORD)
        return hashed

    assert asyncio.run(run()).startswith("$argon2id$v=19$m=65536,t=3,p=4$")


@pytest.mark.parametrize("missing", ["jwt_secret", "pseudonym_key", "notes_key", "app_origin"])
def test_production_needs_every_auth_setting(missing: str) -> None:
    complete: dict[str, Any] = {
        "environment": Environment.PRODUCTION,
        "pseudonym_key": SecretStr("x" * 32),
        "notes_key": SecretStr("x" * 32),
        "app_origin": "https://app.example",
    }
    settings_for(UNREACHABLE, **complete)
    with pytest.raises(ValidationError, match=f"MM_{missing.upper()}"):
        settings_for(UNREACHABLE, **(complete | {missing: None}))


@pytest.mark.parametrize("body", [{}, {"age_confirmed": False}, {"admin": True}, {"timezone": "X"}])
def test_invalid_sign_ups_are_rejected_without_echoing_input(body: dict[str, Any]) -> None:
    complete = {"email": "sam@example.com", "password": PASSWORD, "age_confirmed": True}
    with TestClient(app_for(UNREACHABLE)) as browser:
        sent = (complete | body) if body else {"email": "sam@example.com", "password": "tiny-pw"}
        response = browser.post("/api/v1/auth/register", json=sent)
    assert response.status_code == 422
    assert "sam@example.com" not in response.text
    assert sent["password"] not in response.text


def test_access_tokens_must_be_ours_and_current() -> None:
    claims = {"sub": SONG, "sid": SONG, "role": "user", "iss": "moodmusic-api"}
    kid = {"kid": "unknown"}
    forged = [
        "nonsense",
        jwt.encode(claims, "another-secret-that-is-long-enough", "HS256", headers=kid),
        jwt.encode(claims, None, "none"),
    ]
    # Even with the local flag on, a bad token is refused instead of being treated as a guest.
    with TestClient(app_for(UNREACHABLE, dev_open_catalogue=True)) as browser:
        for token in forged:
            for path in ("/api/v1/me", REPORT):
                response = browser.get(path, headers={"Authorization": f"Bearer {token}"})
                assert response.status_code == 401
        assert browser.get("/api/v1/me").status_code == 401
        assert browser.put(RATING, json={"mood": "calm"}).status_code == 401
        assert browser.delete(RATING).status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "http://testserver"},
        {"X-Requested-With": "moodmusic"},
        {"Origin": "http://evil.example", "X-Requested-With": "moodmusic"},
        {"Origin": "null", "X-Requested-With": "moodmusic"},
    ],
)
def test_cookie_endpoints_refuse_other_sites(headers: dict[str, str]) -> None:
    with TestClient(app_for(UNREACHABLE)) as browser:
        assert refresh(browser, headers).status_code == 403
        assert browser.post("/api/v1/auth/logout", headers=headers).status_code == 403


# ------------------------------------------------------------------ accounts
@pytest.mark.db
def test_sign_up_signs_in_and_stores_only_hashes(
    connect: Connect, database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    browser = connect()
    response = register(browser, display_name="  Sam ", timezone="Asia/Calcutta")
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["display_name"] == "Sam"
    assert (body["token_type"], body["expires_in"]) == ("Bearer", 900)
    cookie = response.headers["set-cookie"].lower()
    for part in ("httponly", "samesite=strict", "path=/api/v1/auth"):
        assert part in cookie
    assert browser.get("/api/v1/me", headers=bearer(response)).json() == body["user"]

    token = browser.cookies["mm_refresh"]
    stored = str(
        execute(database, "SELECT u::text, s::text FROM identity.users u, identity.auth_sessions s")
    )
    logs = capsys.readouterr().out
    for secret in (PASSWORD, token, body["access_token"]):
        assert secret not in stored
        assert secret not in logs
    assert "sam@example.com" not in logs


@pytest.mark.db
def test_cookie_is_secure_over_https(database: str) -> None:
    with TestClient(app_for(database), base_url="https://testserver") as browser:
        assert "secure" in register(browser).headers["set-cookie"].lower()


@pytest.mark.db
def test_an_email_can_have_one_account(connect: Connect) -> None:
    register(connect())
    response = register(connect(), "SAM@example.com")
    assert (response.status_code, problem(response)) == (409, "email-unavailable")


@pytest.mark.db
def test_wrong_password_and_unknown_email_look_the_same(connect: Connect, database: str) -> None:
    register(connect())
    wrong = login(connect(), password="not the password")
    unknown = login(connect(), email="nobody@example.com")
    for response in (wrong, unknown):
        assert (response.status_code, problem(response)) == (401, "invalid-credentials")
    assert wrong.json()["detail"] == unknown.json()["detail"]
    assert login(connect(), email="Sam@Example.com").status_code == 200

    events = execute(database, "SELECT action, actor_ref FROM ops.audit_events ORDER BY id")
    assert [action for action, _ in events] == ["login_failed", "login_failed", "login_success"]
    user_id = str(execute(database, "SELECT id FROM identity.users")[0][0])
    assert events[0][1] == events[2][1] != user_id
    assert events[1][1] is None


@pytest.mark.db
def test_repeated_logins_are_slowed_down(connect: Connect) -> None:
    register(connect())
    browser = connect()
    codes = [login(browser, password="wrong").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    # Another address does not help against the same account.
    response = login(connect(), password="wrong")
    assert (response.status_code, problem(response)) == (429, "rate-limited")
    assert int(response.headers["retry-after"]) >= 1


@pytest.mark.db
def test_disabled_accounts_cannot_sign_in_or_refresh(connect: Connect, database: str) -> None:
    browser = connect()
    register(browser)
    execute(database, "UPDATE identity.users SET status = 'disabled'")
    assert login(connect()).status_code == 401
    assert refresh(browser).status_code == 401


# ------------------------------------------------------------------ refresh rotation
@pytest.mark.db
def test_reusing_a_refresh_token_ends_the_whole_session(connect: Connect, database: str) -> None:
    browser, thief = connect(), connect()
    register(browser)
    stolen = browser.cookies["mm_refresh"]
    renewed = refresh(browser)
    assert renewed.status_code == 200
    assert renewed.json()["user"]["email"] == "sam@example.com"
    assert browser.cookies["mm_refresh"] != stolen

    thief.cookies.set("mm_refresh", stolen, path="/api/v1/auth")
    assert refresh(thief).status_code == 401
    assert refresh(browser).status_code == 401
    actions = execute(database, "SELECT action FROM ops.audit_events")
    assert actions == [("refresh_reuse_detected",)]


@pytest.mark.db
def test_a_token_used_twice_at_once_leaves_no_live_session(connect: Connect, database: str) -> None:
    browser = connect()
    register(browser)
    token = browser.cookies["mm_refresh"]
    others = [connect() for _ in range(4)]
    for other in others:
        other.cookies.set("mm_refresh", token, path="/api/v1/auth")
    together = threading.Barrier(len(others))

    def use(other: TestClient) -> int:
        together.wait()
        return refresh(other).status_code

    with ThreadPoolExecutor(len(others)) as pool:
        codes = sorted(pool.map(use, others))
    assert codes == [200, 401, 401, 401]
    live = "SELECT count(*) FROM identity.auth_sessions WHERE revoked_at IS NULL"
    assert execute(database, live) == [(0,)]


@pytest.mark.db
def test_sessions_end_after_ninety_days_however_often_renewed(
    connect: Connect, database: str
) -> None:
    browser = connect()
    register(browser)
    execute(
        database,
        "UPDATE identity.auth_sessions SET family_started_at = now() - interval '89 days'",
    )
    assert refresh(browser).status_code == 200
    remaining = execute(
        database,
        "SELECT max(family_started_at) + interval '91 days' > max(expires_at) "
        "AND max(expires_at) < now() + interval '30 days' "
        "FROM identity.auth_sessions WHERE rotated_at IS NULL",
    )
    assert remaining == [(True,)]
    execute(database, "UPDATE identity.auth_sessions SET expires_at = now()")
    assert refresh(browser).status_code == 401


@pytest.mark.db
def test_sign_out_ends_this_session_only(connect: Connect) -> None:
    laptop, phone = connect(), connect()
    register(laptop)
    login(phone)
    token = laptop.cookies["mm_refresh"]
    assert laptop.post("/api/v1/auth/logout", headers=APP).status_code == 204
    assert "mm_refresh" not in laptop.cookies
    laptop.cookies.set("mm_refresh", token, path="/api/v1/auth")
    assert refresh(laptop).status_code == 401
    assert refresh(phone).status_code == 200
    assert connect().post("/api/v1/auth/logout", headers=APP).status_code == 204


# ------------------------------------------------------------------ song mood ratings
def rate(browser: TestClient, who: dict[str, str], mood: str, path: str = RATING) -> httpx.Response:
    return browser.put(path, json={"mood": mood}, headers=who)


@pytest.mark.db
def test_report_needs_sign_in_and_shows_moods_from_five_ratings(connect: Connect) -> None:
    assert connect().get(REPORT).status_code == 401
    people = []
    for index, mood in enumerate(["calm", "sad", "calm", "calm"]):
        browser = connect()
        who = bearer(register(browser, f"listener{index}@example.com"))
        people.append((browser, who))
        summary = rate(browser, who, mood).json()["listener_mood"]
        assert (summary["status"], summary["message"]) == ("not_enough_data", "not enough data yet")
        assert (summary["rating_count"], summary["moods"]) == (index + 1, [])

    fifth = connect()
    who = bearer(register(fifth, "fifth@example.com"))
    assert fifth.get(REPORT, headers=who).json()["your_mood_rating"] is None
    rate(fifth, who, "happy")
    report = fifth.get(REPORT, headers=who).json()
    assert report["your_mood_rating"] == "happy"
    assert report["listener_mood"]["status"] == "known"
    assert {m["mood"]: m["count"] for m in report["listener_mood"]["moods"]} == {
        "happy": 1,
        "sad": 1,
        "calm": 3,
        "energetic": 0,
    }

    # Changing a rating replaces it, and taking it back touches nobody else's.
    assert rate(fifth, who, "sad").json()["listener_mood"]["rating_count"] == 5
    removed = fifth.delete(RATING, headers=who).json()
    assert removed["your_mood_rating"] is None
    assert removed["listener_mood"]["rating_count"] == 4
    browser, first = people[0]
    assert browser.get(REPORT, headers=first).json()["your_mood_rating"] == "calm"


@pytest.mark.db
def test_only_known_moods_and_songs_can_be_rated(connect: Connect) -> None:
    browser = connect()
    who = bearer(register(browser))
    assert rate(browser, who, "angry").status_code == 422
    unknown = f"/api/v1/songs/{UNKNOWN_SONG}/mood-rating"
    assert rate(browser, who, "calm", unknown).status_code == 404


@pytest.mark.db
def test_ratings_follow_a_song_that_musicbrainz_merged(connect: Connect, database: str) -> None:
    both, one = connect(), connect()
    old = f"/api/v1/songs/{OLD_SONG}/mood-rating"
    who = bearer(register(both, "both@example.com"))
    rate(both, who, "sad", old)
    rate(both, who, "calm")
    other = bearer(register(one, "one@example.com"))
    rate(one, other, "sad", old)
    execute(
        database,
        f"UPDATE catalog.report_songs SET merged_into = '{SONG}' WHERE mbid = '{OLD_SONG}'",
    )
    report = both.get(REPORT, headers=who).json()
    assert report["listener_mood"]["rating_count"] == 2
    assert report["your_mood_rating"] == "calm"
    assert one.get(REPORT, headers=other).json()["your_mood_rating"] == "sad"

    assert rate(one, other, "happy", old).json()["your_mood_rating"] == "happy"
    assert both.delete(RATING, headers=who).json()["listener_mood"]["rating_count"] == 1
    rows = execute(database, "SELECT song_mbid::text, mood FROM activity.song_mood_ratings")
    assert rows == [(SONG, "happy")]


@pytest.mark.db
def test_demo_ratings_are_not_presented_as_listeners(connect: Connect, database: str) -> None:
    browser = connect()
    who = bearer(register(browser))
    rate(browser, who, "calm")
    execute(database, "UPDATE activity.song_mood_ratings SET data_origin = 'demo'")
    assert browser.get(REPORT, headers=who).json()["listener_mood"]["rating_count"] == 0


# ------------------------------------------------------------------ privacy choices
ALL_OFF = {"mood_tracking": False, "wellbeing_insights": False, "product_analytics": False}


def choose(browser: TestClient, who: dict[str, str], purpose: str, granted: bool) -> Any:
    path = f"/api/v1/me/consents/{purpose}"
    return browser.put(path, json={"granted": granted}, headers=who)


def choices(browser: TestClient, who: dict[str, str]) -> dict[str, bool]:
    answer = browser.get("/api/v1/me/consents", headers=who).json()
    return {consent["purpose"]: consent["granted"] for consent in answer["consents"]}


def finish_onboarding(browser: TestClient, who: dict[str, str], consents: Any) -> httpx.Response:
    return browser.post("/api/v1/me/onboarding", json={"consents": consents}, headers=who)


@pytest.mark.db
def test_choices_are_off_until_turned_on_and_every_answer_is_kept(
    connect: Connect, database: str
) -> None:
    browser, other = connect(), connect()
    who = bearer(register(browser))
    stranger = bearer(register(other, "other@example.com"))
    first = browser.get("/api/v1/me/consents", headers=who).json()
    assert [c["decided_at"] for c in first["consents"]] == [None] * 3
    assert choices(browser, who) == ALL_OFF

    assert choose(browser, who, "mood_tracking", True).json()["granted"] is True
    choose(browser, who, "mood_tracking", True)  # the same answer again adds nothing
    assert choices(browser, who) == ALL_OFF | {"mood_tracking": True}
    assert choices(other, stranger) == ALL_OFF
    choose(browser, who, "mood_tracking", False)
    assert choices(browser, who) == ALL_OFF

    ledger = execute(
        database,
        "SELECT purpose, granted, policy_version, source FROM identity.consents ORDER BY id",
    )
    row = ("mood_tracking", "privacy-2026-12", "settings")
    assert [(p, v, s) for p, _, v, s in ledger] == [row] * 2
    assert [granted for _, granted, _, _ in ledger] == [True, False]
    audited = "SELECT count(*) FROM ops.audit_events WHERE action = 'consent_changed'"
    assert execute(database, audited) == [(2,)]


@pytest.mark.db
def test_the_welcome_screen_records_each_no(connect: Connect, database: str) -> None:
    browser = connect()
    session = register(browser)
    who = bearer(session)
    assert session.json()["user"]["onboarding_completed"] is False
    for incomplete in ({}, {"mood_tracking": True}, ALL_OFF | {"research": True}):
        assert finish_onboarding(browser, who, incomplete).status_code == 422
    answer = finish_onboarding(browser, who, ALL_OFF)
    assert (answer.status_code, answer.json()["onboarding_completed"]) == (200, True)
    ledger = execute(database, "SELECT purpose, granted, source FROM identity.consents")
    assert sorted(ledger) == sorted((p, False, "onboarding") for p in ALL_OFF)
    assert refresh(browser).json()["user"]["onboarding_completed"] is True


@pytest.mark.db
def test_choices_need_an_open_account_and_a_known_purpose(connect: Connect) -> None:
    browser = connect()
    who = bearer(register(browser))
    assert choose(browser, who, "research", True).status_code == 422  # not asked yet
    assert choose(connect(), {}, "mood_tracking", True).status_code == 401
    delete_account(browser, who)
    assert choose(browser, who, "mood_tracking", True).status_code == 401
    assert finish_onboarding(browser, who, ALL_OFF).status_code == 401
    assert browser.get("/api/v1/me/consents", headers=who).status_code == 401


# ------------------------------------------------------------------ listening history
TRACK = "22222222-2222-4222-8222-222222222222"
ARTIST = "33333333-3333-4333-8333-333333333333"
HISTORY = "/api/v1/me/history"


@pytest.fixture
def track(database: str) -> str:
    execute(database, "TRUNCATE catalog.tracks, catalog.artists CASCADE")
    for sql in (
        f"INSERT INTO catalog.artists (id, name) VALUES ('{ARTIST}', 'Lumen Fields')",
        "INSERT INTO catalog.tracks (id, title, duration_ms) "
        f"VALUES ('{TRACK}', 'Slow Harbour', 200000)",
        f"INSERT INTO catalog.track_artists (track_id, artist_id) VALUES ('{TRACK}', '{ARTIST}')",
        "INSERT INTO catalog.track_sources (id, track_id, provider, kind, external_ref, "
        "license_code, license_url, attribution_text, source_page_url, commercial_use_allowed, "
        f"analysis_allowed) VALUES ('{TRACK}', '{TRACK}', 'jamendo', 'stream', '1', "
        "(SELECT code FROM catalog.licenses LIMIT 1), 'https://creativecommons.org/licenses/by/4.0/', "
        "'credit', 'https://www.jamendo.com/track/1', true, false)",
    ):
        execute(database, sql)
    return TRACK


def start(browser: TestClient, who: dict[str, str], **what: str) -> httpx.Response:
    return browser.post("/api/v1/plays", json=what, headers=who)


def report(browser: TestClient, who: dict[str, str], play: int, ms: int, end: Any = None) -> int:
    body = {"ms_played": ms} | ({"end_reason": end} if end else {})
    return browser.patch(f"/api/v1/plays/{play}", json=body, headers=who).status_code


def history(browser: TestClient, who: dict[str, str], **params: Any) -> Any:
    response = browser.get(HISTORY, params=params, headers=who)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.db
def test_history_shows_tracks_and_songs_newest_first(
    connect: Connect, database: str, track: str
) -> None:
    browser = connect()
    who = bearer(register(browser))
    first = start(browser, who, track_id=track)
    assert first.status_code == 201
    play = first.json()["id"]
    assert report(browser, who, play, 30_000) == 204
    assert report(browser, who, play, 170_000, "skipped") == 204
    assert report(browser, who, play, 60_000) == 204  # a late report changes nothing
    song = start(browser, who, song_mbid=SONG).json()["id"]
    assert report(browser, who, song, 1000) == 404  # YouTube does not say how much was heard

    newest, oldest = history(browser, who)["items"]
    assert newest["song"] == {"mbid": SONG, "title": "Song", "artist": "Singer"}
    assert (newest["track"], newest["ms_played"], newest["completed"]) == (None, None, False)
    assert oldest["track"]["title"] == "Slow Harbour"
    assert oldest["track"]["attribution"]["provider"] == "Jamendo"
    # Heard for more than 80 %, so it counts as finished although the user moved on.
    assert (oldest["ms_played"], oldest["end_reason"], oldest["completed"]) == (
        170_000,
        "skipped",
        True,
    )
    # The track leaves the catalogue, but the entry stays until its row is really gone.
    execute(database, "UPDATE catalog.tracks SET status = 'removed'")
    assert history(browser, who)["items"][1]["track"] is None
    execute(database, "DELETE FROM catalog.tracks")
    assert len(history(browser, who)["items"]) == 1


@pytest.mark.db
def test_history_filters_and_pages(connect: Connect, database: str, track: str) -> None:
    browser = connect()
    who = bearer(register(browser))
    plays = [start(browser, who, track_id=track).json()["id"] for _ in range(5)]
    report(browser, who, plays[0], 200_000, "completed")
    report(browser, who, plays[1], 5_000, "skipped")
    execute(
        database,
        f"UPDATE activity.plays SET started_at = '2026-01-02T10:00Z' WHERE id = {plays[0]}",
    )

    def ids(**params: Any) -> list[int]:
        return [item["id"] for item in history(browser, who, **params)["items"]]

    assert ids(filter="completed") == [plays[0]]
    assert ids(filter="skipped") == [plays[1]]
    day = {"from": "2026-01-02T00:00:00+05:30", "to": "2026-01-03T00:00:00+05:30"}
    assert ids(**day) == [plays[0]]
    assert ids(**{"from": day["to"]}) == plays[:0:-1]

    page = history(browser, who, limit=2)
    seen = [item["id"] for item in page["items"]]
    browser.delete(f"{HISTORY}/{seen[-1]}", headers=who)  # deleting does not upset the paging
    while page["next_cursor"]:
        page = history(browser, who, limit=2, cursor=page["next_cursor"])
        seen += [item["id"] for item in page["items"]]
    assert seen == plays[::-1]
    for bad in ({"cursor": "x"}, {"from": "2026-01-02"}, {"filter": "loud"}, {"limit": 0}):
        assert browser.get(HISTORY, params=bad, headers=who).status_code == 422


@pytest.mark.db
def test_only_the_owner_sees_changes_and_deletes_plays(connect: Connect, track: str) -> None:
    owner, thief = connect(), connect()
    who = bearer(register(owner))
    other = bearer(register(thief, "other@example.com"))
    first, second = (start(owner, who, track_id=track).json()["id"] for _ in range(2))
    kept = start(thief, other, track_id=track).json()["id"]

    assert report(thief, other, first, 100) == 404
    assert thief.delete(f"{HISTORY}/{first}", headers=other).status_code == 404
    assert [item["id"] for item in history(thief, other)["items"]] == [kept]
    assert [item["id"] for item in history(owner, who)["items"]] == [second, first]

    assert owner.delete(f"{HISTORY}/{first}", headers=who).status_code == 204
    assert owner.delete(f"{HISTORY}/{first}", headers=who).status_code == 404
    assert owner.delete(HISTORY, headers=who).status_code == 204
    assert history(owner, who)["items"] == []
    assert len(history(thief, other)["items"]) == 1
    for method, path in (("GET", HISTORY), ("DELETE", HISTORY), ("POST", "/api/v1/plays")):
        assert owner.request(method, path, json={"track_id": track}).status_code == 401


@pytest.mark.db
def test_plays_name_one_known_track_or_song(connect: Connect, track: str) -> None:
    browser = connect()
    who = bearer(register(browser))
    assert start(browser, who).status_code == 422
    assert start(browser, who, track_id=track, song_mbid=SONG).status_code == 422
    assert start(browser, who, track_id=UNKNOWN_SONG).status_code == 404
    assert start(browser, who, song_mbid=UNKNOWN_SONG).status_code == 404
    play = start(browser, who, track_id=track).json()["id"]
    assert report(browser, who, play, -1) == 422
    assert report(browser, who, play, 1, "bored") == 422


# ------------------------------------------------------------------ likes, library and playlists
PLAYLISTS = "/api/v1/playlists"
NO_MARKS: dict[str, list[str]] = {"liked": [], "disliked": [], "saved": []}


def ref(item: str) -> dict[str, str]:
    """Track IDs in these tests start with other digits than song IDs."""
    is_song = item in {SONG, OLD_SONG, UNKNOWN_SONG}
    return {"kind": "song" if is_song else "track", "id": item}


def path_of(item: str) -> str:
    return "/".join(ref(item).values())


def mark(browser: TestClient, who: dict[str, str], item: str, rating: str) -> int:
    path = f"/api/v1/me/ratings/{path_of(item)}"
    return browser.put(path, json={"rating": rating}, headers=who).status_code


def save(browser: TestClient, who: dict[str, str], item: str) -> int:
    return browser.put(f"/api/v1/me/library/{path_of(item)}", headers=who).status_code


def marks(browser: TestClient, who: dict[str, str]) -> Any:
    return browser.get("/api/v1/me/marks", headers=who).json()


def new_playlist(
    browser: TestClient, who: dict[str, str], name: str, items: list[str] | None = None
) -> httpx.Response:
    body = {"name": name, "items": [ref(item) for item in items or []]}
    return browser.post(PLAYLISTS, json=body, headers=who)


def ids(answer: Any) -> list[str]:
    """What a page or a playlist lists, in order."""
    return [(i["track"] or {}).get("id") or i["song"]["mbid"] for i in answer["items"]]


@pytest.fixture
def tracks(database: str, track: str) -> list[str]:
    """The track, and four more."""
    ids = [track]
    for number in range(1, 5):
        new = f"22222222-2222-4222-8222-22222222000{number}"
        for sql in (
            "INSERT INTO catalog.tracks (id, title, duration_ms) "
            f"VALUES ('{new}', 'Track {number}', 200000)",
            f"INSERT INTO catalog.track_artists (track_id, artist_id) VALUES ('{new}', '{ARTIST}')",
            "INSERT INTO catalog.track_sources (id, track_id, provider, kind, external_ref, "
            "license_code, license_url, attribution_text, source_page_url, "
            "commercial_use_allowed, analysis_allowed) SELECT "
            f"'{new}', '{new}', provider, kind, 'x{number}', license_code, license_url, "
            "attribution_text, source_page_url, commercial_use_allowed, analysis_allowed "
            f"FROM catalog.track_sources WHERE track_id = '{track}'",
        ):
            execute(database, sql)
        ids.append(new)
    return ids


@pytest.mark.db
def test_likes_and_saves_can_be_repeated_and_taken_back(
    connect: Connect, database: str, tracks: list[str]
) -> None:
    browser = connect()
    who = bearer(register(browser))
    first, second = tracks[:2]
    assert marks(browser, who) == NO_MARKS
    assert [mark(browser, who, first, "like") for _ in range(2)] == [204, 204]
    assert [save(browser, who, first) for _ in range(2)] == [204, 204]
    assert mark(browser, who, second, "like") == 204
    assert marks(browser, who) == {"liked": [second, first], "disliked": [], "saved": [first]}
    assert mark(browser, who, first, "dislike") == 204  # replaces the like
    assert marks(browser, who) == {"liked": [second], "disliked": [first], "saved": [first]}
    for path in (
        f"ratings/{path_of(first)}",
        f"ratings/{path_of(second)}",
        f"library/{path_of(first)}",
    ):
        for _ in range(2):
            assert browser.delete(f"/api/v1/me/{path}", headers=who).status_code == 204
    assert marks(browser, who) == NO_MARKS
    # Each change is in the log once, and repeating it adds nothing.
    log = execute(database, "SELECT type FROM activity.feedback_events ORDER BY id")
    assert [kind for (kind,) in log] == [
        "like",
        "save",
        "like",
        "dislike",
        "undislike",
        "unlike",
        "unsave",
    ]
    assert mark(browser, who, UNKNOWN_SONG, "like") == 404
    assert save(browser, who, UNKNOWN_SONG) == 404
    assert mark(browser, who, first, "love") == 422


@pytest.mark.db
def test_marked_tracks_are_listed_newest_first_in_pages(
    connect: Connect, database: str, tracks: list[str]
) -> None:
    browser = connect()
    who = bearer(register(browser))
    for track in tracks:
        save(browser, who, track)
        mark(browser, who, track, "like")
    mark(browser, who, tracks[0], "dislike")

    def listed(path: str, **params: Any) -> list[str]:
        seen: list[str] = []
        cursor: dict[str, str] = {}
        while True:
            query = {"limit": 2, **params, **cursor}
            page = browser.get(f"/api/v1/me/{path}", params=query, headers=who).json()
            seen += ids(page)
            if page["next_cursor"] is None:
                return seen
            cursor = {"cursor": page["next_cursor"]}

    assert listed("library") == tracks[::-1]
    assert listed("ratings", rating="like") == tracks[:0:-1]
    assert listed("ratings", rating="dislike") == tracks[:1]
    # A track that left the catalogue is not shown, and does not cut the list short.
    execute(database, f"UPDATE catalog.tracks SET status = 'removed' WHERE id = '{tracks[4]}'")
    assert listed("library") == tracks[3::-1]
    assert browser.get("/api/v1/me/ratings", headers=who).status_code == 422


@pytest.mark.db
def test_a_playlist_can_be_filled_sorted_renamed_and_deleted(
    connect: Connect, tracks: list[str]
) -> None:
    browser = connect()
    who = bearer(register(browser))
    a, b, c, d, _ = tracks
    created = new_playlist(browser, who, "  Evenings ", [a, b, a])
    assert (created.status_code, created.json()["name"]) == (201, "Evenings")
    assert created.json()["item_count"] == 2
    one = f"{PLAYLISTS}/{created.json()['id']}"

    def order() -> list[str]:
        opened = browser.get(one, headers=who).json()
        assert opened["item_count"] == len(opened["items"])
        return ids(opened)

    def add(*items: str) -> Any:
        body = {"items": [ref(item) for item in items]}
        return browser.post(f"{one}/items", json=body, headers=who).json()["added"]

    def sort(*items: str) -> int:
        body = {"items": [ref(item) for item in items]}
        return browser.put(f"{one}/items/order", json=body, headers=who).status_code

    assert (add(b, c, d), add(c)) == (2, 0)
    assert order() == [a, b, c, d]
    assert sort(d, c, b, a) == 204
    assert order() == [d, c, b, a]
    # Out of date, repeated or unknown: refused, and nothing moves.
    for wrong in ((d, c, b), (d, c, b, b), (d, c, b, a, tracks[4]), (d, c, b, tracks[4]), ()):
        assert sort(*wrong) == 409
    assert browser.delete(f"{one}/items/{path_of(c)}", headers=who).status_code == 204
    assert browser.delete(f"{one}/items/{path_of(c)}", headers=who).status_code == 404
    assert (add(c), order()) == (1, [d, b, a, c])

    changed = browser.patch(one, json={"description": " Slow "}, headers=who).json()
    assert (changed["name"], changed["description"]) == ("Evenings", "Slow")
    changed = browser.patch(one, json={"name": "Nights", "description": ""}, headers=who).json()
    assert (changed["name"], changed["description"]) == ("Nights", None)
    new_playlist(browser, who, "Empty")
    listed = browser.get(PLAYLISTS, headers=who).json()["items"]
    assert [(p["name"], p["item_count"]) for p in listed] == [("Empty", 0), ("Nights", 4)]

    for name in ("", "   ", "x" * 101, "a\x00b", None):
        assert browser.patch(one, json={"name": name}, headers=who).status_code == 422
    assert new_playlist(browser, who, "Bad", [UNKNOWN_SONG]).status_code == 404
    assert browser.delete(one, headers=who).status_code == 204
    assert browser.get(one, headers=who).status_code == 404


@pytest.mark.db
def test_playlists_survive_tracks_that_leave(
    connect: Connect, database: str, tracks: list[str]
) -> None:
    browser = connect()
    who = bearer(register(browser))
    a, b, c, *_ = tracks
    one = f"{PLAYLISTS}/{new_playlist(browser, who, 'Mixed', [a, b, c]).json()['id']}"
    execute(database, f"UPDATE catalog.tracks SET status = 'hidden' WHERE id = '{b}'")
    opened = browser.get(one, headers=who).json()
    assert (ids(opened), opened["missing_count"]) == ([a, c], 1)
    order = browser.put(f"{one}/items/order", json={"items": [ref(c), ref(a)]}, headers=who)
    assert order.status_code == 204
    execute(database, f"UPDATE catalog.tracks SET status = 'active' WHERE id = '{b}'")
    assert ids(browser.get(one, headers=who).json()) == [c, a, b]
    # Removing a provider deletes the rows. Adding afterwards still works.
    execute(database, f"DELETE FROM catalog.tracks WHERE id = '{a}'")
    browser.post(f"{one}/items", json={"items": [ref(tracks[3])]}, headers=who)
    opened = browser.get(one, headers=who).json()
    assert (ids(opened), opened["missing_count"]) == ([c, b, tracks[3]], 0)


@pytest.mark.db
def test_adding_at_the_same_time_keeps_every_track(connect: Connect, tracks: list[str]) -> None:
    browser = connect()
    who = bearer(register(browser))
    one = f"{PLAYLISTS}/{new_playlist(browser, who, 'Busy').json()['id']}"

    def add(track: str) -> int:
        body = {"items": [ref(track)]}
        return browser.post(f"{one}/items", json=body, headers=who).status_code

    with ThreadPoolExecutor(5) as pool:
        assert set(pool.map(add, tracks)) == {200}
    assert set(ids(browser.get(one, headers=who).json())) == set(tracks)


@pytest.mark.db
def test_playlists_have_limits(
    connect: Connect, tracks: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("moodmusic_api.modules.library.service.MAX_PLAYLISTS", 1)
    monkeypatch.setattr("moodmusic_api.modules.library.service.MAX_PLAYLIST_ITEMS", 2)
    browser = connect()
    who = bearer(register(browser))
    one = f"{PLAYLISTS}/{new_playlist(browser, who, 'Only', tracks[:1]).json()['id']}"
    second = new_playlist(browser, who, "Second")
    assert (second.status_code, problem(second)) == (409, "conflict")
    full = browser.post(
        f"{one}/items", json={"items": [ref(item) for item in tracks[1:3]]}, headers=who
    )
    assert (full.status_code, problem(full)) == (409, "conflict")
    assert browser.get(one, headers=who).json()["item_count"] == 1


@pytest.mark.db
def test_only_the_owner_reaches_a_library(connect: Connect, tracks: list[str]) -> None:
    owner, thief = connect(), connect()
    who, other = bearer(register(owner)), bearer(register(thief, "other@example.com"))
    a, b, *_ = tracks
    mark(owner, who, a, "like")
    save(owner, who, a)
    one = f"{PLAYLISTS}/{new_playlist(owner, who, 'Mine', [a]).json()['id']}"
    before = owner.get(one, headers=who).json()
    requests = [
        ("GET", one, None),
        ("PATCH", one, {"name": "Stolen"}),
        ("POST", f"{one}/items", {"items": [ref(b)]}),
        ("PUT", f"{one}/items/order", {"items": [ref(a)]}),
        ("DELETE", f"{one}/items/{path_of(a)}", None),
        ("DELETE", one, None),
    ]
    for method, path, body in requests:
        assert thief.request(method, path, json=body, headers=other).status_code == 404
        assert thief.request(method, path, json=body).status_code == 401
    thief.delete(f"/api/v1/me/ratings/{path_of(a)}", headers=other)
    thief.delete(f"/api/v1/me/library/{path_of(a)}", headers=other)
    assert marks(thief, other) == NO_MARKS
    assert thief.get(PLAYLISTS, headers=other).json()["items"] == []
    assert marks(owner, who) == {"liked": [a], "disliked": [], "saved": [a]}
    assert owner.get(one, headers=who).json() == before
    for path in ("me/marks", "me/ratings?rating=like", "me/library", "playlists"):
        assert thief.get(f"/api/v1/{path}").status_code == 401


@pytest.mark.db
def test_songs_with_a_report_are_kept_next_to_tracks(
    connect: Connect, database: str, track: str
) -> None:
    browser = connect()
    who = bearer(register(browser))
    assert (mark(browser, who, SONG, "like"), save(browser, who, SONG)) == (204, 204)
    assert save(browser, who, track) == 204
    saved = browser.get("/api/v1/me/library", headers=who).json()
    assert ids(saved) == [track, SONG]
    assert saved["items"][1] == {
        "track": None,
        "song": {"mbid": SONG, "title": "Song", "artist": "Singer"},
    }
    assert ids(browser.get("/api/v1/me/ratings?rating=like", headers=who).json()) == [SONG]
    one = f"{PLAYLISTS}/{new_playlist(browser, who, 'Mixed', [SONG, track]).json()['id']}"
    body = {"items": [ref(track), ref(SONG)]}
    assert browser.put(f"{one}/items/order", json=body, headers=who).status_code == 204
    assert ids(browser.get(one, headers=who).json()) == [track, SONG]
    # The kind belongs to the ID.
    wrong = {"items": [{"kind": "track", "id": SONG}]}
    assert browser.post(f"{one}/items", json=wrong, headers=who).status_code == 404
    export = browser.post("/api/v1/me/export", headers=who).json()
    assert [(e["kind"], e["title"]) for e in export["playlists"][0]["tracks"]] == [
        ("track", "Slow Harbour"),
        ("song", "Song"),
    ]
    # Removing a provider leaves the song.
    execute(database, f"DELETE FROM catalog.tracks WHERE id = '{track}'")
    assert ids(browser.get(one, headers=who).json()) == [SONG]
    song = f"{one}/items/{path_of(SONG)}"
    assert browser.delete(song, headers=who).status_code == 204
    assert ids(browser.get(one, headers=who).json()) == []


@pytest.mark.db
def test_a_library_follows_a_song_that_musicbrainz_merged(connect: Connect, database: str) -> None:
    unmerge = f"UPDATE catalog.report_songs SET merged_into = NULL WHERE mbid = '{OLD_SONG}'"
    merge = f"UPDATE catalog.report_songs SET merged_into = '{SONG}' WHERE mbid = '{OLD_SONG}'"
    execute(database, unmerge)
    browser = connect()
    who = bearer(register(browser))
    mark(browser, who, OLD_SONG, "like")
    save(browser, who, OLD_SONG)
    one = f"{PLAYLISTS}/{new_playlist(browser, who, 'Old', [OLD_SONG]).json()['id']}"
    execute(database, merge)
    both = [OLD_SONG, SONG]
    assert marks(browser, who) == {"liked": both, "disliked": [], "saved": both}
    added = browser.post(f"{one}/items", json={"items": [ref(SONG)]}, headers=who)
    assert added.json() == {"added": 0}
    mark(browser, who, SONG, "dislike")  # replaces the like of the old ID
    assert marks(browser, who) == {"liked": [], "disliked": [SONG], "saved": both}
    path = f"/api/v1/me/library/{path_of(SONG)}"
    assert browser.delete(path, headers=who).status_code == 204
    assert marks(browser, who)["saved"] == []
    # An old address still works, and the song is kept under its current ID.
    save(browser, who, OLD_SONG)
    assert marks(browser, who)["saved"] == [SONG]


# ------------------------------------------------------------------ mood check-ins
CHECKINS = "/api/v1/mood-checkins"
CHECKIN = {
    "valence": -0.3172,
    "arousal": 0.5283,
    "energy": 3,
    "stress": 4,
    "focus": 2,
    "labels": ["tense", "restless", "tense"],
    "note": "  Deadline tomorrow ",
    "desired": {"goal": "focus", "valence": 0.2164, "arousal": -0.1395},
    "activity": "studying",
}
NOTHING_WANTED = {"goal": None, "valence": None, "arousal": None}


def check_in(browser: TestClient, who: dict[str, str], body: Any = CHECKIN) -> httpx.Response:
    return browser.post(CHECKINS, json=body, headers=who)


def checkins(browser: TestClient, who: dict[str, str], **params: Any) -> Any:
    response = browser.get(CHECKINS, params=params, headers=who)
    assert response.status_code == 200, response.text
    return response.json()


def purge_checkins(browser: TestClient) -> int:
    assert browser.portal is not None
    return int(browser.portal.call(browser.app.state.privacy.purge_withdrawn_checkins))  # type: ignore[attr-defined]


def delete_after(browser: TestClient, who: dict[str, str]) -> str | None:
    listed = browser.get("/api/v1/me/consents", headers=who).json()["consents"]
    assert [c["delete_after"] for c in listed[1:]] == [None, None]
    due: str | None = listed[0]["delete_after"]
    return due


@pytest.mark.db
def test_checkins_are_stored_only_with_consent(connect: Connect, database: str) -> None:
    browser = connect()
    who = bearer(register(browser))

    def refused(response: httpx.Response) -> bool:
        body = response.json()
        return (response.status_code, problem(response), body["purpose"]) == (
            403,
            "consent-required",
            "mood_tracking",
        )

    assert refused(check_in(browser, who))  # never asked
    choose(browser, who, "mood_tracking", False)
    assert refused(check_in(browser, who))
    assert execute(database, "SELECT * FROM wellbeing.mood_checkins") == []

    choose(browser, who, "mood_tracking", True)
    saved = check_in(browser, who)
    assert saved.status_code == 201
    choose(browser, who, "mood_tracking", False)
    one = f"{CHECKINS}/{saved.json()['id']}"
    assert refused(check_in(browser, who))
    assert refused(browser.patch(one, json={"note": "more"}, headers=who))
    # What is already there can still be seen and deleted.
    assert checkins(browser, who)["items"] == [saved.json()]
    assert browser.delete(one, headers=who).status_code == 204


@pytest.mark.db
def test_a_checkin_can_be_read_corrected_and_deleted(connect: Connect, database: str) -> None:
    browser = connect()
    who = bearer(register(browser))
    choose(browser, who, "mood_tracking", True)
    saved = check_in(browser, who).json()
    expected = CHECKIN | {"labels": ["tense", "restless"], "note": "Deadline tomorrow"}
    assert {name: saved[name] for name in CHECKIN} == expected
    one = f"{CHECKINS}/{saved['id']}"
    assert browser.get(one, headers=who).json() == saved

    [(stored,)] = execute(database, "SELECT note_ciphertext FROM wellbeing.mood_checkins")
    assert b"Deadline" not in stored
    changed = browser.patch(one, json={"valence": 0.5, "note": "Done"}, headers=who)
    assert changed.json() == saved | {"valence": 0.5, "note": "Done"}
    cleared = {"note": " ", "desired": None, "stress": None, "labels": []}
    after = saved | {"valence": 0.5, "note": None, "stress": None, "labels": []}
    assert browser.patch(one, json=cleared, headers=who).json() == after | {
        "desired": NOTHING_WANTED
    }
    assert browser.patch(one, json={}, headers=who).status_code == 200

    smallest = check_in(browser, who, {"valence": 0, "arousal": 0}).json()
    assert (smallest["labels"], smallest["desired"]) == ([], NOTHING_WANTED)
    assert browser.delete(one, headers=who).status_code == 204
    assert browser.get(one, headers=who).status_code == 404
    assert execute(database, "SELECT count(*) FROM wellbeing.mood_checkins") == [(1,)]
    assert browser.delete("/api/v1/me/wellbeing", headers=who).status_code == 204
    assert execute(database, "SELECT count(*) FROM wellbeing.mood_checkins") == [(0,)]


@pytest.mark.parametrize(
    "wrong",
    [
        {"valence": 1.01},
        {"arousal": None},
        {"stress": 6},
        {"labels": ["depressed"]},
        {"note": "x" * 501},
        {"desired": {"goal": "sleep"}},
        {"desired": {"valence": 0.1}},
        {"activity": "driving"},
        {"user_id": "someone"},
    ],
)
def test_wrong_checkins_are_refused_without_echoing_them(wrong: dict[str, Any]) -> None:
    with TestClient(app_for(UNREACHABLE)) as browser:
        token = jwt.encode(
            {
                "sub": SONG,
                "sid": SONG,
                "role": "user",
                "iss": "moodmusic-api",
                "aud": "moodmusic-web",
                "iat": datetime.now(UTC),
                "exp": datetime.now(UTC) + timedelta(minutes=5),
            },
            SECRET,
            headers={"kid": browser.app.state.access_tokens._signing_kid},  # type: ignore[attr-defined]
        )
        who = {"Authorization": f"Bearer {token}"}
        for response in (
            check_in(browser, who, CHECKIN | wrong),
            browser.patch(f"{CHECKINS}/{SONG}", json=wrong, headers=who),
        ):
            assert response.status_code == 422
            assert "depressed" not in response.text
            assert "xxx" not in response.text


@pytest.mark.db
def test_checkins_page_and_filter_newest_first(connect: Connect, database: str) -> None:
    browser = connect()
    who = bearer(register(browser))
    choose(browser, who, "mood_tracking", True)
    ids = []
    for _ in range(5):
        ids.append(check_in(browser, who).json()["id"])
        time.sleep(0.002)  # IDs are ordered by the millisecond
    page = checkins(browser, who, limit=2)
    seen = [item["id"] for item in page["items"]]
    while page["next_cursor"]:
        page = checkins(browser, who, limit=2, cursor=page["next_cursor"])
        seen += [item["id"] for item in page["items"]]
    assert seen == ids[::-1]

    execute(
        database,
        "UPDATE wellbeing.mood_checkins SET created_at = '2026-01-02T10:00Z' "
        f"WHERE id = '{ids[0]}'",
    )
    day = {"from": "2026-01-02T00:00:00+05:30", "to": "2026-01-03T00:00:00+05:30"}
    assert [item["id"] for item in checkins(browser, who, **day)["items"]] == [ids[0]]
    assert browser.get(CHECKINS, params={"from": "2026-01-02"}, headers=who).status_code == 422


@pytest.mark.db
def test_only_the_owner_reaches_checkins(connect: Connect) -> None:
    owner, thief = connect(), connect()
    who, other = bearer(register(owner)), bearer(register(thief, "other@example.com"))
    for browser, person in ((owner, who), (thief, other)):
        choose(browser, person, "mood_tracking", True)
    saved = check_in(owner, who).json()
    one = f"{CHECKINS}/{saved['id']}"
    for method, body in (("GET", None), ("PATCH", {"valence": 1}), ("PATCH", {}), ("DELETE", None)):
        assert thief.request(method, one, json=body, headers=other).status_code == 404
        assert thief.request(method, one, json=body).status_code == 401
    assert checkins(thief, other)["items"] == []
    assert thief.delete("/api/v1/me/wellbeing", headers=other).status_code == 204
    assert checkins(owner, who)["items"] == [saved]
    for method, path in (("GET", CHECKINS), ("POST", CHECKINS), ("DELETE", "/api/v1/me/wellbeing")):
        assert connect().request(method, path, json=CHECKIN).status_code == 401


@pytest.mark.db
def test_withdrawing_consent_deletes_checkins_after_thirty_days(
    connect: Connect, database: str
) -> None:
    browser, other = connect(), connect()
    who, kept = bearer(register(browser)), bearer(register(other, "other@example.com"))
    choose(browser, who, "mood_tracking", False)  # nothing was ever kept, so nothing is due
    assert delete_after(browser, who) is None
    for person, headers in ((browser, who), (other, kept)):
        choose(person, headers, "mood_tracking", True)
        check_in(person, headers)

    due = choose(browser, who, "mood_tracking", False).json()["delete_after"]
    assert due == delete_after(browser, who)
    left = datetime.fromisoformat(due) - datetime.now(UTC)
    assert timedelta(days=29, hours=23) < left <= timedelta(days=30)
    assert purge_checkins(browser) == 0

    end_grace_period(database)
    choose(browser, who, "mood_tracking", True)  # just in time
    assert delete_after(browser, who) is None
    assert purge_checkins(browser) == 0
    assert len(checkins(browser, who)["items"]) == 1

    finish_onboarding(browser, who, ALL_OFF)  # a no on the welcome screen counts as well
    end_grace_period(database)
    assert purge_checkins(browser) == 1
    assert purge_checkins(browser) == 0
    assert checkins(browser, who)["items"] == []
    assert delete_after(browser, who) is None
    assert len(checkins(other, kept)["items"]) == 1
    statuses = execute(database, "SELECT status FROM ops.data_requests ORDER BY requested_at")
    assert statuses == [("cancelled",), ("completed",)]


@pytest.mark.db
def test_notes_need_a_key_and_survive_its_rotation(database: str) -> None:
    def visit(**settings: Any) -> tuple[bool, httpx.Response, Any]:
        with TestClient(app_for(database, **settings)) as browser:
            who = bearer(login(browser))
            options = browser.get(f"{CHECKINS}/options", headers=who).json()
            return options["can_save_notes"], check_in(browser, who), checkins(browser, who)

    with TestClient(app_for(database)) as browser:
        who = bearer(register(browser))
        choose(browser, who, "mood_tracking", True)
        first = check_in(browser, who).json()

    def first_note(listed: Any) -> tuple[Any, bool]:
        [item] = [item for item in listed["items"] if item["id"] == first["id"]]
        return item["note"], item["is_note_unreadable"]

    can_save, saved, listed = visit(notes_key=None)
    assert (can_save, saved.status_code, first_note(listed)) == (False, 503, (None, True))
    new = SecretStr("another-notes-key-that-is-long-enough")
    can_save, saved, listed = visit(notes_key=new, notes_previous_key=SecretStr(NOTES_KEY))
    assert (can_save, saved.status_code) == (True, 201)
    assert first_note(listed) == ("Deadline tomorrow", False)
    # A note moved to another check-in does not open there.
    execute(
        database,
        "UPDATE wellbeing.mood_checkins SET (note_ciphertext, note_key_id) = (SELECT "
        "note_ciphertext, note_key_id FROM wellbeing.mood_checkins "
        f"WHERE id = '{saved.json()['id']}') WHERE id = '{first['id']}'",
    )
    assert first_note(visit(notes_key=new)[2]) == (None, True)


@pytest.mark.db
def test_no_checkin_value_reaches_the_logs(
    database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(app_for(database, log_level="DEBUG"), raise_server_exceptions=False) as browser:
        who = bearer(register(browser))
        check_in(browser, who)  # refused: no consent
        choose(browser, who, "mood_tracking", True)
        one = f"{CHECKINS}/{check_in(browser, who).json()['id']}"
        browser.patch(one, json=CHECKIN, headers=who)
        check_in(browser, who, CHECKIN | {"stress": 9})
        checkins(browser, who)
        execute(database, "ALTER TABLE wellbeing.mood_checkins RENAME COLUMN labels TO broken")
        try:
            assert check_in(browser, who).status_code == 500  # with a stack trace in the log
        finally:
            execute(database, "ALTER TABLE wellbeing.mood_checkins RENAME COLUMN broken TO labels")
        browser.delete(one, headers=who)
    logs = capsys.readouterr().out
    assert "request.unhandled_error" in logs
    assert "/mood-checkins/{checkin_id}" in logs
    for value in ("0.3172", "0.5283", "0.2164", "0.1395", "Deadline", "restless", "studying"):
        assert value not in logs


# ------------------------------------------------------------------ deletion and export
CANCEL = "/api/v1/auth/deletion/cancel"


def delete_account(browser: TestClient, who: dict[str, str], password: str = PASSWORD) -> Any:
    return browser.request("DELETE", "/api/v1/me", json={"password": password}, headers=who)


def cancel(browser: TestClient, password: str = PASSWORD) -> httpx.Response:
    return browser.post(CANCEL, json={"email": "sam@example.com", "password": password})


def purge(browser: TestClient) -> int:
    assert browser.portal is not None
    return int(browser.portal.call(browser.app.state.privacy.purge_deleted_accounts))  # type: ignore[attr-defined]


def end_grace_period(url: str) -> None:
    execute(url, "UPDATE ops.data_requests SET scheduled_for = now() WHERE status = 'pending'")


@pytest.mark.db
def test_deleting_an_account_locks_it_at_once(connect: Connect, database: str) -> None:
    laptop, phone = connect(), connect()
    who = bearer(register(laptop))
    login(phone)
    response = delete_account(laptop, who)
    assert response.status_code == 202
    assert response.json()["status"] == "pending_deletion"
    assert "mm_refresh" not in laptop.cookies
    assert refresh(phone).status_code == 401
    assert laptop.get("/api/v1/me", headers=who).status_code == 401
    assert laptop.post("/api/v1/me/export", headers=who).status_code == 401
    assert delete_account(laptop, who).status_code == 401

    refused = login(connect())
    assert (refused.status_code, problem(refused)) == (409, "account-pending-deletion")
    assert refused.json()["cancel_url"] == CANCEL
    ends = datetime.fromisoformat(refused.json()["grace_period_ends"])
    assert ends == datetime.fromisoformat(response.json()["grace_period_ends"])
    assert timedelta(days=6, hours=23) < ends - datetime.now(UTC) <= timedelta(days=7)
    # Only someone with the password learns that the account is being deleted.
    assert login(connect(), password="wrong password").status_code == 401
    assert purge(laptop) == 0


@pytest.mark.db
def test_deletion_needs_the_password_and_limits_guesses(connect: Connect) -> None:
    browser = connect()
    who = bearer(register(browser))
    assert delete_account(connect(), {}).status_code == 401
    wrong = [delete_account(browser, who, "not my password") for _ in range(6)]
    assert [response.status_code for response in wrong] == [422] * 5 + [429]
    assert wrong[0].json()["errors"][0]["code"] == "wrong_password"
    assert "not my password" not in wrong[0].text
    assert refresh(browser).status_code == 200


@pytest.mark.db
def test_a_deletion_can_be_cancelled(connect: Connect, database: str) -> None:
    browser = connect()
    who = bearer(register(browser))
    rate(browser, who, "calm")
    delete_account(browser, who)
    assert cancel(connect(), "wrong password").status_code == 401
    # Even after the seven days, as long as the data is still there.
    end_grace_period(database)
    back = connect()
    answer = cancel(back)
    assert answer.status_code == 200
    assert purge(back) == 0
    assert back.get(REPORT, headers=bearer(answer)).json()["your_mood_rating"] == "calm"
    assert refresh(back).status_code == 200
    assert login(connect()).status_code == 200
    assert cancel(connect()).status_code == 200  # nothing left to cancel: a plain sign-in
    # The same person can ask again.
    assert delete_account(back, bearer(answer)).status_code == 202
    statuses = execute(database, "SELECT status FROM ops.data_requests ORDER BY requested_at")
    assert statuses == [("cancelled",), ("pending",)]


@pytest.mark.db
def test_purge_leaves_no_trace_of_the_user(connect: Connect, database: str, track: str) -> None:
    browser, other = connect(), connect()
    session = register(browser)
    who, user_id = bearer(session), session.json()["user"]["id"]
    rate(browser, who, "calm")
    choose(browser, who, "mood_tracking", True)
    check_in(browser, who)
    choose(browser, who, "mood_tracking", False)  # the check-ins wait for their own deletion
    start(browser, who, song_mbid=SONG)
    mark(browser, who, track, "dislike")
    save(browser, who, track)
    playlist = new_playlist(browser, who, "Evenings", [track]).json()["id"]
    kept = bearer(register(other, "other@example.com"))
    rate(other, kept, "sad")
    delete_account(browser, who)
    end_grace_period(database)
    with ThreadPoolExecutor(3) as pool:  # several API instances may run the job at once
        assert sum(pool.map(purge, [browser] * 3)) == 1

    tables = execute(
        database,
        "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables "
        "WHERE schemaname NOT IN ('pg_catalog', 'information_schema')",
    )
    assert ("activity.song_mood_ratings",) in tables
    for (table,) in tables:
        for trace in (user_id, playlist, "sam@example.com"):
            found = execute(database, f"SELECT 1 FROM {table} t WHERE t::text LIKE '%{trace}%'")
            assert found == [], table
    done = execute(
        database, "SELECT user_id, status, completed_at IS NOT NULL FROM ops.data_requests"
    )
    assert done == [(None, "completed", True)] * 2
    last = execute(database, "SELECT action FROM ops.audit_events ORDER BY id DESC LIMIT 1")
    assert last == [("deletion_completed",)]
    assert other.get(REPORT, headers=kept).json()["your_mood_rating"] == "sad"

    # The access token outlives the account for up to 15 minutes, but can no longer write.
    assert rate(browser, who, "calm").status_code == 401
    assert browser.get("/api/v1/me", headers=who).status_code == 401
    assert login(connect()).status_code == 401
    assert register(connect()).status_code == 201  # the email is free again


@pytest.mark.db
def test_the_running_app_purges_by_itself(connect: Connect, database: str) -> None:
    browser = connect()
    delete_account(browser, bearer(register(browser)))
    end_grace_period(database)
    with TestClient(app_for(database)):  # the job runs when the app starts
        for _ in range(100):
            if execute(database, "SELECT count(*) FROM identity.users") == [(0,)]:
                return
            time.sleep(0.05)
    pytest.fail("the account was not deleted")


# Where each table with personal data is found in the export. A new table must be added here.
EXPORTED = {
    "identity.auth_sessions": "sign_ins",
    "activity.song_mood_ratings": "song_mood_ratings",
    "identity.consents": "consents",
    "activity.plays": "plays",
    "activity.track_ratings": "track_ratings",
    "activity.feedback_events": "track_feedback",
    "activity.library_tracks": "saved_tracks",
    "activity.playlists": "playlists",
    "wellbeing.mood_checkins": "mood_checkins",
    "ops.data_requests": "privacy_requests",
}


@pytest.mark.db
def test_export_contains_everything_of_this_user_only(
    connect: Connect, database: str, track: str
) -> None:
    browser, other = connect(), connect()
    register(browser, display_name="Sam")
    delete_account(browser, bearer(login(browser)))
    who = bearer(cancel(browser))
    rate(browser, who, "calm")
    choose(browser, who, "mood_tracking", True)
    check_in(browser, who)
    choose(browser, who, "mood_tracking", False)
    start(browser, who, track_id=track)
    start(browser, who, song_mbid=SONG)
    mark(browser, who, track, "like")
    save(browser, who, track)
    new_playlist(browser, who, "Evenings", [track])
    rate(other, bearer(register(other, "other@example.com")), "sad")

    response = browser.post("/api/v1/me/export", headers=who)
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment; filename=")
    assert response.headers["cache-control"] == "no-store"
    export = response.json()
    AccountExport.model_validate_json(response.text)
    assert (export["profile"]["email"], export["profile"]["display_name"]) == (
        "sam@example.com",
        "Sam",
    )
    assert "other@example.com" not in response.text
    assert [c["granted"] for c in export["consents"]] == [True, False]
    assert [(p["title"], p["artist"], p["source"]) for p in export["plays"]] == [
        ("Slow Harbour", "Lumen Fields", "jamendo"),
        ("Song", "Singer", "youtube"),
    ]
    [checkin] = export["mood_checkins"]
    assert (checkin["note"], checkin["valence"]) == ("Deadline tomorrow", -0.3172)
    [liked], [saved], [playlist] = (
        export[section] for section in ("track_ratings", "saved_tracks", "playlists")
    )
    assert (liked["title"], liked["rating"], saved["artist"]) == (
        "Slow Harbour",
        "like",
        "Lumen Fields",
    )
    assert (playlist["name"], playlist["tracks"][0]["title"]) == ("Evenings", "Slow Harbour")
    assert [event["type"] for event in export["track_feedback"]] == ["like", "save"]
    [rating] = export["song_mood_ratings"]
    assert (rating["song_mbid"], rating["title"], rating["mood"]) == (SONG, "Song", "calm")
    assert [s["end_reason"] for s in export["sign_ins"]] == ["account_deletion"] * 2 + [None]
    actions = [event["action"] for event in export["security_events"]]
    assert actions[-1] == "export_completed"
    assert {"deletion_requested", "deletion_cancelled"} <= set(actions)
    stored_hash = execute(database, "SELECT password_hash FROM identity.users")[0][0]
    assert stored_hash not in response.text

    owned = execute(
        database,
        "SELECT DISTINCT conrelid::regclass::text FROM pg_constraint "
        "WHERE contype = 'f' AND confrelid = 'identity.users'::regclass",
    )
    assert {table for (table,) in owned} == set(EXPORTED)
    assert all(export[section] for section in EXPORTED.values())


@pytest.mark.db
def test_exports_are_limited_to_three_a_day(connect: Connect) -> None:
    browser = connect()
    who = bearer(register(browser))
    codes = [browser.post("/api/v1/me/export", headers=who).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert browser.post("/api/v1/me/export").status_code == 401


def test_the_export_schema_is_public() -> None:
    with TestClient(app_for(UNREACHABLE)) as browser:
        schema = browser.get("/api/v1/schemas/export-v1.json").json()
    assert set(EXPORTED.values()) < set(schema["required"]) | set(schema["properties"])
