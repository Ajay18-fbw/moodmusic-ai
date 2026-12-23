"""The Jamendo v3.0 `/tracks` request, shared by the catalogue and playback adapters.

The client ID is a query parameter in every request, so request URLs are never logged or put in
error messages.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import httpx
from pydantic import SecretStr

from moodmusic_api.providers.base import ProviderError

API_URL = "https://api.jamendo.com/v3.0/tracks/"
_CODE_SUCCESS = 0
_CODE_RATE_LIMITED = 6


class RetryableError(ProviderError):
    """A failure that may pass on its own."""


class JamendoApi:
    def __init__(self, client: httpx.AsyncClient, client_id: SecretStr) -> None:
        self._client = client
        self._client_id = client_id
        # httpx logs full request URLs at INFO, and ours carry the client ID.
        logging.getLogger("httpx").setLevel(logging.WARNING)

    async def get_tracks(
        self, params: Mapping[str, str | int], *, limits: httpx.Timeout
    ) -> list[Any]:
        """One request, no retries. Returns the raw records."""
        query = {
            **params,
            "client_id": self._client_id.get_secret_value(),
            "format": "json",
            "type": "single albumtrack",  # without this, Jamendo leaves out singles
        }
        try:
            response = await self._client.get(API_URL, params=query, timeout=limits)
        except httpx.HTTPError as error:
            # `from None`: the original error holds the request, and with it the client ID.
            raise RetryableError(f"Jamendo request failed: {type(error).__name__}") from None

        status = response.status_code
        if status == httpx.codes.TOO_MANY_REQUESTS or status >= 500:
            raise RetryableError(f"Jamendo answered HTTP {status}")
        if status != httpx.codes.OK:
            raise ProviderError(f"Jamendo answered HTTP {status}")
        try:
            payload = response.json()
            headers = payload["headers"]
            code = headers["code"]
            results = payload["results"] if code == _CODE_SUCCESS else []
        except (ValueError, KeyError, TypeError):
            raise ProviderError("Jamendo sent a response we could not read") from None
        if code == _CODE_RATE_LIMITED:
            raise RetryableError("Jamendo rate limit reached (code 6)")
        if code != _CODE_SUCCESS:
            message = str(headers.get("error_message") or "").replace(
                self._client_id.get_secret_value(), "[REDACTED]"
            )
            raise ProviderError(f"Jamendo error {code}: {message}")
        if not isinstance(results, list):
            raise ProviderError("Jamendo sent a response we could not read")
        return results
