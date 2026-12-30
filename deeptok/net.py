"""HTTP with a time limit and careful retries. Standard library only."""
from __future__ import annotations

import http.client
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from . import DeeptokError
from .env import redact


class SpeechError(DeeptokError):
    """A speech service failed. status is the HTTP status, if there was one."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(redact(message))
        self.status = status


class AccessDenied(SpeechError):
    """401 or 403: the key is wrong or lacks a permission."""


@dataclass
class Request:
    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes | None = None
    timeout: float = 120.0

    def json(self) -> dict:
        return json.loads(self.body or b"{}")


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self):
        try:
            return json.loads(self.body)
        except ValueError as e:
            raise SpeechError(f"The answer is not JSON: {self.body[:200]!r}", self.status) from e


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the key to another host. It is reported as an error instead."""

    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _urllib_transport(request: Request) -> Response:
    req = urllib.request.Request(request.url, data=request.body, headers=request.headers,
                                 method=request.method)
    try:
        with _OPENER.open(req, timeout=request.timeout) as r:
            return Response(r.status, dict(r.headers.items()), r.read())
    except urllib.error.HTTPError as e:
        return Response(e.code, dict(e.headers.items()) if e.headers else {}, e.read() or b"")


# The tests replace both, so that no test touches the network or waits.
TRANSPORT: Callable[[Request], Response] = _urllib_transport
SLEEP: Callable[[float], None] = time.sleep


def _delay(attempt: int, retry_after: str | None) -> float:
    """1, 2, 4 ... seconds plus a random part. A Retry-After header wins (at most 60 s)."""
    if retry_after:
        try:
            return min(max(float(retry_after), 0.0), 60.0)
        except ValueError:
            pass                                       # date form: use our own delay
    return min(2.0 ** attempt, 20.0) + random.uniform(0, 0.5)


def _header(headers: dict[str, str], name: str) -> str | None:
    return next((v for k, v in headers.items() if k.lower() == name.lower()), None)


def send(request: Request, retries: int = 3) -> Response:
    """Sends a request and retries on 429, 5xx and network errors.

    Other errors (400, 401, 422 ...) are not retried: the same request would fail again.

    There are two kinds of network errors:
    - BEFORE sending (DNS, connection refused): urllib raises URLError. The service saw nothing and
      charged nothing, so every retry is free.
    - AFTER sending (read timeout, connection dropped): for a POST the service may already have
      produced and charged the audio. Then there is only ONE more try. A GET costs nothing.
    """
    host = urllib.parse.urlsplit(request.url).hostname or request.url
    allowed_after_sending = retries if request.method == "GET" else 1
    after_sending = 0
    for attempt in range(retries + 1):
        last = attempt == retries
        error: Exception | None = None
        try:
            response = TRANSPORT(request)
        except urllib.error.URLError as e:
            error = e
        except (TimeoutError, OSError, http.client.HTTPException) as e:
            error = e
            after_sending += 1
        if error is not None:
            if last or after_sending > allowed_after_sending:
                reason = getattr(error, "reason", None) or repr(error)
                raise SpeechError(f"Network error at {host} after {attempt + 1} attempts: {reason}") from error
            SLEEP(_delay(attempt, None))
            continue
        if (response.status == 429 or response.status >= 500) and not last:
            SLEEP(_delay(attempt, _header(response.headers, "Retry-After")))
            continue
        return response
    raise AssertionError("unreachable")


def check(response: Response, provider: str, key_variable: str) -> Response:
    if 200 <= response.status < 300:
        return response
    excerpt = response.body[:300].decode("utf-8", "replace")
    if response.status in (401, 403):
        raise AccessDenied(f"{provider}: HTTP {response.status}. Check the key in {key_variable} and "
                           f"its permissions. Answer: {excerpt}", response.status)
    raise SpeechError(f"{provider}: HTTP {response.status}: {excerpt}", response.status)


def json_request(method: str, url: str, headers: dict[str, str], data: dict | None,
                 timeout: float = 120.0) -> Request:
    body = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
    head = {"Accept": "application/json", **headers}
    if body is not None:
        head["Content-Type"] = "application/json"
    return Request(method, url, head, body, timeout)
