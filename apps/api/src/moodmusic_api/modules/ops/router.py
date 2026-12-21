from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from moodmusic_api.core.config import Settings
from moodmusic_api.core.db import check_database
from moodmusic_api.core.errors import ServiceUnavailableError

router = APIRouter(tags=["operational"])


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ReadinessResponse(BaseModel):
    status: Literal["ready"]
    checks: dict[str, str]


class VersionResponse(BaseModel):
    version: str
    git_sha: str
    api: Literal["v1"]


@router.get("/healthz", response_model=HealthResponse, summary="Liveness: the process is up")
async def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get(
    "/readyz",
    response_model=ReadinessResponse,
    summary="Readiness: database reachable and migrations at head",
    responses={503: {"description": "Not ready (problem details list the failing checks)"}},
)
async def readyz(request: Request) -> ReadinessResponse:
    checks = await check_database(request.app.state.engine)
    if any(result != "ok" for result in checks.values()):
        raise ServiceUnavailableError("The service is not ready yet.", checks=checks)
    return ReadinessResponse(status="ready", checks=checks)


@router.get("/version", response_model=VersionResponse, summary="Build version (no secrets)")
async def version(request: Request) -> VersionResponse:
    settings: Settings = request.app.state.settings
    return VersionResponse(version=settings.version, git_sha=settings.git_sha, api="v1")
