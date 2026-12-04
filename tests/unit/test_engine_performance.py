"""Latency of value() and holdout() on the default simulated market (425 bonds, 260 days)."""

from __future__ import annotations

import dataclasses
import statistics
import time
from pathlib import Path

import pytest

from ivengine import engine
from ivengine.config import EngineConfig, UncertaintyConfig
from ivengine.data import MarketData, load_market_data
from ivengine.sim import run_simulation

pytestmark = pytest.mark.slow  # integration: runs in the slow-tests CI job

COLD_LIMIT_S = 3.0
WARM_LIMIT_S = 0.200
WARM_INTERVALS_LIMIT_S = 0.300
HOLDOUT_LIMIT_S = 0.300
NO_INTERVALS = dataclasses.replace(
    EngineConfig(), uncertainty=dataclasses.replace(UncertaintyConfig(), enabled=False)
)


@pytest.fixture(scope="module")
def default_market_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("default_market")
    run_simulation(out, seed=20261206)
    return out


def _load(path: Path) -> MarketData:
    return load_market_data(path)[0]


def _last_day(md: MarketData):  # type: ignore[no-untyped-def]
    return sorted(md.trades["trade_date"].unique())[-1].date()


def _timed(fn) -> float:  # type: ignore[no-untyped-def]
    start = time.perf_counter()
    fn()
    return time.perf_counter() - start


def test_value_cold_and_warm_latency(default_market_dir: Path) -> None:
    """Point estimates without intervals: the Step 3 limits."""
    md = _load(default_market_dir)
    asof = _last_day(md)
    cold = _timed(lambda: engine.value(asof, md, NO_INTERVALS, method="hier"))
    warm = statistics.median(
        _timed(lambda: engine.value(asof, md, NO_INTERVALS, method="hier")) for _ in range(5)
    )
    print(f"\nvalue() without intervals: cold {cold:.3f} s, warm {warm * 1e3:.1f} ms")
    assert cold < COLD_LIMIT_S
    assert warm < WARM_LIMIT_S


def test_value_with_intervals_warm_latency(default_market_dir: Path) -> None:
    md = _load(default_market_dir)
    asof = _last_day(md)
    cold = _timed(lambda: engine.value(asof, md, method="hier"))
    warm = statistics.median(
        _timed(lambda: engine.value(asof, md, method="hier")) for _ in range(5)
    )
    print(f"\nvalue() with intervals: cold {cold:.3f} s (all hold-outs), warm {warm * 1e3:.1f} ms")
    assert warm < WARM_INTERVALS_LIMIT_S


def test_holdout_latency_per_day(default_market_dir: Path) -> None:
    md = _load(default_market_dir)
    days = [d.date() for d in sorted(md.trades["trade_date"].unique())][-10:]
    engine.value(days[-1], md, NO_INTERVALS, method="hier")  # warm the FitHistory
    times = [_timed(lambda d=d: engine.holdout(d, md, NO_INTERVALS, method="hier")) for d in days]
    med, worst = statistics.median(times) * 1e3, max(times) * 1e3
    print(f"\nholdout(): median {med:.1f} ms, max {worst:.1f} ms")
    assert statistics.median(times) < HOLDOUT_LIMIT_S
