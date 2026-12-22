"""Structured logging with a scrubbing processor.

Privacy rule (SECURITY_AND_PRIVACY.md section 10): logs never contain passwords, tokens,
cookies, email addresses, mood values, notes or message content. The scrubber runs on
every event, including events from third-party libraries routed through stdlib logging,
so a careless `log.info(..., body=payload)` cannot leak sensitive values.
"""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import Mapping
from typing import Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

REDACTED = "[REDACTED]"
EMAIL_PLACEHOLDER = "[EMAIL]"
_MAX_DEPTH = 8

# Exact keys (case-insensitive) whose values are always removed.
SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        # credentials and session material
        "password",
        "new_password",
        "current_password",
        "token",
        "access_token",
        "refresh_token",
        "id_token",
        "authorization",
        "cookie",
        "set-cookie",
        "secret",
        "api_key",
        "apikey",
        "client_secret",
        "client_id",
        "database_url",
        "dsn",
        # personal data
        "email",
        "display_name",
        # wellbeing data (self-reports) and free text
        "valence",
        "arousal",
        "mood",
        "stress",
        "focus",
        "energy",
        "sleep_quality",
        "sleep_hours",
        "target_valence",
        "target_arousal",
        "label",
        "labels",
        "note",
        "notes",
        "note_ciphertext",
        "content",
        "content_ciphertext",
        "message",
        "messages",
        "body",
    }
)
# Keys containing any of these fragments are removed too (e.g. "x_refresh_token").
SENSITIVE_FRAGMENTS: tuple[str, ...] = (
    "password",
    "token",
    "secret",
    "authorization",
    "cookie",
    "api_key",
    "valence",
    "arousal",
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
_URL_CREDENTIALS_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@")
# Jamendo takes its client ID as a query parameter, so any logged request URL would contain it.
_CLIENT_ID_PARAM_RE = re.compile(r"(?i)\b(client_id=)[^&\s\"']+")


def is_sensitive_key(key: object) -> bool:
    lowered = str(key).lower()
    return lowered in SENSITIVE_KEYS or any(fragment in lowered for fragment in SENSITIVE_FRAGMENTS)


def scrub_text(text: str) -> str:
    text = _URL_CREDENTIALS_RE.sub(rf"\1{REDACTED}@", text)
    text = _CLIENT_ID_PARAM_RE.sub(rf"\1{REDACTED}", text)
    text = _JWT_RE.sub(REDACTED, text)
    text = _BEARER_RE.sub(f"Bearer {REDACTED}", text)
    return _EMAIL_RE.sub(EMAIL_PLACEHOLDER, text)


def scrub_value(value: Any, depth: int = 0) -> Any:
    """Recursively redact sensitive keys and sensitive patterns in strings."""
    if depth > _MAX_DEPTH:
        return REDACTED
    if isinstance(value, Mapping):
        return {
            key: REDACTED if is_sensitive_key(key) else scrub_value(item, depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [scrub_value(item, depth + 1) for item in value]
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, bytes | bytearray | memoryview):
        return REDACTED
    return value


def scrub_processor(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """structlog processor: scrub every field. The event text keeps its key but is pattern-scrubbed."""
    scrubbed: EventDict = {}
    for key, value in event_dict.items():
        if key == "event":
            scrubbed[key] = scrub_text(value) if isinstance(value, str) else value
        elif is_sensitive_key(key):
            scrubbed[key] = REDACTED
        else:
            scrubbed[key] = scrub_value(value)
    return scrubbed


def _shared_processors() -> list[Processor]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="ts"),
        structlog.processors.format_exc_info,
        scrub_processor,
    ]


def configure_logging(*, level: str = "INFO", json: bool = True) -> None:
    """Configure structlog and route stdlib logging (uvicorn, sqlalchemy) through the same scrubber."""
    renderer: Processor = (
        structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer(colors=False)
    )
    shared = _shared_processors()

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # The request middleware writes its own access log with route templates (no raw paths).
    logging.getLogger("uvicorn.access").disabled = True
    # httpx logs full URLs at INFO, which would put users' search text in the logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers[:] = []
        logging.getLogger(name).propagate = True


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.stdlib.get_logger(name)
    return logger
