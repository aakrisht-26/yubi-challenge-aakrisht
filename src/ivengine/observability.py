"""Request IDs, JSON access logs and Prometheus metrics for the REST service (no new dependencies).

``Observability`` is a plain ASGI middleware around the FastAPI application:

- **Request ID.** An incoming ``X-Request-ID`` of 1 to 128 characters from ``[A-Za-z0-9._:-]`` is
  kept; any other value, or none, is replaced by a new UUID4 in hex. The ID is set on every
  response, errors included, and stored as ``request.state.request_id``.
- **Access log.** One JSON object per request on the ``ivengine.access`` logger: ``ts`` (UTC,
  ISO 8601), ``request_id``, ``method``, ``path`` (without the query string), ``endpoint`` (the
  route template), ``status`` and ``latency_ms`` (from the first byte of the request to the end of
  the response).
- **Metrics.** ``Metrics.render()`` writes the Prometheus text exposition format 0.0.4: a counter
  ``ive_http_requests_total{method, endpoint, status}`` and a histogram
  ``ive_http_request_duration_seconds{method, endpoint}`` with cumulative ``le`` buckets, ``_sum``
  and ``_count``. ``endpoint`` is the route template (``/explain/{isin}``), ``unmatched`` for a
  path no route serves, and ``method`` is one of the standard HTTP methods or ``OTHER``, so the
  number of series stays bounded whatever clients send.

An exception that escapes the application becomes a JSON 500 response with the request ID, is
logged on ``ivengine.service`` with its traceback, and is counted like any other response.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from typing import Any

from starlette.routing import BaseRoute, Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"
ACCESS_LOGGER = "ivengine.access"
ERROR_LOGGER = "ivengine.service"
UNMATCHED = "unmatched"
METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
"""Upper bounds in seconds: a warm ``/value`` on a few hundred bonds takes tens of milliseconds, a
cold one a few seconds."""
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

_VALID_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")


def request_id(incoming: str | None) -> str:
    """The client's ID when it is safe to echo into headers and logs, otherwise a new one."""
    if incoming is not None and _VALID_ID.fullmatch(incoming):
        return incoming
    return uuid.uuid4().hex


def escape_label(value: str) -> str:
    """A label value for the text format: backslash, double quote and newline escaped."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(**kv: str) -> str:
    return "{" + ",".join(f'{k}="{escape_label(v)}"' for k, v in kv.items()) + "}"


def _num(x: float) -> str:
    return "+Inf" if x == float("inf") else repr(float(x))


class Metrics:
    """Request counts and a latency histogram per (method, endpoint); safe across threads."""

    def __init__(self, buckets: Iterable[float] = BUCKETS) -> None:
        self.buckets = tuple(sorted(float(b) for b in buckets))
        if not self.buckets or any(b <= 0 for b in self.buckets):
            raise ValueError("histogram buckets must be positive")
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, str], int] = {}
        # per (method, endpoint): counts per bucket (not cumulative) plus one overflow slot
        self._hist: dict[tuple[str, str], list[int]] = {}
        self._sum: dict[tuple[str, str], float] = {}

    def observe(self, method: str, endpoint: str, status: int, seconds: float) -> None:
        key = (method, endpoint)
        slot = next((i for i, b in enumerate(self.buckets) if seconds <= b), len(self.buckets))
        with self._lock:
            ck = (method, endpoint, str(status))
            self._requests[ck] = self._requests.get(ck, 0) + 1
            counts = self._hist.setdefault(key, [0] * (len(self.buckets) + 1))
            counts[slot] += 1
            self._sum[key] = self._sum.get(key, 0.0) + seconds

    def render(self, version: str | None = None) -> str:
        with self._lock:
            requests = dict(self._requests)
            hist = {k: list(v) for k, v in self._hist.items()}
            sums = dict(self._sum)
        out = []
        if version is not None:
            out += [
                "# HELP ive_build_info Version of the running service.",
                "# TYPE ive_build_info gauge",
                f"ive_build_info{_labels(version=version)} 1",
            ]
        out += [
            "# HELP ive_http_requests_total HTTP requests served, by method, endpoint and status.",
            "# TYPE ive_http_requests_total counter",
        ]
        for (m, e, s), n in sorted(requests.items()):
            out.append(f"ive_http_requests_total{_labels(method=m, endpoint=e, status=s)} {n}")
        out += [
            "# HELP ive_http_request_duration_seconds Request latency, by method and endpoint.",
            "# TYPE ive_http_request_duration_seconds histogram",
        ]
        for (m, e), counts in sorted(hist.items()):
            running = 0
            for b, c in zip((*self.buckets, float("inf")), counts, strict=True):
                running += c
                lab = _labels(method=m, endpoint=e, le=_num(b))
                out.append(f"ive_http_request_duration_seconds_bucket{lab} {running}")
            lab = _labels(method=m, endpoint=e)
            out.append(f"ive_http_request_duration_seconds_sum{lab} {_num(sums[(m, e)])}")
            out.append(f"ive_http_request_duration_seconds_count{lab} {running}")
        return "\n".join(out) + "\n"


def route_template(routes: Iterable[BaseRoute], scope: Scope) -> str:
    """The path template of the route that serves ``scope`` (a method mismatch still names the
    route), or ``unmatched``."""
    partial = None
    for route in routes:
        match, _ = route.matches(scope)
        path = getattr(route, "path", None)
        if match == Match.FULL and path is not None:
            return str(path)
        if match == Match.PARTIAL and partial is None and path is not None:
            partial = str(path)
    return partial or UNMATCHED


def configure_access_log(stream: Any = None) -> logging.Logger:
    """Send the access log to ``stream`` (default stdout) as bare JSON lines. Idempotent."""
    logger = logging.getLogger(ACCESS_LOGGER)
    if not any(getattr(h, "_ive_access", False) for h in logger.handlers):
        handler = logging.StreamHandler(stream or sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler._ive_access = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


class Observability:
    """ASGI middleware: request ID header, access log line and metrics for every HTTP request."""

    def __init__(
        self,
        app: ASGIApp,
        metrics: Metrics,
        routes: Callable[[], Iterable[BaseRoute]],
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.app = app
        self.metrics = metrics
        self.routes = routes
        self.clock = clock
        self.access = logging.getLogger(ACCESS_LOGGER)
        self.errors = logging.getLogger(ERROR_LOGGER)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = self.clock()
        incoming = None
        for k, v in scope.get("headers", []):
            if k.lower() == b"x-request-id":
                incoming = v.decode("latin-1")
                break
        rid = request_id(incoming)
        scope.setdefault("state", {})["request_id"] = rid
        header = (b"x-request-id", rid.encode("ascii"))
        status = 500
        started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = int(message["status"])
                kept = [(k, v) for k, v in message.get("headers", []) if k.lower() != header[0]]
                message = {**message, "headers": [*kept, header]}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            status = 500
            self.errors.exception(
                json.dumps({"event": "unhandled_exception", "request_id": rid}, sort_keys=True)
            )
            if started:
                raise
            body = json.dumps({"detail": "internal server error", "request_id": rid}).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        header,
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
        finally:
            seconds = max(self.clock() - start, 0.0)
            method = str(scope.get("method", "")).upper()
            method = method if method in METHODS else "OTHER"
            endpoint = route_template(self.routes(), scope)
            self.metrics.observe(method, endpoint, status, seconds)
            self.access.info(
                json.dumps(
                    {
                        "ts": dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds"),
                        "request_id": rid,
                        "method": method,
                        "path": str(scope.get("path", "")),
                        "endpoint": endpoint,
                        "status": status,
                        "latency_ms": round(1000.0 * seconds, 3),
                    },
                    separators=(",", ":"),
                )
            )
