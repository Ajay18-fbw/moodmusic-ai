"""Request context middleware (pure ASGI, so it also wraps streaming responses).

For every HTTP request it:
- assigns a request ID (echoing a client-supplied `X-Request-ID` only if it is a valid UUID),
- binds it to the structlog context and to `scope["state"]` for the error handlers,
- enforces the request-body size limit (413 problem response),
- adds security headers and `Cache-Control: no-store` unless a route set its own,
- writes one access-log line per request using the route *template*, never the raw path.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import MutableMapping
from typing import Any

import structlog
from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from moodmusic_api.core.errors import PROBLEM_MEDIA_TYPE, ProblemType
from moodmusic_api.core.logging import get_logger

log = get_logger("moodmusic_api.access")

REQUEST_ID_HEADER = "x-request-id"
PAYLOAD_TOO_LARGE_DETAIL = "The request body is larger than this endpoint accepts."

# Applied to every API response. The SPA's own CSP is set where its static files are served.
API_SECURITY_HEADERS: dict[str, str] = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "x-frame-options": "DENY",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
# Swagger UI needs scripts and styles; docs exist only outside staging/production.
DOCS_PATH_PREFIXES = ("/api/v1/docs", "/api/v1/openapi.json")


def _valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        inbound_id = headers.get(REQUEST_ID_HEADER, "")
        request_id = inbound_id if _valid_uuid(inbound_id) else str(uuid.uuid4())

        state: MutableMapping[str, Any] = scope.setdefault("state", {})
        state["request_id"] = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        started = time.perf_counter()
        status_code = 500
        is_docs = scope["path"].startswith(DOCS_PATH_PREFIXES)

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                raw: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                present = {name.lower() for name, _ in raw}
                additions = {REQUEST_ID_HEADER: request_id, **API_SECURITY_HEADERS}
                if not is_docs:
                    additions["content-security-policy"] = API_CSP
                if b"cache-control" not in present:
                    additions["cache-control"] = "no-store"
                for name, value in additions.items():
                    if name.encode() not in present:
                        raw.append((name.encode(), value.encode()))
                message["headers"] = raw
            await send(message)

        declared = headers.get("content-length", "")
        try:
            if declared.isdigit() and int(declared) > self.max_body_bytes:
                # Reject before the application reads anything.
                await _send_payload_too_large(scope, send_with_headers, request_id)
            else:
                await self.app(
                    scope, _limited_receive(receive, self.max_body_bytes), send_with_headers
                )
        finally:
            route = scope.get("route")
            log.info(
                "request.completed",
                method=scope["method"],
                route=getattr(route, "path", "unmatched"),
                status=status_code,
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            structlog.contextvars.clear_contextvars()


async def _send_payload_too_large(scope: Scope, send: Send, request_id: str) -> None:
    body = json.dumps(
        {
            "type": ProblemType.PAYLOAD_TOO_LARGE.uri,
            "title": "Payload too large",
            "status": 413,
            "detail": PAYLOAD_TOO_LARGE_DETAIL,
            "instance": scope["path"],
            "request_id": request_id,
        }
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", PROBLEM_MEDIA_TYPE.encode()),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _limited_receive(receive: Receive, limit: int) -> Receive:
    """Count streamed body bytes, so a chunked upload without Content-Length is limited too.

    It raises an HTTPException because FastAPI converts any other exception raised while
    reading the body into a generic 400.
    """
    received = 0

    async def limited() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(status_code=413, detail=PAYLOAD_TOO_LARGE_DETAIL)
        return message

    return limited
