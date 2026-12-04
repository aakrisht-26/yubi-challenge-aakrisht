"""Latency and throughput benchmarks.

- bondmath: batch clean price, analytic risk and yield solving at 1k, 10k (and 100k in full mode)
  bonds, plus the speedup of the batch path over a scalar Python loop on the same bonds.
- engine: cold, warm and incremental ``value()`` and ``holdout()`` per day on simulated markets of
  about 425, 2,000 and 10,000 bonds (quick mode: 425 only), with a fitted scaling exponent
  b in time ~ n^b.
- backtest (full mode): wall time of one full walk-forward task per scenario.

Timing definitions:
- cold: first ``value()`` on a freshly loaded MarketData; it fits every past day and computes every
  past hold-out needed by the calibration (ACI and the stress factor run from the first day).
- warm: ``value()`` again on the same date (every fit and calibration cached).
- incremental: the daily cycle after a cold start, ``value(t)`` then ``holdout(t)`` for the next
  business days; each ``value(t)`` fits only day t and adds one day of hold-outs.
Percentiles are over repeated runs; with few samples p95 and p99 approach the maximum.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from ivengine import engine
from ivengine.atomic import write_json
from ivengine.backtest.walkforward import business_dates
from ivengine.bench.environment import environment
from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
    FlowMatrix,
    batch_clean_price,
    batch_risk,
    batch_yield,
    clean_price,
    risk_measures,
    settled_flows,
    yield_from_clean_price,
)
from ivengine.config import EngineConfig, UncertaintyConfig
from ivengine.data import load_market_data
from ivengine.sim import SimConfig, run_simulation

BENCH_SEED = 20261206
SETTLEMENT = dt.date(2026, 6, 15)
BASE_ISSUERS = 120
BASE_BONDS = 425
ENGINE_HORIZON_DAYS = 120
"""Business days simulated for the engine benchmarks (bounds the cold-start cost at 10k bonds)."""

Progress = Callable[[str], None]


def _percentiles(samples: list[float]) -> dict[str, float]:
    x = np.asarray(samples, dtype=np.float64)
    return {
        "n": len(x),
        "p50": float(np.percentile(x, 50)),
        "p95": float(np.percentile(x, 95)),
        "p99": float(np.percentile(x, 99)),
        "min": float(x.min()),
        "max": float(x.max()),
    }


def _timed(fn: Callable[[], object], repeats: int) -> list[float]:
    out = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        out.append(time.perf_counter() - t0)
    return out


def make_portfolio(n: int, rng: np.random.Generator) -> list[FixedRateBond]:
    """Seeded synthetic bonds alive at SETTLEMENT (mixed conventions, 3 months to 30 years)."""
    freqs = rng.choice([1, 2, 4, 12], size=n, p=[0.6, 0.3, 0.07, 0.03])
    dcs = rng.choice(len(DayCount), size=n)
    age = rng.integers(0, 8 * 365, size=n)
    remaining = rng.integers(92, 30 * 365, size=n)
    coupon = np.round(rng.uniform(0.05, 0.10, size=n) / 0.0005) * 0.0005
    day_counts = list(DayCount)
    return [
        FixedRateBond(
            coupon_rate=float(coupon[i]),
            freq=int(freqs[i]),
            day_count=day_counts[int(dcs[i])],
            issue_date=SETTLEMENT - dt.timedelta(days=int(age[i])),
            maturity_date=SETTLEMENT + dt.timedelta(days=int(remaining[i])),
        )
        for i in range(n)
    ]


def bench_bondmath(n: int, repeats: int, scalar_n: int, rng: np.random.Generator) -> dict[str, Any]:
    """Batch throughput at n bonds; scalar loop on the first ``scalar_n`` for the speedup."""
    bonds = make_portfolio(n, rng)
    t0 = time.perf_counter()
    flows = [settled_flows(b, SETTLEMENT) for b in bonds]
    fm = FlowMatrix.from_flows(flows)
    build = time.perf_counter() - t0
    y = rng.uniform(0.05, 0.12, size=n)
    prices = batch_clean_price(fm, y)
    ops = {
        "clean_price": lambda: batch_clean_price(fm, y),
        "risk": lambda: batch_risk(fm, y),
        "yield": lambda: batch_yield(fm, prices, clean=True),
    }
    out: dict[str, Any] = {"n_bonds": n, "flow_build_seconds": build, "batch": {}, "scalar": {}}
    for name, fn in ops.items():
        p = _percentiles(_timed(fn, repeats))
        p["bonds_per_second"] = n / p["p50"]
        out["batch"][name] = p
    if scalar_n:
        sb, sy, sp = bonds[:scalar_n], y[:scalar_n], prices[:scalar_n]
        sfm = FlowMatrix.from_flows(flows[:scalar_n])
        scalar_ops = {
            "clean_price": (
                lambda: [clean_price(b, SETTLEMENT, float(v)) for b, v in zip(sb, sy, strict=True)],
                lambda: batch_clean_price(sfm, sy),
            ),
            "risk": (
                lambda: [
                    risk_measures(b, SETTLEMENT, float(v)) for b, v in zip(sb, sy, strict=True)
                ],
                lambda: batch_risk(sfm, sy),
            ),
            "yield": (
                lambda: [
                    yield_from_clean_price(b, SETTLEMENT, float(p))
                    for b, p in zip(sb, sp, strict=True)
                ],
                lambda: batch_yield(sfm, sp, clean=True),
            ),
        }
        for name, (loop, batch) in scalar_ops.items():
            t_loop = float(np.median(_timed(loop, 3)))
            t_batch = float(np.median(_timed(batch, max(repeats, 3))))
            out["scalar"][name] = {
                "n_bonds": scalar_n,
                "loop_seconds": t_loop,
                "batch_seconds": t_batch,
                "loop_bonds_per_second": scalar_n / t_loop,
                "speedup": t_loop / t_batch,
            }
    return out


def _engine_market(target_bonds: int, horizon: int, root: Path) -> tuple[int, float]:
    issuers = max(10, round(BASE_ISSUERS * target_bonds / BASE_BONDS))
    cfg = SimConfig()
    r = dataclasses.replace
    cfg = r(
        cfg,
        issuers=r(cfg.issuers, count=issuers),
        calendar=r(cfg.calendar, horizon_days=horizon),
    )
    t0 = time.perf_counter()
    run_simulation(root, seed=BENCH_SEED, scenario="baseline", config=cfg)
    return issuers, time.perf_counter() - t0


def bench_engine(
    target_bonds: int,
    cold_repeats: int,
    warm_repeats: int,
    incremental_days: int,
    horizon: int = ENGINE_HORIZON_DAYS,
) -> dict[str, Any]:
    """Cold, warm and incremental value() and holdout() on a simulated market."""
    with tempfile.TemporaryDirectory(prefix="ive_bench_") as tmp:
        root = Path(tmp)
        issuers, sim_seconds = _engine_market(target_bonds, horizon, root)
        no_intervals = dataclasses.replace(
            EngineConfig(), uncertainty=dataclasses.replace(UncertaintyConfig(), enabled=False)
        )
        market, _ = load_market_data(root)
        days = business_dates(market)
        t0 = days[-incremental_days - 1]
        cold, cold_plain = [], []
        live = 0
        for _ in range(cold_repeats):
            fresh, _ = load_market_data(root)
            a = time.perf_counter()
            v = engine.value(t0, fresh, EngineConfig())
            cold.append(time.perf_counter() - a)
            live = len(v.frame)
            fresh2, _ = load_market_data(root)
            a = time.perf_counter()
            engine.value(t0, fresh2, no_intervals)
            cold_plain.append(time.perf_counter() - a)
        market, _ = load_market_data(root)
        engine.value(t0, market, EngineConfig())
        engine.holdout(t0, market, EngineConfig())
        warm = _timed(lambda: engine.value(t0, market, EngineConfig()), warm_repeats)
        inc_v, inc_h, n_hold = [], [], []
        for t in days[-incremental_days:]:
            a = time.perf_counter()
            engine.value(t, market, EngineConfig())
            b = time.perf_counter()
            h = engine.holdout(t, market, EngineConfig())
            c = time.perf_counter()
            inc_v.append(b - a)
            inc_h.append(c - b)
            n_hold.append(len(h))
        n_bonds = len(market.bonds)
    return {
        "target_bonds": target_bonds,
        "issuers": issuers,
        "bonds_in_file": n_bonds,
        "live_bonds_valued": live,
        "horizon_business_days": horizon,
        "valuation_date": t0.isoformat(),
        "simulate_seconds": sim_seconds,
        "value_cold": _percentiles(cold),
        "value_cold_no_intervals": _percentiles(cold_plain),
        "value_warm": _percentiles(warm),
        "value_incremental": _percentiles(inc_v),
        "holdout_per_day": _percentiles(inc_h),
        "holdout_rows_per_day_mean": float(np.mean(n_hold)),
    }


def scaling(engine_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Least-squares slope b of log(p50 seconds) on log(live bonds), per timing."""
    if len(engine_rows) < 2:
        return {}
    n = np.log([r["live_bonds_valued"] for r in engine_rows])
    out = {}
    for key in (
        "value_cold",
        "value_cold_no_intervals",
        "value_warm",
        "value_incremental",
        "holdout_per_day",
    ):
        t = np.log([r[key]["p50"] for r in engine_rows])
        b, a = np.polyfit(n, t, 1)
        out[key] = {"exponent": float(b), "log_intercept": float(a)}
    return out


def bench_backtest(progress: Progress | None) -> list[dict[str, Any]]:
    """Wall time of one full walk-forward task (all methods) per scenario, sequential."""
    from ivengine.backtest.runner import SCENARIOS, BacktestConfig, Task, run_task

    cfg = BacktestConfig()
    rows = []
    for sc in SCENARIOS:
        res = run_task(Task(sc, cfg.seeds[0], "full", cfg.methods), cfg)
        days = res["evaluation_days"]
        rows.append(
            {
                "scenario": sc,
                "seconds": res["seconds"],
                "first_day": days[0] if days else None,
                "last_day": days[-1] if days else None,
                "methods": list(cfg.methods),
            }
        )
        if progress:
            progress(f"backtest {sc}: {res['seconds']:.1f} s")
    return rows


def run_bench(
    out_dir: str | Path, quick: bool = False, progress: Progress | None = None
) -> dict[str, Any]:
    """Run the benchmarks and write ``bench.json`` atomically; returns the record."""
    start = time.perf_counter()
    rng = np.random.default_rng(BENCH_SEED)
    sizes = (1_000, 10_000) if quick else (1_000, 10_000, 100_000)
    bond_rows = []
    for n in sizes:
        repeats = 5 if quick or n >= 100_000 else 20
        scalar_n = 1_000 if n == 1_000 else (0 if quick or n > 10_000 else n)
        bond_rows.append(bench_bondmath(n, repeats, scalar_n, rng))
        if progress:
            p = bond_rows[-1]["batch"]["clean_price"]
            progress(f"bondmath {n}: clean price {p['bonds_per_second']:.3g} bonds/s")
    targets = (BASE_BONDS,) if quick else (BASE_BONDS, 2_000, 10_000)
    engine_rows = []
    for target in targets:
        small = target <= BASE_BONDS
        engine_rows.append(
            bench_engine(
                target,
                cold_repeats=(1 if quick else 3) if small else 1,
                warm_repeats=20 if small else 10,
                incremental_days=10 if quick else 20,
            )
        )
        if progress:
            e = engine_rows[-1]
            progress(
                f"engine {e['live_bonds_valued']} live bonds: cold {e['value_cold']['p50']:.2f} s,"
                f" warm {e['value_warm']['p50'] * 1e3:.1f} ms,"
                f" holdout {e['holdout_per_day']['p50'] * 1e3:.1f} ms"
            )
    result: dict[str, Any] = {
        "mode": "quick" if quick else "full",
        "environment": environment(),
        "results": {
            "bondmath": bond_rows,
            "engine": engine_rows,
            "engine_scaling": scaling(engine_rows),
        },
    }
    if not quick:
        result["results"]["backtest"] = bench_backtest(progress)
    result["seconds_total"] = time.perf_counter() - start
    write_json(Path(out_dir) / "bench.json", result)
    return result
