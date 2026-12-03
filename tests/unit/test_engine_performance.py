"""Latency of value() and holdout() on the default simulated market (425 bonds, 260 days)."""

from __future__ import annotations

import statistics
import time
from pathlib import Path

import pytest

from ivengine import engine
from ivengine.data import MarketData, load_market_data
from ivengine.sim import run_simulation

COLD_LIMIT_S = 3.0
WARM_LIMIT_S = 0.200
HOLDOUT_LIMIT_S = 0.300


@pytest.fixture(scope="module")
def default_market_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("default_market")
    run_simulation(out, seed=20261206)
    return out


def _load(path: Path) -> MarketData:
    return load_market_data(path)[0]


def test_value_cold_and_warm_latency(default_market_dir: Path) -> None:
    md = _load(default_market_dir)
    days = sorted(md.trades["trade_date"].unique())
    asof = days[-1].date()
    start = time.perf_counter()
    engine.value(asof, md, method="hier")
    cold = time.perf_counter() - start
    warm = []
    for _ in range(5):
        start = time.perf_counter()
        engine.value(asof, md, method="hier")
        warm.append(time.perf_counter() - start)
    print(f"\nvalue(): cold {cold:.3f} s, warm median {statistics.median(warm) * 1e3:.1f} ms")
    assert cold < COLD_LIMIT_S
    assert statistics.median(warm) < WARM_LIMIT_S


def test_holdout_latency_per_day(default_market_dir: Path) -> None:
    md = _load(default_market_dir)
    days = [d.date() for d in sorted(md.trades["trade_date"].unique())][-10:]
    engine.value(days[-1], md, method="hier")  # warm the FitHistory
    times = []
    for d in days:
        start = time.perf_counter()
        engine.holdout(d, md, method="hier")
        times.append(time.perf_counter() - start)
    med, worst = statistics.median(times) * 1e3, max(times) * 1e3
    print(f"\nholdout(): median {med:.1f} ms, max {worst:.1f} ms")
    assert statistics.median(times) < HOLDOUT_LIMIT_S
