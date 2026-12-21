"""Problem-details contract: every error is RFC 9457 JSON and never leaks internals or inputs."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.main import create_app

PROBLEM = "https://moodmusic.app/problems/"


class EchoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=12)
    count: int


def _app_with_test_routes() -> FastAPI:
    settings = Settings(
        database_url=SecretStr("postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"),
        environment=Environment.TEST,
        max_body_bytes=2048,
    )
    app = create_app(settings)

    @app.post("/api/v1/_test/echo")
    async def echo(payload: EchoIn) -> dict[str, int]:
        return {"count": payload.count}

    @app.get("/api/v1/_test/boom")
    async def boom() -> None:
        raise RuntimeError("database password is hunter2")

    return app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(_app_with_test_routes(), raise_server_exceptions=False) as test_client:
        yield test_client


def _assert_problem(response_json: dict[str, object], status: int, type_suffix: str) -> None:
    assert response_json["status"] == status
    assert response_json["type"] == PROBLEM + type_suffix
    assert isinstance(response_json["title"], str)
    assert response_json["request_id"]


def test_unknown_route_is_a_not_found_problem(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    _assert_problem(body, 404, "not-found")
    assert body["instance"] == "/api/v1/does-not-exist"
    assert body["request_id"] == response.headers["x-request-id"]


def test_wrong_method_is_a_problem(client: TestClient) -> None:
    response = client.post("/api/v1/healthz")
    assert response.status_code == 405
    _assert_problem(response.json(), 405, "method-not-allowed")


def test_validation_errors_list_locations_but_never_echo_inputs(client: TestClient) -> None:
    response = client.post(
        "/api/v1/_test/echo",
        json={"password": "tiny-pw", "count": "many", "extra_field": "sneaky-value"},
    )
    assert response.status_code == 422
    body = response.json()
    _assert_problem(body, 422, "validation-error")
    locations = {tuple(error["loc"]) for error in body["errors"]}
    assert ("body", "password") in locations
    assert ("body", "count") in locations
    assert ("body", "extra_field") in locations  # unknown fields are rejected
    for submitted in ("tiny-pw", "many", "sneaky-value"):
        assert submitted not in response.text


def test_unhandled_errors_are_generic(client: TestClient) -> None:
    response = client.get("/api/v1/_test/boom")
    assert response.status_code == 500
    body = response.json()
    _assert_problem(body, 500, "internal")
    assert "hunter2" not in response.text
    assert "RuntimeError" not in response.text
    assert response.headers["x-request-id"] == body["request_id"]


def test_declared_oversized_body_is_rejected_before_reading(client: TestClient) -> None:
    response = client.post(
        "/api/v1/_test/echo",
        content=b"x" * 4096,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    _assert_problem(response.json(), 413, "payload-too-large")
    assert response.headers["x-content-type-options"] == "nosniff"


def test_streamed_oversized_body_is_rejected(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(8):
            yield b"x" * 512  # 4 KiB in total, sent without Content-Length

    response = client.post(
        "/api/v1/_test/echo", content=chunks(), headers={"content-type": "application/json"}
    )
    assert response.status_code == 413
    _assert_problem(response.json(), 413, "payload-too-large")


def test_body_within_limit_is_accepted(client: TestClient) -> None:
    response = client.post(
        "/api/v1/_test/echo", json={"password": "a-long-enough-pass", "count": 3}
    )
    assert response.status_code == 200
    assert response.json() == {"count": 3}
