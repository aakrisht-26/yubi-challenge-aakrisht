"""The one-command demo: simulate, validate, backtest, stress, value, check a quote, report.

Default stages (seed 20261206). The default demo uses a shorter market than the validation
suite, so that it finishes well inside the time budget: 180 business days instead of 260, with
the rate shock on day 100 and the credit stress on day 130 instead of 130 and 190, evaluated from
day 60. Every stage still runs.

1. simulate the baseline market into ``<out>/data`` (the four contract files plus the
   simulator's fair values);
2. validate: load it through the data contract and report data quality;
3. backtest: walk forward over business days 60 to the end, hier against last_spread and
   matrix, every metric of the Step 5 backtest (tables under ``<out>/backtest``);
4. stress: the credit_stress scenario (one 3x credit jump), hier with the level index and the
   volatility filter, for the rolling coverage around the jump. It runs in a second process at
   the same time as stage 3, so the wall time is the longer of the two;
5. value every live bond on the last date, fan charts and one quote check, computed in a third
   process at the same time as stage 3, then every output file and the report.

``--full`` (``DemoConfig.full_suite``) simulates the standard 260-day market and replaces
stages 3 and 4 by the complete Step 5 validation suite (7 scenarios, 5 seeds, ablations, business
days 70 to 259); stage 5 is the same.
"""

from __future__ import annotations

import dataclasses
import multiprocessing
import os
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ivengine.atomic import write_csv
from ivengine.backtest.runner import (
    BacktestConfig,
    evaluate,
    headline,
    read_truth,
    run_backtest,
)
from ivengine.backtest.walkforward import business_dates, walk_forward
from ivengine.config import EngineConfig
from ivengine.data import MarketData, load_market_data
from ivengine.report.outputs import num
from ivengine.report.run import (
    ValueComputation,
    ValueResult,
    compute_value,
    quote_check,
    run_value,
)
from ivengine.sim import SimConfig, run_simulation

Progress = Callable[[str], None]
DEMO_SEED = 20261206
QUOTE_OFFSET_POINTS = 1.0
QUOTE_MIN_TENOR_YEARS = 3.0


DEMO_HORIZON_DAYS = 180
DEMO_START_DAY = 60
DEMO_EVENT_DAYS = (100, 130)
"""Business days of the rate shock and the credit stress in the default demo market."""


@dataclass(frozen=True)
class DemoConfig:
    seed: int = DEMO_SEED
    start_day: int = DEMO_START_DAY
    methods: tuple[str, ...] = ("hier", "last_spread", "matrix")
    stress: bool = True
    full: bool = False
    jobs: int = 1
    bootstrap_reps: int = 1000
    issuers: int | None = None
    """Simulator overrides, for small test runs."""
    horizon_days: int | None = DEMO_HORIZON_DAYS
    """None keeps the simulator's standard horizon (260 business days)."""
    event_days: tuple[int, int] | None = DEMO_EVENT_DAYS
    """(rate shock day, credit stress day); None keeps the simulator's standard days."""
    engine: EngineConfig = field(default_factory=EngineConfig)
    """Engine settings (``--set`` overrides) for every stage."""

    @classmethod
    def full_suite(cls, jobs: int = 0, engine: EngineConfig | None = None) -> DemoConfig:
        """The ``--full`` demo: the standard market and the complete validation suite."""
        return cls(
            full=True,
            jobs=jobs,
            start_day=70,
            horizon_days=None,
            event_days=None,
            engine=engine or EngineConfig(),
        )

    def sim_config(self) -> SimConfig:
        base = SimConfig()
        r = dataclasses.replace
        if self.issuers is not None:
            base = r(base, issuers=r(base.issuers, count=self.issuers))
        if self.horizon_days is not None:
            base = r(base, calendar=r(base.calendar, horizon_days=self.horizon_days))
        if self.event_days is not None:
            shock, stress = self.event_days
            base = r(base, events=r(base.events, rate_shock_day=shock, credit_stress_day=stress))
        return base

    def backtest_config(self) -> BacktestConfig:
        return BacktestConfig(
            start_day=self.start_day,
            methods=self.methods,
            bootstrap_reps=self.bootstrap_reps,
            issuers=self.issuers,
            horizon_days=self.horizon_days,
            engine=self.engine,
        )


def _walk(
    market: MarketData, data_dir: Path, methods: tuple[str, ...], bt: BacktestConfig
) -> dict[str, pd.DataFrame]:
    """Walk forward with hold-outs for every method; the daily valuation of every live bond
    (fair-value metrics) only for hier, which is all the demo report shows."""
    fair, events = read_truth(data_dir)
    wf = walk_forward(
        market,
        bt.engine_config(),
        methods,
        bt.start_day,
        bt.report_levels,
        fair,
        value_methods=("hier",),
    )
    return evaluate(wf, events, business_dates(market), methods, bt)


def _stress_stage(c: DemoConfig, bt: BacktestConfig) -> tuple[dict[str, pd.DataFrame], float]:
    """Simulate credit_stress and walk forward with hier (runs in a worker process)."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="ive_demo_stress_") as tmp:
        run = run_simulation(tmp, seed=c.seed, scenario="credit_stress", config=c.sim_config())
        st = _walk(run.market, Path(tmp), ("hier",), bt)
    return st, time.perf_counter() - t0


def _value_stage(data_dir: Path, asof: Any, base: EngineConfig) -> ValueComputation:
    """Value the last date, build the fan charts and check one quote (runs in a worker process,
    from the files on disk, while the backtest runs)."""
    market, _ = load_market_data(data_dir)
    fair, _ = read_truth(data_dir)
    return compute_value(market, asof, fair=fair, quote_fn=_quote_fn(asof), base=base)


def _write_tables(out: Path, tables: dict[str, pd.DataFrame]) -> None:
    for name, frame in tables.items():
        write_csv(out / f"{name}.csv", frame)


def _quote_fn(asof: Any) -> Callable[[MarketData, EngineConfig, pd.DataFrame], dict[str, Any]]:
    """A dealer quote QUOTE_OFFSET_POINTS above the model price of the most stale traded bond
    with at least QUOTE_MIN_TENOR_YEARS to maturity."""

    def fn(view: MarketData, cfg: EngineConfig, table: pd.DataFrame) -> dict[str, Any]:
        t = table[table["staleness_bd"].notna() & table["clean_price"].notna()]
        longer = t[t["tenor_years"] >= QUOTE_MIN_TENOR_YEARS]
        t = longer if len(longer) else t
        t = t.sort_values(["staleness_bd", "isin"], ascending=[False, True], kind="stable")
        row = t.iloc[0]
        price = round(float(row["clean_price"]) + QUOTE_OFFSET_POINTS, 4)
        q = quote_check(view, cfg, asof, str(row["isin"]), price)
        q["description"] = (
            f"A dealer quote {QUOTE_OFFSET_POINTS} point above the model clean price of the most "
            f"stale traded bond with at least {QUOTE_MIN_TENOR_YEARS:.0f} years to maturity "
            f"({row['isin']}, {row['tenor_years']:.1f} years, last trade "
            f"{row['staleness_bd']:.0f} business days ago)."
        )
        return q

    return fn


def _accuracy_summary(tables: dict[str, pd.DataFrame]) -> dict[str, Any]:
    acc = tables["accuracy_holdout"]
    a = acc[acc["dimension"] == "all"].set_index("method")
    out: dict[str, Any] = {
        "holdout_mae_bp": {m: float(a.loc[m, "mae_bp"]) for m in a.index},
        "holdout_n": {m: int(a.loc[m, "n"]) for m in a.index},
    }
    c = tables["comparisons"]
    if len(c):
        c = c[c["target"] == "holdout"]
        out["hier_minus_baseline"] = {
            r.baseline: {
                "mae_diff_bp": r.mae_diff_bp,
                "boot_lo_bp": r.boot_lo_bp,
                "boot_hi_bp": r.boot_hi_bp,
                "dm_p": r.dm_p,
            }
            for r in c.itertuples()
        }
    hc = tables["coverage_holdout"]
    h = hc[(hc["method"] == "hier") & (hc["dimension"] == "all")].sort_values("level")
    out["coverage"] = [
        {
            "level": r.level,
            "coverage": r.coverage,
            "n": int(num(r.n)),
            "wilson": [r.wilson_lo, r.wilson_hi],
            "day_bootstrap": [r.boot_lo, r.boot_hi],
            "day_clustered_p": r.dk_p,
            "holdout_width_spread_bp_mean": r.width_spread_bp_mean,
            "holdout_width_spread_bp_median": r.width_spread_bp_median,
        }
        for r in h.itertuples()
    ]
    return out


def run_demo(
    out_dir: str | Path, cfg: DemoConfig | None = None, progress: Progress | None = None
) -> dict[str, Any]:
    """Run every stage, write every output under ``out_dir`` and return summary.json's content."""
    c = cfg or DemoConfig()
    out = Path(out_dir)
    data_dir = out / "data"
    say = progress or (lambda _m: None)
    stages: list[tuple[str, float]] = []

    def stage(name: str, t0: float) -> None:
        stages.append((name, time.perf_counter() - t0))
        say(f"stage {name}: {stages[-1][1]:.1f} s")

    t_start = time.perf_counter()
    t0 = time.perf_counter()
    run_simulation(data_dir, seed=c.seed, scenario="baseline", config=c.sim_config())
    stage("simulate", t0)

    t0 = time.perf_counter()
    market, report = load_market_data(data_dir)
    stage("validate", t0)
    say(report.summary().replace("\n", "; "))

    bt = c.backtest_config()
    asof = business_dates(market)[-1]
    computed: ValueComputation | None = None
    stress_events = None
    stress_head: dict[str, Any] | None = None
    t0 = time.perf_counter()
    if c.full:
        full_cfg = dataclasses.replace(
            BacktestConfig(),
            issuers=c.issuers,
            horizon_days=c.horizon_days,
            start_day=c.start_day,
            engine=c.engine,
        )
        _, results = run_backtest(out / "backtest", full_cfg, jobs=c.jobs or (os.cpu_count() or 1))
        by_key = {r["key"]: r for r in results}
        seed0 = full_cfg.seeds[0]
        tables = by_key[f"baseline/seed{seed0}/full"]["tables"]
        stress = by_key.get(f"credit_stress/seed{seed0}/full")
        stage("backtest (full suite)", t0)
        if stress is not None:
            stress_events = stress["tables"]["event_windows"]
            stress_head = stress["headline"]
    else:
        # The credit_stress stage and the valuation of the last date (with fan charts and the
        # quote check) run in worker processes while the backtest runs in this one; every stage
        # is timed on its own. Each worker reads only its own inputs, so the results equal a
        # sequential run.
        pool = ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("spawn"))
        value_future = pool.submit(_value_stage, data_dir, asof, c.engine)
        future = pool.submit(_stress_stage, c, bt) if c.stress else None
        tables = _walk(market, data_dir, c.methods, bt)
        _write_tables(out / "backtest", tables)
        stage("backtest", t0)
        computed = value_future.result()
        if future is not None:
            t_wait = time.perf_counter()
            st, seconds = future.result()
            _write_tables(out / "backtest" / "credit_stress", st)
            stress_events = st["event_windows"]
            stress_head = headline(st)
            stages.append(("stress (credit_stress, parallel)", seconds))
            say(
                f"stage stress (credit_stress, parallel): {seconds:.1f} s "
                f"(waited {time.perf_counter() - t_wait:.1f} s)"
            )
        pool.shutdown()
    head = headline(tables)
    fair, _ = read_truth(data_dir)
    acc = _accuracy_summary(tables)
    extra = {
        "demo": {
            "seed": c.seed,
            "full": c.full,
            "start_day": c.start_day,
            "horizon_days": c.horizon_days,
            "event_days": list(c.event_days) if c.event_days is not None else None,
            "methods": list(c.methods),
        },
        "backtest_headline": head,
        "backtest_accuracy": acc,
        "stress_headline": stress_head,
        "report_headline": _report_headline(head, acc, stress_head),
    }
    res: ValueResult = run_value(
        market,
        report,
        data_dir,
        asof,
        out,
        fair=fair,
        backtest=tables,
        stress_events=stress_events,
        quote_fn=_quote_fn(asof),
        extra_summary=extra,
        stages=stages,
        title="IVE demo report",
        started_at=t_start,
        computed=computed,
        computed_label=" (parallel)",
        base=c.engine,
    )
    for name, sec in res.stages[len(stages) :]:
        say(f"stage {name}: {sec:.1f} s")
    return res.summary


def _report_headline(
    head: dict[str, Any], acc: dict[str, Any], stress: dict[str, Any] | None
) -> dict[str, Any]:
    mae = acc["holdout_mae_bp"]
    out: dict[str, Any] = {
        "hold-out MAE bp": ", ".join(f"{m} {v:.2f}" for m, v in mae.items()),
    }
    for k, v in acc.get("hier_minus_baseline", {}).items():
        out[f"hier - {k} bp [day bootstrap], DM p"] = (
            f"{v['mae_diff_bp']:.2f} [{v['boot_lo_bp']:.2f}, {v['boot_hi_bp']:.2f}], "
            f"{v['dm_p']:.1e}"
        )
    for r in acc["coverage"]:
        out[f"{r['level']:.0%} coverage [Wilson] [day bootstrap]"] = (
            f"{r['coverage']:.3f} [{r['wilson'][0]:.3f}, {r['wilson'][1]:.3f}] "
            f"[{r['day_bootstrap'][0]:.3f}, {r['day_bootstrap'][1]:.3f}]"
        )
    out["90% width, hold-out spread mean bp"] = f"{head['holdout_width90_spread_bp_mean']:.1f}"
    out["90% width, live yield mean bp"] = f"{head['live_width90_yield_bp_mean']:.1f}"
    if stress:
        out["credit_stress hold-out MAE bp / 90% coverage"] = (
            f"{stress['mae_holdout_bp']:.2f} / {stress['cov90']:.3f}"
        )
    return out


def format_summary(summary: dict[str, Any]) -> str:
    """Compact console summary of a demo run."""
    lines = []
    acc = summary.get("backtest_accuracy", {})
    if acc:
        lines.append(
            "hold-out MAE (bp): "
            + ", ".join(f"{m} {v:.2f}" for m, v in acc["holdout_mae_bp"].items())
        )
        for k, v in acc.get("hier_minus_baseline", {}).items():
            lines.append(
                f"  hier - {k}: {v['mae_diff_bp']:+.2f} bp "
                f"[{v['boot_lo_bp']:.2f}, {v['boot_hi_bp']:.2f}], DM p {v['dm_p']:.1e}"
            )
        lines.append(
            "coverage (hier hold-outs): level  coverage  Wilson 95%       day-bootstrap 95%"
        )
        for r in acc["coverage"]:
            lines.append(
                f"  {r['level']:>4.0%}  {r['coverage']:.3f}  "
                f"[{r['wilson'][0]:.3f}, {r['wilson'][1]:.3f}]  "
                f"[{r['day_bootstrap'][0]:.3f}, {r['day_bootstrap'][1]:.3f}]"
            )
    head = summary.get("backtest_headline") or {}
    if head:
        lines.append(
            f"mean 90% width: hold-out spread {head['holdout_width90_spread_bp_mean']:.1f} bp, "
            f"live yield {head['live_width90_yield_bp_mean']:.1f} bp"
        )
    st = summary.get("stress_headline")
    if st:
        lines.append(
            f"credit_stress: hold-out MAE {st['mae_holdout_bp']:.2f} bp, "
            f"90% coverage {st['cov90']:.3f}"
        )
    val = summary.get("valuation", {})
    if val:
        lines.append(
            f"valued {val['bonds_valued']} of {val['bonds_live']} live bonds; grades "
            + ", ".join(f"{k} {v}" for k, v in val["grades"].items())
        )
        if val["flags"]:
            lines.append("flags: " + ", ".join(f"{k} {v}" for k, v in val["flags"].items()))
    q = summary.get("quote_check")
    if q:
        lines.append(
            f"quote check {q['isin']} at {q['clean_price']:.4f}: p {q['p_value']:.3f}, "
            f"{q['verdict']}; 90% range {q['price_lo_90']:.4f} to {q['price_hi_90']:.4f}"
        )
    t = summary.get("timings_seconds", {})
    if t:
        lines.append("timings (s): " + ", ".join(f"{k} {v:.1f}" for k, v in t.items()))
    return "\n".join(lines)


__all__ = ["DemoConfig", "format_summary", "run_demo"]
