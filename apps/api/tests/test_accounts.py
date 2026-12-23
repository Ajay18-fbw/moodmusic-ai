"""Sign-up, sign-in, refresh rotation and song mood ratings, from HTTP down to PostgreSQL."""

# ruff: noqa: S608  # the SQL below is built from constants of this file
from __future__ import annotations

import asyncio
import os
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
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

SONG = "11111111-1111-4111-8111-111111111111"
OLD_SONG = "77777777-7777-4777-8777-777777777777"
UNKNOWN_SONG = "99999999-9999-4999-8999-999999999999"
UNREACHABLE = "postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"
PASSWORD = "plum lantern gravel"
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
    execute(migrated, "TRUNCATE identity.users, catalog.report_songs, ops.audit_events CASCADE")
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


@pytest.mark.parametrize("missing", ["jwt_secret", "pseudonym_key", "app_origin"])
def test_production_needs_every_auth_setting(missing: str) -> None:
    complete: dict[str, Any] = {
        "environment": Environment.PRODUCTION,
        "pseudonym_key": SecretStr("x" * 32),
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


@pytest.mark.db
def test_deleting_a_user_leaves_no_trace_of_their_id(connect: Connect, database: str) -> None:
    browser = connect()
    session = register(browser)
    who, user_id = bearer(session), session.json()["user"]["id"]
    rate(browser, who, "calm")
    login(connect())
    execute(database, f"DELETE FROM identity.users WHERE id = '{user_id}'")

    tables = execute(
        database,
        "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables "
        "WHERE schemaname NOT IN ('pg_catalog', 'information_schema')",
    )
    assert ("activity.song_mood_ratings",) in tables
    for (table,) in tables:
        found = execute(database, f"SELECT 1 FROM {table} t WHERE t::text LIKE '%{user_id}%'")
        assert found == [], table

    # The access token outlives the account for up to 15 minutes, but can no longer write.
    assert rate(browser, who, "calm").status_code == 401
    assert browser.get("/api/v1/me", headers=who).status_code == 401
    assert refresh(browser).status_code == 401
