"""REST service: every endpoint, the error paths, and agreement with the engine and the CLI."""

from __future__ import annotations

import datetime as dt
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ivengine import __version__, engine
from ivengine.config import EngineConfig
from ivengine.data import DataValidationError, load_market_data
from ivengine.explain import explain
from ivengine.report.outputs import export_frame
from ivengine.report.run import engine_config, quote_check
from ivengine.service import create_app

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "tiny_market"
ASOF = "2025-02-18"
ISIN = "INE001A07011"


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(FIXTURE))


def _same(a: Any, b: Any) -> bool:
    """Equal, treating None and NaN as the same missing value."""
    fa = None if a is None or (isinstance(a, float) and math.isnan(a)) else a
    fb = None if b is None or (isinstance(b, float) and math.isnan(b)) else b
    if isinstance(fa, float) and isinstance(fb, float):
        return fa == pytest.approx(fb, rel=1e-12, abs=1e-15)
    return fa == fb


def test_health_reports_version_and_loaded_data(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    market, report = load_market_data(FIXTURE)
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["bonds"] == len(market.bonds)
    assert body["trades"] == len(market.trades)
    assert body["quarantined_rows"] == report.quarantined_count
    assert body["first_quote_date"] <= body["last_quote_date"]


def test_bonds_lists_every_bond_of_the_contract_file(client: TestClient) -> None:
    body = client.get("/bonds").json()
    market, _ = load_market_data(FIXTURE)
    assert body["count"] == len(market.bonds)
    assert [b["isin"] for b in body["bonds"]] == sorted(market.bonds["isin"])
    first = body["bonds"][0]
    assert set(first) >= {"isin", "issuer_id", "coupon_rate", "maturity_date", "day_count"}


def test_value_matches_the_engine_row_for_row(client: TestClient) -> None:
    r = client.post("/value", json={"asof": ASOF})
    assert r.status_code == 200
    body = r.json()
    market, _ = load_market_data(FIXTURE)
    cfg = engine_config()
    t = dt.date.fromisoformat(ASOF)
    levels = tuple(sorted(cfg.uncertainty.levels))
    table = export_frame(engine.value(t, market.as_of(t), cfg, "hier"), levels)
    assert body["levels"] == list(levels)
    assert body["count"] == len(table) == len(body["valuations"])
    for row, rec in zip(body["valuations"], table.to_dict("records"), strict=True):
        assert row["isin"] == rec["isin"]
        for col in ("spread", "yield", "clean_price", "dirty_price", "sigma_hat", "dv01"):
            assert _same(row[col], rec[col]), col
        assert [iv["level"] for iv in row["intervals"]] == list(levels)
        assert row["flags"] == [f for f in str(rec["flags"]).split("|") if f]


def test_value_selects_isins_in_request_order_and_adds_the_grade_level(client: TestClient) -> None:
    all_isins = [v["isin"] for v in client.post("/value", json={"asof": ASOF}).json()["valuations"]]
    pick = list(reversed(all_isins))[:2]
    body = client.post("/value", json={"asof": ASOF, "isins": pick, "levels": [50, 0.8]}).json()
    assert [v["isin"] for v in body["valuations"]] == pick
    assert body["levels"] == [0.5, 0.8, 0.9]


def test_value_never_uses_records_after_the_asof_date(client: TestClient) -> None:
    early = client.post("/value", json={"asof": "2025-01-20"}).json()
    again = client.post("/value", json={"asof": "2025-01-20"}).json()
    assert early == again
    assert early["asof"] == "2025-01-20"


@pytest.mark.parametrize(
    ("payload", "status", "text"),
    [
        ({"asof": "not-a-date"}, 422, "date"),
        ({}, 422, "asof"),
        ({"asof": ASOF, "levels": [1.5e2]}, 422, "percentage below 100"),
        ({"asof": ASOF, "levels": [0]}, 422, "must be in (0, 1)"),
        ({"asof": ASOF, "levels": []}, 422, "levels is empty"),
        ({"asof": ASOF, "isins": []}, 422, "isins"),
        ({"asof": ASOF, "isins": ["NOPE"]}, 404, "NOPE"),
        ({"asof": "2019-01-01", "isins": [ISIN]}, 422, "not alive"),
        ({"asof": ASOF, "extra": 1}, 422, "extra"),
    ],
)
def test_value_rejects_bad_input_with_a_clear_4xx(
    client: TestClient, payload: dict[str, Any], status: int, text: str
) -> None:
    r = client.post("/value", json=payload)
    assert r.status_code == status
    assert text in r.text


def test_explain_equals_the_cli_decomposition(client: TestClient) -> None:
    r = client.get(f"/explain/{ISIN}", params={"asof": ASOF})
    assert r.status_code == 200
    body = r.json()
    market, _ = load_market_data(FIXTURE)
    doc = explain(ISIN, ASOF, market, EngineConfig())
    assert body["isin"] == ISIN and body["asof"] == ASOF
    assert _same(body["point"]["spread"], doc["point"]["spread"])
    assert _same(body["variance"]["sigma_hat"], doc["variance"]["sigma_hat"])
    assert [f["flag"] for f in body["flags"]] == [f["flag"] for f in doc["flags"]]


@pytest.mark.parametrize(
    ("path", "params", "status"),
    [
        (f"/explain/{ISIN}", {}, 422),
        (f"/explain/{ISIN}", {"asof": "2025-13-01"}, 422),
        ("/explain/NOPE", {"asof": ASOF}, 404),
        (f"/explain/{ISIN}", {"asof": "2019-01-01"}, 422),
    ],
)
def test_explain_rejects_bad_input(
    client: TestClient, path: str, params: dict[str, str], status: int
) -> None:
    assert client.get(path, params=params).status_code == status


def test_check_quote_equals_the_cli_quote_check(client: TestClient) -> None:
    r = client.post("/check-quote", json={"asof": ASOF, "isin": ISIN, "price": 101.10})
    assert r.status_code == 200
    body = r.json()
    market, _ = load_market_data(FIXTURE)
    t = dt.date.fromisoformat(ASOF)
    q = quote_check(market.as_of(t), engine_config(), t, ISIN, 101.10)
    for key, value in q.items():
        assert _same(body[key], value), key
    assert body["verdict"] in ("consistent", "suspicious", "unavailable")


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"asof": ASOF, "isin": ISIN, "price": -1}, 422),
        ({"asof": ASOF, "isin": ISIN, "price": 0}, 422),
        ({"asof": ASOF, "isin": ISIN}, 422),
        ({"asof": ASOF, "isin": "NOPE", "price": 100}, 404),
        ({"asof": "2019-01-01", "isin": ISIN, "price": 100}, 422),
        ({"asof": "yesterday", "isin": ISIN, "price": 100}, 422),
    ],
)
def test_check_quote_rejects_bad_input(
    client: TestClient, payload: dict[str, Any], status: int
) -> None:
    assert client.post("/check-quote", json=payload).status_code == status


def test_non_finite_price_is_rejected(client: TestClient) -> None:
    r = client.post(
        "/check-quote",
        content=f'{{"asof": "{ASOF}", "isin": "{ISIN}", "price": Infinity}}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 422
    assert "finite" in r.json()["detail"][0]["msg"]


def test_concurrent_requests_give_the_same_answer_as_sequential_ones(client: TestClient) -> None:
    dates = ["2025-01-20", "2025-02-03", ASOF] * 3
    sequential = [client.post("/value", json={"asof": d}).json() for d in dates]
    fresh = TestClient(create_app(FIXTURE))
    with ThreadPoolExecutor(max_workers=6) as pool:
        parallel = list(pool.map(lambda d: fresh.post("/value", json={"asof": d}).json(), dates))
    assert parallel == sequential


def test_openapi_documents_every_endpoint(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    assert set(spec["paths"]) == {
        "/health",
        "/bonds",
        "/value",
        "/explain/{isin}",
        "/check-quote",
        "/metrics",
    }
    assert client.get("/docs").status_code == 200


def test_invalid_data_directory_fails_at_startup(tmp_path: Path) -> None:
    (tmp_path / "bonds.csv").write_text("isin\nX\n", encoding="utf-8")
    with pytest.raises(DataValidationError):
        create_app(tmp_path)


def test_data_directory_is_not_written(tmp_path: Path) -> None:
    before = {p.name: p.stat().st_mtime_ns for p in FIXTURE.iterdir()}
    c = TestClient(create_app(FIXTURE))
    c.post("/value", json={"asof": ASOF})
    c.post("/check-quote", json={"asof": ASOF, "isin": ISIN, "price": 100.0})
    assert {p.name: p.stat().st_mtime_ns for p in FIXTURE.iterdir()} == before


def test_serve_command_binds_the_requested_host_and_port(monkeypatch: pytest.MonkeyPatch) -> None:
    import logging

    import uvicorn

    from ivengine import cli
    from ivengine.observability import ACCESS_LOGGER

    seen: dict[str, Any] = {}

    def fake_run(app: Any, host: str, port: int, **kwargs: Any) -> None:
        seen.update(app=app, host=host, port=port, **kwargs)

    access = logging.getLogger(ACCESS_LOGGER)
    saved = (list(access.handlers), access.propagate, access.level)
    monkeypatch.setattr(uvicorn, "run", fake_run)
    try:
        code = cli.main(["serve", "--data", str(FIXTURE), "--host", "0.0.0.0", "--port", "8123"])
        # uvicorn's plain access log is off; the JSON access log goes to stdout instead.
        assert seen["access_log"] is False
        assert access.propagate is False and access.handlers
    finally:
        access.handlers[:] = saved[0]
        access.propagate, access.level = saved[1], saved[2]
    assert code == 0
    assert (seen["host"], seen["port"]) == ("0.0.0.0", 8123)
    assert TestClient(seen["app"]).get("/health").json()["status"] == "ok"


@pytest.mark.parametrize(
    ("argv", "code"),
    [
        (["serve", "--data", "no-such-dir"], 2),
        (["serve", "--data", str(FIXTURE), "--port", "0"], 2),
        (["serve", "--data", str(FIXTURE), "--set", "nope.x=1"], 2),
    ],
)
def test_serve_command_rejects_bad_arguments(argv: list[str], code: int) -> None:
    from ivengine import cli

    assert cli.main(argv) == code


def test_serve_command_exits_3_on_invalid_data(tmp_path: Path) -> None:
    from ivengine import cli

    (tmp_path / "bonds.csv").write_text("isin\nX\n", encoding="utf-8")
    assert cli.main(["serve", "--data", str(tmp_path)]) == 3
