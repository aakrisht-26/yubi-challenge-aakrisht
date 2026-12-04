"""Benchmarks: quick mode runtime, output record and environment."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pytest

from ivengine import cli
from ivengine.bench import environment
from ivengine.bench.runner import make_portfolio, scaling


@pytest.mark.slow
def test_bench_quick_runs_under_30_seconds_and_writes_bench_json(tmp_path: Path) -> None:
    start = time.perf_counter()
    assert cli.main(["bench", "--quick", "--out", str(tmp_path)]) == 0
    elapsed = time.perf_counter() - start
    assert elapsed < 30.0, f"bench --quick took {elapsed:.1f} s"
    record = json.loads((tmp_path / "bench.json").read_text(encoding="utf-8"))
    assert record["mode"] == "quick"
    bm = record["results"]["bondmath"]
    assert [r["n_bonds"] for r in bm] == [1_000, 10_000]
    for r in bm:
        for op in ("clean_price", "risk", "yield"):
            p = r["batch"][op]
            assert p["p50"] > 0 and p["p50"] <= p["p95"] <= p["p99"] <= p["max"]
    assert bm[0]["scalar"]["clean_price"]["speedup"] > 1.0
    eng = record["results"]["engine"][0]
    for key in ("value_cold", "value_warm", "value_incremental", "holdout_per_day"):
        assert eng[key]["p50"] > 0
    assert eng["value_warm"]["p50"] < eng["value_cold"]["p50"]
    assert set(record["environment"]) >= {"cpu_model", "logical_cores", "ram_gb", "os", "numpy"}


def test_environment_record_has_versions_and_cores() -> None:
    env = environment()
    assert env["logical_cores"] and env["logical_cores"] >= 1
    assert env["python"].startswith("3.12")
    assert isinstance(env["cpu_model"], str) and env["cpu_model"]
    assert env["ram_gb"] is None or env["ram_gb"] > 0


def test_portfolio_is_seeded_and_alive_at_settlement() -> None:
    a = make_portfolio(50, np.random.default_rng(1))
    b = make_portfolio(50, np.random.default_rng(1))
    assert a == b
    from ivengine.bench.runner import SETTLEMENT

    assert all(x.issue_date <= SETTLEMENT < x.maturity_date for x in a)


def test_scaling_exponent_recovers_a_known_power_law() -> None:
    rows = [
        {
            "live_bonds_valued": n,
            **{
                k: {"p50": 1e-3 * n**1.5}
                for k in (
                    "value_cold",
                    "value_cold_no_intervals",
                    "value_warm",
                    "value_incremental",
                    "holdout_per_day",
                )
            },
        }
        for n in (400, 2000, 10000)
    ]
    out = scaling(rows)
    assert abs(out["value_cold"]["exponent"] - 1.5) < 1e-9
