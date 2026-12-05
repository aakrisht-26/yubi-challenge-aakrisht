"""REST service observability: X-Request-ID on every response, one JSON access line per request,
and Prometheus metrics whose counts and histograms agree with the requests served."""

from __future__ import annotations

import io
import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ivengine import __version__
from ivengine.observability import (
    ACCESS_LOGGER,
    BUCKETS,
    UNMATCHED,
    Metrics,
    configure_access_log,
    escape_label,
    request_id,
)
from ivengine.service import create_app

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "tiny_market"
ASOF = "2025-02-18"
ISIN = "INE001A07011"
HEX32 = re.compile(r"[0-9a-f]{32}")
SAMPLE_LINE = re.compile(
    r'^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)(?P<labels>\{(?:[a-zA-Z_][a-zA-Z0-9_]*="(?:[^"\\\n]|\\.)*",?)*\})?'
    r" (?P<value>[-+]?(?:[0-9.]+(?:e[-+]?[0-9]+)?|Inf|NaN))$"
)


class Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[dict[str, object]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(json.loads(record.getMessage()))


@pytest.fixture
def access() -> Iterator[Records]:
    logger = logging.getLogger(ACCESS_LOGGER)
    handler = Records()
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


@pytest.fixture(scope="module")
def app():  # type: ignore[no-untyped-def]
    application = create_app(FIXTURE)

    @application.get("/_boom", include_in_schema=False)
    def boom() -> None:
        raise RuntimeError("deliberate failure for the test")

    return application


@pytest.fixture
def client(app) -> TestClient:  # type: ignore[no-untyped-def]
    return TestClient(app)


def parse(text: str) -> dict[str, float]:
    """Samples of a text-format exposition keyed by ``name{labels}``; every line must be a
    comment or a valid sample."""
    out: dict[str, float] = {}
    for line in text.splitlines():
        if line.startswith("# HELP ") or line.startswith("# TYPE "):
            continue
        m = SAMPLE_LINE.match(line)
        assert m is not None, line
        out[m.group("name") + (m.group("labels") or "")] = float(m.group("value"))
    return out


# --- request id ----------------------------------------------------------------------------------


def test_every_response_gets_a_generated_request_id_errors_included(client: TestClient) -> None:
    responses = [
        client.get("/health"),
        client.get("/explain/NOPE", params={"asof": ASOF}),  # 404
        client.post("/value", json={"asof": "not-a-date"}),  # 422
        client.get("/no-such-path"),  # 404 from the router
        client.get("/metrics"),
        client.get("/_boom"),  # 500
    ]
    assert [r.status_code for r in responses] == [200, 404, 422, 404, 200, 500]
    ids = [r.headers["x-request-id"] for r in responses]
    assert all(HEX32.fullmatch(i) for i in ids)
    assert len(set(ids)) == len(ids)


def test_a_valid_incoming_request_id_is_echoed(client: TestClient) -> None:
    rid = "trace-2026.12.06:abc_DEF-123"
    r = client.post(
        "/check-quote",
        json={"asof": ASOF, "isin": ISIN, "price": 100.0},
        headers={"X-Request-ID": rid},
    )
    assert r.status_code == 200
    assert r.headers["x-request-id"] == rid
    assert r.headers.get_list("x-request-id") == [rid]


@pytest.mark.parametrize(
    "bad",
    ["", "x" * 129, "has space", "semi;colon", "new\\nline", 'quote"d', "ünïcode"],
)
def test_an_unsafe_incoming_request_id_is_replaced(bad: str) -> None:
    assert HEX32.fullmatch(request_id(bad))
    assert request_id("ok-ID_1.2:3") == "ok-ID_1.2:3"
    assert request_id(None) != request_id(None)


def test_unsafe_request_id_header_is_not_echoed_by_the_service(client: TestClient) -> None:
    r = client.get("/health", headers={"X-Request-ID": "a" * 200})
    assert HEX32.fullmatch(r.headers["x-request-id"])


def test_unhandled_exception_is_a_json_500_with_the_request_id(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR, logger="ivengine.service"):
        r = client.get("/_boom", headers={"X-Request-ID": "boom-1"})
    assert r.status_code == 500
    assert r.json() == {"detail": "internal server error", "request_id": "boom-1"}
    assert r.headers["x-request-id"] == "boom-1"
    assert any("boom-1" in rec.getMessage() and rec.exc_info for rec in caplog.records)


# --- access log ----------------------------------------------------------------------------------


def test_each_request_is_logged_as_one_json_line_with_the_required_fields(
    client: TestClient, access: Records
) -> None:
    r1 = client.get("/health")
    r2 = client.get(f"/explain/{ISIN}", params={"asof": ASOF})
    r3 = client.get("/explain/NOPE", params={"asof": ASOF})
    assert len(access.lines) == 3
    for line, r in zip(access.lines, (r1, r2, r3), strict=True):
        assert set(line) == {
            "ts",
            "request_id",
            "method",
            "path",
            "endpoint",
            "status",
            "latency_ms",
        }
        assert line["request_id"] == r.headers["x-request-id"]
        assert line["method"] == "GET"
        assert line["status"] == r.status_code
        assert isinstance(line["latency_ms"], float) and line["latency_ms"] >= 0
        assert str(line["ts"]).endswith("+00:00")
    assert [x["path"] for x in access.lines] == ["/health", f"/explain/{ISIN}", "/explain/NOPE"]
    # The query string is not logged, and the endpoint is the route template.
    assert all("?" not in str(x["path"]) for x in access.lines)
    assert access.lines[1]["endpoint"] == access.lines[2]["endpoint"] == "/explain/{isin}"


def test_failed_request_is_logged_with_status_500(client: TestClient, access: Records) -> None:
    client.get("/_boom")
    assert access.lines[-1]["status"] == 500
    assert access.lines[-1]["endpoint"] == "/_boom"


def test_configure_access_log_writes_bare_json_lines_once(app) -> None:  # type: ignore[no-untyped-def]
    logger = logging.getLogger(ACCESS_LOGGER)
    saved = (list(logger.handlers), logger.propagate, logger.level)
    stream = io.StringIO()
    try:
        configure_access_log(stream)
        configure_access_log(stream)  # idempotent: still one handler
        TestClient(app).get("/health", headers={"X-Request-ID": "line-1"})
    finally:
        logger.handlers[:] = saved[0]
        logger.propagate, logger.level = saved[1], saved[2]
    lines = stream.getvalue().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["request_id"] == "line-1"


# --- metrics -------------------------------------------------------------------------------------


def test_metrics_endpoint_serves_the_prometheus_text_format(client: TestClient) -> None:
    r = client.get("/metrics")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
    samples = parse(r.text)
    assert samples[f'ive_build_info{{version="{__version__}"}}'] == 1
    assert "# TYPE ive_http_requests_total counter" in r.text
    assert "# TYPE ive_http_request_duration_seconds histogram" in r.text


def test_request_counts_and_histograms_agree_with_the_requests_served() -> None:
    c = TestClient(create_app(FIXTURE))  # fresh metrics
    for _ in range(3):
        c.get("/health")
    c.get(f"/explain/{ISIN}", params={"asof": ASOF})
    c.get("/explain/NOPE", params={"asof": ASOF})
    c.post("/value", json={"asof": ASOF})
    c.post("/value", json={"asof": "bad"})
    c.get("/nowhere/at/all")
    c.post("/health")  # method not allowed: still the /health route
    s = parse(c.get("/metrics").text)

    def count(method: str, endpoint: str, status: int) -> float:
        key = (
            f'ive_http_requests_total{{method="{method}",endpoint="{endpoint}",status="{status}"}}'
        )
        return s.get(key, 0.0)

    assert count("GET", "/health", 200) == 3
    assert count("GET", "/explain/{isin}", 200) == 1
    assert count("GET", "/explain/{isin}", 404) == 1
    assert count("POST", "/value", 200) == 1
    assert count("POST", "/value", 422) == 1
    assert count("GET", UNMATCHED, 404) == 1
    assert count("POST", "/health", 405) == 1
    # The /metrics request itself is counted after this scrape is rendered.
    assert count("GET", "/metrics", 200) == 0
    assert not any(k.startswith("ive_http_requests_total") and "nowhere" in k for k in s)

    for method, endpoint, n in (
        ("GET", "/health", 3),
        ("GET", "/explain/{isin}", 2),
        ("POST", "/value", 2),
    ):
        lab = f'method="{method}",endpoint="{endpoint}"'
        buckets = [
            s[f'ive_http_request_duration_seconds_bucket{{{lab},le="{b!r}"}}'] for b in BUCKETS
        ]
        inf = s[f'ive_http_request_duration_seconds_bucket{{{lab},le="+Inf"}}']
        assert buckets == sorted(buckets)  # cumulative
        assert buckets[-1] <= inf == s[f"ive_http_request_duration_seconds_count{{{lab}}}"] == n
        assert s[f"ive_http_request_duration_seconds_sum{{{lab}}}"] > 0

    s2 = parse(c.get("/metrics").text)
    assert s2['ive_http_requests_total{method="GET",endpoint="/metrics",status="200"}'] == 1


def test_histogram_places_each_observation_in_the_first_bucket_that_holds_it() -> None:
    m = Metrics(buckets=(0.1, 1.0))
    for seconds in (0.0, 0.1, 0.5, 1.0, 7.0):
        m.observe("GET", "/x", 200, seconds)
    s = parse(m.render())
    lab = 'method="GET",endpoint="/x"'
    assert s[f'ive_http_request_duration_seconds_bucket{{{lab},le="0.1"}}'] == 2
    assert s[f'ive_http_request_duration_seconds_bucket{{{lab},le="1.0"}}'] == 4
    assert s[f'ive_http_request_duration_seconds_bucket{{{lab},le="+Inf"}}'] == 5
    assert s[f"ive_http_request_duration_seconds_sum{{{lab}}}"] == pytest.approx(8.6)
    assert s[f'ive_http_requests_total{{{lab},status="200"}}'] == 5


def test_metrics_reject_empty_or_non_positive_buckets() -> None:
    for bad in ((), (0.0, 1.0), (-1.0,)):
        with pytest.raises(ValueError):
            Metrics(buckets=bad)


def test_label_values_are_escaped_so_the_exposition_stays_parseable() -> None:
    assert escape_label('a"b\\c\nd') == 'a\\"b\\\\c\\nd'
    m = Metrics()
    m.observe("GET", 'we"ird\\path\n', 200, 0.01)
    parse(m.render())  # every line still parses


def test_unknown_http_methods_are_counted_as_other(client: TestClient) -> None:
    c = TestClient(create_app(FIXTURE))
    c.request("PROPFIND", "/health")
    s = parse(c.get("/metrics").text)
    assert s['ive_http_requests_total{method="OTHER",endpoint="/health",status="405"}'] == 1
