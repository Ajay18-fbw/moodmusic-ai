"""RFC 9457 problem details for every error response.

Error classes have a stable `type` URI (API_SPECIFICATION.md section 3). Responses never
contain exception text, stack traces, SQL, or the submitted input values.
"""

from __future__ import annotations

from enum import StrEnum
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from moodmusic_api.core.logging import get_logger

PROBLEM_BASE_URI = "https://moodmusic.app/problems/"
PROBLEM_MEDIA_TYPE = "application/problem+json"

log = get_logger(__name__)


class ProblemType(StrEnum):
    VALIDATION_ERROR = "validation-error"
    UNAUTHENTICATED = "unauthenticated"
    INVALID_CREDENTIALS = "invalid-credentials"
    FORBIDDEN = "forbidden"
    CONSENT_REQUIRED = "consent-required"
    NOT_FOUND = "not-found"
    METHOD_NOT_ALLOWED = "method-not-allowed"
    EMAIL_UNAVAILABLE = "email-unavailable"
    ACCOUNT_PENDING_DELETION = "account-pending-deletion"
    CONFLICT = "conflict"
    PAYLOAD_TOO_LARGE = "payload-too-large"
    RATE_LIMITED = "rate-limited"
    PROVIDER_UNAVAILABLE = "provider-unavailable"
    SERVICE_UNAVAILABLE = "service-unavailable"
    INTERNAL = "internal"

    @property
    def uri(self) -> str:
        return PROBLEM_BASE_URI + self.value


_STATUS_TO_TYPE: dict[int, ProblemType] = {
    401: ProblemType.UNAUTHENTICATED,
    403: ProblemType.FORBIDDEN,
    404: ProblemType.NOT_FOUND,
    405: ProblemType.METHOD_NOT_ALLOWED,
    409: ProblemType.CONFLICT,
    413: ProblemType.PAYLOAD_TOO_LARGE,
    429: ProblemType.RATE_LIMITED,
}


class AppError(Exception):
    """Base class for domain/application errors that map to a problem response."""

    problem_type: ProblemType = ProblemType.INTERNAL
    status_code: int = 500
    title: str = "Internal error"
    headers: dict[str, str] | None = None

    def __init__(self, detail: str | None = None, **extra: Any) -> None:
        super().__init__(detail or self.title)
        self.detail = detail
        self.extra = extra


class NotFoundError(AppError):
    problem_type = ProblemType.NOT_FOUND
    status_code = 404
    title = "Not found"


class UnauthenticatedError(AppError):
    problem_type = ProblemType.UNAUTHENTICATED
    status_code = 401
    title = "Unauthenticated"


class InvalidCredentialsError(AppError):
    problem_type = ProblemType.INVALID_CREDENTIALS
    status_code = 401
    title = "Invalid credentials"


class ForbiddenError(AppError):
    problem_type = ProblemType.FORBIDDEN
    status_code = 403
    title = "Forbidden"


class ConsentRequiredError(AppError):
    problem_type = ProblemType.CONSENT_REQUIRED
    status_code = 403
    title = "Consent required"


class ConflictError(AppError):
    problem_type = ProblemType.CONFLICT
    status_code = 409
    title = "Conflict"


class EmailUnavailableError(AppError):
    problem_type = ProblemType.EMAIL_UNAVAILABLE
    status_code = 409
    title = "Email unavailable"


class AccountPendingDeletionError(AppError):
    problem_type = ProblemType.ACCOUNT_PENDING_DELETION
    status_code = 409
    title = "Account pending deletion"


class RateLimitedError(AppError):
    problem_type = ProblemType.RATE_LIMITED
    status_code = 429
    title = "Too many requests"

    def __init__(self, *, retry_after: int) -> None:
        super().__init__("Too many attempts. Wait a moment, then try again.")
        self.headers = {"Retry-After": str(max(retry_after, 1))}


class InvalidInputError(AppError):
    """Input that passes the schema but not a business rule (same shape as schema errors)."""

    problem_type = ProblemType.VALIDATION_ERROR
    status_code = 422
    title = "Validation error"


class ProviderProblemError(AppError):
    problem_type = ProblemType.PROVIDER_UNAVAILABLE
    status_code = 503
    title = "Provider unavailable"

    def __init__(self, detail: str, *, provider: str, reason: str, retry_after: int | None) -> None:
        super().__init__(detail, provider=provider, reason=reason)
        if retry_after is not None:
            self.headers = {"Retry-After": str(retry_after)}


class PayloadTooLargeError(AppError):
    problem_type = ProblemType.PAYLOAD_TOO_LARGE
    status_code = 413
    title = "Payload too large"


class ServiceUnavailableError(AppError):
    problem_type = ProblemType.SERVICE_UNAVAILABLE
    status_code = 503
    title = "Service unavailable"


def problem_response(
    request: Request,
    *,
    status: int,
    type_uri: str,
    title: str,
    detail: str | None = None,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": type_uri,
        "title": title,
        "status": status,
        "instance": request.url.path,
        "request_id": request.scope.get("state", {}).get("request_id"),
    }
    if detail:
        body["detail"] = detail
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM_MEDIA_TYPE, headers=headers)


async def _app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101  # registered for AppError only
    return problem_response(
        request,
        status=exc.status_code,
        type_uri=exc.problem_type.uri,
        title=exc.title,
        detail=exc.detail,
        headers=exc.headers,
        **exc.extra,
    )


async def _http_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    problem = _STATUS_TO_TYPE.get(exc.status_code)
    title = HTTPStatus(exc.status_code).phrase
    # Framework-generated messages ("Not Found") are not useful details; only keep custom ones.
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail != title else None
    return problem_response(
        request,
        status=exc.status_code,
        type_uri=problem.uri if problem else "about:blank",
        title=title,
        detail=detail,
        headers=dict(exc.headers) if exc.headers else None,
    )


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Only location, message and code: the submitted values are never echoed back.
    errors = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg", ""), "code": err.get("type", "")}
        for err in exc.errors()
    ]
    return problem_response(
        request,
        status=422,
        type_uri=ProblemType.VALIDATION_ERROR.uri,
        title="Validation error",
        detail="The request did not pass validation.",
        errors=errors,
    )


async def _unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    log.error("request.unhandled_error", error_type=type(exc).__name__, exc_info=exc)
    response = problem_response(
        request,
        status=500,
        type_uri=ProblemType.INTERNAL.uri,
        title="Internal error",
        detail="Something went wrong on our side. Quote the request_id if you contact support.",
    )
    request_id = request.scope.get("state", {}).get("request_id")
    if request_id:
        response.headers["X-Request-ID"] = request_id
    return response


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)
