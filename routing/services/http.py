"""Tiny HTTP helper so tests can patch one outbound request function."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import certifi
from django.conf import settings


class ExternalServiceError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": settings.HTTP_USER_AGENT,
            "Accept": "application/json",
        },
    )
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    try:
        with urllib.request.urlopen(
            request,
            timeout=settings.HTTP_TIMEOUT_SECONDS,
            context=ssl_context,
        ) as response:
            payload = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise ExternalServiceError(
            f"External request failed with HTTP {exc.code}.",
            status_code=502,
        ) from exc
    except urllib.error.URLError as exc:
        raise ExternalServiceError("External mapping service is unavailable.") from exc
    try:
        return json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ExternalServiceError("External mapping service returned invalid JSON.") from exc
