from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from pydantic import SecretStr

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.main import create_app

UNREACHABLE = "postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"


def test_healthz_is_ok_and_carries_request_id_and_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    uuid.UUID(response.headers["x-request-id"])  # a valid UUID was generated
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


def test_valid_inbound_request_id_is_echoed(client: TestClient) -> None:
    inbound = str(uuid.uuid4())
    response = client.get("/api/v1/healthz", headers={"X-Request-ID": inbound})
    assert response.headers["x-request-id"] == inbound


def test_invalid_inbound_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/healthz", headers={"X-Request-ID": "<script>"})
    assert response.headers["x-request-id"] != "<script>"
    uuid.UUID(response.headers["x-request-id"])


def test_version_reports_build_without_secrets(client: TestClient) -> None:
    body = client.get("/api/v1/version").json()
    assert body == {"version": "0.1.0", "git_sha": "unknown", "api": "v1"}


def test_readyz_returns_problem_when_database_is_unreachable(client: TestClient) -> None:
    response = client.get("/api/v1/readyz")

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "https://moodmusic.app/problems/service-unavailable"
    assert body["checks"] == {"database": "unreachable"}
    assert body["request_id"] == response.headers["x-request-id"]
    assert "nothing" not in response.text  # the database password never appears


def test_docs_are_served_outside_production(client: TestClient) -> None:
    assert client.get("/api/v1/openapi.json").status_code == 200
    docs = client.get("/api/v1/docs")
    assert docs.status_code == 200
    assert "content-security-policy" not in docs.headers  # Swagger UI needs its scripts


def test_docs_are_disabled_in_production() -> None:
    settings = Settings(
        database_url=SecretStr(UNREACHABLE),
        environment=Environment.PRODUCTION,
        jwt_secret=SecretStr("j" * 32),
        pseudonym_key=SecretStr("p" * 32),
        notes_key=SecretStr("n" * 32),
        app_origin="https://app.example",
        log_json=True,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/docs").status_code == 404
        assert client.get("/api/v1/openapi.json").status_code == 404
