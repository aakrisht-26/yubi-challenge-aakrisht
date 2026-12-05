"""Backtest orchestration: scenarios, seeds and ablations as independent tasks.

A task is (scenario, seed, variant). It simulates the market (seeded), writes it with its truth/
folder to a temporary directory, loads it through the normal data contract, runs the walk-forward
and computes every metric. Tasks are independent, so ``jobs`` > 1 runs them in separate processes;
days inside a task stay sequential. Results are assembled in task order, so the output does not
depend on ``jobs``. Wall times go to timings.json, never into metrics.json.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import multiprocessing
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ivengine.atomic import json_safe, write_csv, write_json
from ivengine.backtest import metrics as mx
from ivengine.backtest.walkforward import WalkForward, business_dates, walk_forward
from ivengine.config import EngineConfig
from ivengine.engine import METHODS
from ivengine.overrides import config_diff
from ivengine.sim import SimConfig, run_simulation
from ivengine.uncertainty.conformal import GROUPS
from ivengine.uncertainty.intervals import level_tag

REPORT_LEVELS: tuple[float, ...] = (0.50, 0.80, 0.90, 0.95, 0.99)
CURVE_LEVELS: tuple[float, ...] = (*(round(0.05 * i, 2) for i in range(1, 20)), 0.99)
"""0.05 to 0.95 in steps of 0.05, and 0.99 (contains every report level)."""
SCENARIOS: tuple[str, ...] = (
    "baseline",
    "calm",
    "rate_shock",
    "credit_stress",
    "liquidity_drought",
    "dirty_data",
    "downgrade_wave",
    "issuer_repricing",
)
SEEDS: tuple[int, ...] = (20261206, 20261207, 20261208, 20261209, 20261210)
ABLATIONS: tuple[str, ...] = (
    "full",
    "no_level_index",
    "no_issuer",
    "no_residual",
    "no_vol_filter",
    "no_mondrian",
    "no_aci",
)
MODEL = "hier"


def _variant(name: str, cfg: EngineConfig) -> EngineConfig:
    r = dataclasses.replace
    if name == "full":
        return cfg
    if name == "no_level_index":
        return r(cfg, level_index=r(cfg.level_index, enabled=False))
    if name == "no_issuer":
        return r(cfg, issuer=r(cfg.issuer, enabled=False))
    if name == "no_residual":
        return r(cfg, residual=r(cfg.residual, enabled=False))
    if name == "no_vol_filter":
        return r(cfg, uncertainty=r(cfg.uncertainty, vol_filter=False))
    if name == "no_mondrian":
        return r(cfg, uncertainty=r(cfg.uncertainty, mondrian=False))
    if name == "no_aci":
        return r(cfg, uncertainty=r(cfg.uncertainty, aci=False))
    raise ValueError(f"unknown variant {name!r}; choose one of: {', '.join(ABLATIONS)}")


@dataclass(frozen=True)
class BacktestConfig:
    start_day: int = 70
    """First evaluation business day (index into the input calendar); earlier days are warm-up."""
    methods: tuple[str, ...] = METHODS
    report_levels: tuple[float, ...] = REPORT_LEVELS
    curve_levels: tuple[float, ...] = CURVE_LEVELS
    scenarios: tuple[str, ...] = SCENARIOS
    seeds: tuple[int, ...] = SEEDS
    """The first seed is used for scenarios and ablations; all of them for robustness."""
    robustness_scenarios: tuple[str, ...] = ("baseline", "calm")
    ablations: tuple[str, ...] = ABLATIONS
    """Variants run on the first robustness scenario with the first seed (hier only)."""
    filter_comparison: tuple[str, ...] = ("rate_shock", "credit_stress")
    """Scenarios also run without the volatility filter and without the level index (hier
    only), for the rolling series."""
    rolling_days: int = 10
    event_window: tuple[int, int] = (-10, 40)
    bootstrap_reps: int = 2000
    bootstrap_seed: int = 20261206
    issuers: int | None = None
    """Override of the simulator's issuer count (smaller or larger markets)."""
    horizon_days: int | None = None
    """Override of the simulator's horizon in business days."""
    engine: EngineConfig = field(default_factory=EngineConfig)

    def engine_config(self) -> EngineConfig:
        """The engine config with the calibration-curve levels (a superset of report levels)."""
        levels = tuple(sorted(set(self.curve_levels) | set(self.report_levels)))
        u = dataclasses.replace(self.engine.uncertainty, levels=levels)
        return dataclasses.replace(self.engine, uncertainty=u)

    def sim_config(self) -> SimConfig:
        base = SimConfig()
        r = dataclasses.replace
        if self.issuers is not None:
            base = r(base, issuers=r(base.issuers, count=self.issuers))
        if self.horizon_days is not None:
            base = r(base, calendar=r(base.calendar, horizon_days=self.horizon_days))
        return base


@dataclass(frozen=True)
class Task:
    scenario: str
    seed: int
    variant: str
    methods: tuple[str, ...]

    @property
    def key(self) -> str:
        return f"{self.scenario}/seed{self.seed}/{self.variant}"


def plan_tasks(cfg: BacktestConfig) -> list[Task]:
    """Every (scenario, seed, variant) to run, without duplicates, in a fixed order."""
    seed0 = cfg.seeds[0]
    out: list[Task] = []
    seen: set[tuple[str, int, str]] = set()

    def add(scenario: str, seed: int, variant: str, methods: tuple[str, ...]) -> None:
        if (scenario, seed, variant) not in seen:
            seen.add((scenario, seed, variant))
            out.append(Task(scenario, seed, variant, methods))

    for sc in cfg.scenarios:
        add(sc, seed0, "full", cfg.methods)
    for sc in cfg.robustness_scenarios:
        for s in cfg.seeds:
            add(sc, s, "full", cfg.methods)
    if cfg.robustness_scenarios:
        for v in cfg.ablations:
            if v != "full":
                add(cfg.robustness_scenarios[0], seed0, v, (MODEL,))
    for sc in cfg.filter_comparison:
        if sc in cfg.scenarios:
            add(sc, seed0, "no_vol_filter", (MODEL,))
            add(sc, seed0, "no_level_index", (MODEL,))
    return out


def read_truth(root: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    fair = pd.read_csv(root / "truth" / "fair_values.csv")
    events = pd.read_csv(root / "truth" / "events.csv", keep_default_na=False)
    fair["date"] = pd.to_datetime(fair["date"]).dt.date
    events["date"] = pd.to_datetime(events["date"]).dt.date
    return fair, events


def headline(tables: dict[str, pd.DataFrame], model: str = MODEL) -> dict[str, Any]:
    """Headline numbers for the model (hier)."""
    out: dict[str, Any] = {}
    acc_h, acc_f = tables["accuracy_holdout"], tables["accuracy_fair"]
    for name, acc in (("holdout", acc_h), ("fair", acc_f)):
        row = acc[(acc["method"] == model) & (acc["dimension"] == "all")] if len(acc) else acc
        out[f"mae_{name}_bp"] = float(row["mae_bp"].iloc[0]) if len(row) else np.nan
        out[f"n_{name}"] = int(row["n"].iloc[0]) if len(row) else 0
    hc = tables["coverage_holdout"]
    fc = tables["coverage_fair"]
    for lv in REPORT_LEVELS:
        tag = level_tag(lv)
        r = hc[(hc["method"] == model) & (hc["dimension"] == "all") & (hc["level"] == lv)]
        out[f"cov{tag}"] = float(r["coverage"].iloc[0]) if len(r) else np.nan
        for col in ("wilson_lo", "wilson_hi", "boot_lo", "boot_hi", "dk_p"):
            out[f"cov{tag}_{col}"] = float(r[col].iloc[0]) if len(r) else np.nan
        if lv == 0.9 and len(r):
            out["cov90_n"] = int(r["n"].iloc[0])
            out["holdout_width90_spread_bp_mean"] = float(r["width_spread_bp_mean"].iloc[0])
            out["holdout_width90_spread_bp_median"] = float(r["width_spread_bp_median"].iloc[0])
            out["winkler90_bp_mean"] = float(r["winkler_bp_mean"].iloc[0])
    for g in (*GROUPS, mx.ILLIQUID_LABEL):
        r = hc[
            (hc["method"] == model)
            & (hc["dimension"] == "staleness")
            & (hc["group"] == g)
            & (hc["level"] == 0.9)
        ]
        key = "illiquid" if g == mx.ILLIQUID_LABEL else g
        out[f"cov90[{key}]"] = float(r["coverage"].iloc[0]) if len(r) else np.nan
        out[f"cov90[{key}]_n"] = int(r["n"].iloc[0]) if len(r) else 0
        out[f"cov90[{key}]_boot_lo"] = float(r["boot_lo"].iloc[0]) if len(r) else np.nan
        out[f"cov90[{key}]_boot_hi"] = float(r["boot_hi"].iloc[0]) if len(r) else np.nan
    r = fc[(fc["method"] == model) & (fc["dimension"] == "all") & (fc["level"] == 0.9)]
    out["fair_cov90"] = float(r["coverage"].iloc[0]) if len(r) else np.nan
    for kind in ("spread_bp", "yield_bp", "price"):
        for stat in ("mean", "median"):
            col = f"width_{kind}_{stat}"
            out[f"live_width90_{kind}_{stat}"] = float(r[col].iloc[0]) if len(r) else np.nan
    it = tables["interval_tests"]
    r = it[(it["method"] == model) & (it["level"] == 0.9)] if len(it) else it
    out["kupiec_p90"] = float(r["kupiec_p"].iloc[0]) if len(r) else np.nan
    out["christoffersen_ind_p90"] = float(r["christoffersen_ind_p"].iloc[0]) if len(r) else np.nan
    cmp_ = tables["comparisons"]
    for base in ("last_spread", "last_price", "matrix"):
        r = cmp_[(cmp_["target"] == "holdout") & (cmp_["baseline"] == base)] if len(cmp_) else cmp_
        out[f"mae_diff_vs_{base}_bp"] = float(r["mae_diff_bp"].iloc[0]) if len(r) else np.nan
    return out


def evaluate(
    wf: WalkForward,
    events: pd.DataFrame,
    all_days: list[dt.date],
    methods: tuple[str, ...],
    cfg: BacktestConfig,
) -> dict[str, pd.DataFrame]:
    """Every metric table of one walk-forward run (shared by the backtest and the demo)."""
    h, v = wf.holdouts, wf.values
    # Independent seeded streams for the three bootstraps (fixed order, so output is reproducible).
    rng_cmp, rng_h, rng_f = (
        np.random.default_rng(s) for s in np.random.SeedSequence(cfg.bootstrap_seed).spawn(3)
    )
    hc = mx.holdout_coverage(h, wf.levels, rng_h, cfg.bootstrap_reps)
    fc = mx.fair_coverage(v, wf.levels, cfg.report_levels, rng_f, cfg.bootstrap_reps)
    baselines = tuple(m for m in methods if m != MODEL)
    series = mx.daily_series(h, v, cfg.report_levels, cfg.rolling_days)
    return {
        "accuracy_holdout": mx.accuracy(h, "predicted_spread", "observed_spread"),
        "accuracy_fair": mx.accuracy(v, "spread", "fair_spread"),
        "coverage_holdout": hc[hc["level"].isin(cfg.report_levels)].reset_index(drop=True)
        if len(hc)
        else hc,
        "coverage_fair": fc[fc["level"].isin(cfg.report_levels)].reset_index(drop=True)
        if len(fc)
        else fc,
        "calibration_curve": mx.calibration_curve(hc, fc),
        "interval_tests": mx.interval_tests(h, cfg.report_levels),
        "comparisons": mx.comparisons(h, v, MODEL, baselines, rng_cmp, cfg.bootstrap_reps)
        if MODEL in methods
        else pd.DataFrame(),
        "series": series,
        "event_windows": mx.event_windows(series, events, all_days, cfg.event_window),
        "rating_events": mx.rating_event_study(h, events, 0.9),
        "flags": mx.flag_counts(v),
    }


def run_task(task: Task, cfg: BacktestConfig) -> dict[str, Any]:
    """Simulate, walk forward and evaluate one task. Returns headline, tables and wall time."""
    start = time.perf_counter()
    engine_cfg = _variant(task.variant, cfg.engine_config())
    with tempfile.TemporaryDirectory(prefix="ive_bt_") as tmp:
        root = Path(tmp)
        run = run_simulation(root, seed=task.seed, scenario=task.scenario, config=cfg.sim_config())
        fair, events = read_truth(root)
        market = run.market
        wf = walk_forward(market, engine_cfg, task.methods, cfg.start_day, cfg.report_levels, fair)
        all_days = business_dates(market)
    tables = evaluate(wf, events, all_days, task.methods, cfg)
    return {
        "task": dataclasses.asdict(task),
        "key": task.key,
        "headline": headline(tables),
        "tables": tables,
        "evaluation_days": [wf.days[0].isoformat(), wf.days[-1].isoformat()] if wf.days else [],
        "seconds": time.perf_counter() - start,
    }


def _run_task_args(args: tuple[Task, BacktestConfig]) -> dict[str, Any]:
    return run_task(*args)


def run_tasks(
    tasks: list[Task],
    cfg: BacktestConfig,
    jobs: int = 1,
    progress: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Run tasks in-process (jobs = 1) or in a spawn process pool; results in task order."""
    results: list[dict[str, Any]] = []
    if jobs <= 1 or len(tasks) <= 1:
        for t in tasks:
            results.append(run_task(t, cfg))
            if progress:
                progress(f"{t.key}: {results[-1]['seconds']:.1f} s")
        return results
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=jobs, mp_context=ctx) as pool:
        for t, res in zip(tasks, pool.map(_run_task_args, [(t, cfg) for t in tasks]), strict=True):
            results.append(res)
            if progress:
                progress(f"{t.key}: {res['seconds']:.1f} s")
    return results


# --- assembly -----------------------------------------------------------------------------------


def _tagged(results: list[dict[str, Any]], name: str) -> pd.DataFrame:
    parts = []
    for r in results:
        t = r["tables"][name]
        if t is None or t.empty:
            continue
        t = t.copy()
        t.insert(0, "variant", r["task"]["variant"])
        t.insert(0, "seed", r["task"]["seed"])
        t.insert(0, "scenario", r["task"]["scenario"])
        parts.append(t)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def _flag_summary(r: dict[str, Any]) -> str:
    f = r["tables"]["flags"]
    if f.empty:
        return ""
    f = f[(f["method"] == MODEL) & (f["count"] > 0)]
    return ";".join(f"{a}:{int(b)}" for a, b in zip(f["flag"], f["count"], strict=True))


def summarize(results: list[dict[str, Any]], cfg: BacktestConfig) -> dict[str, pd.DataFrame]:
    """Scenario, seed, ablation and filter-comparison tables from task results."""
    by_key = {(r["task"]["scenario"], r["task"]["seed"], r["task"]["variant"]): r for r in results}
    seed0 = cfg.seeds[0]
    rows = []
    for sc in cfg.scenarios:
        r = by_key.get((sc, seed0, "full"))
        if r is None:
            continue
        nf = by_key.get((sc, seed0, "no_vol_filter"))
        nl = by_key.get((sc, seed0, "no_level_index"))
        rows.append(
            {
                "scenario": sc,
                "seed": seed0,
                **r["headline"],
                "cov90_no_vol_filter": nf["headline"]["cov90"] if nf else np.nan,
                "kupiec_p90_no_vol_filter": nf["headline"]["kupiec_p90"] if nf else np.nan,
                "mae_holdout_bp_no_level_index": nl["headline"]["mae_holdout_bp"] if nl else np.nan,
                "cov90_no_level_index": nl["headline"]["cov90"] if nl else np.nan,
                "live_width90_yield_bp_mean_no_level_index": (
                    nl["headline"]["live_width90_yield_bp_mean"] if nl else np.nan
                ),
                "flags_hier": _flag_summary(r),
            }
        )
    scenarios = pd.DataFrame(rows)
    seed_rows = [
        {"scenario": sc, "seed": s, **by_key[(sc, s, "full")]["headline"]}
        for sc in cfg.robustness_scenarios
        for s in cfg.seeds
        if (sc, s, "full") in by_key
    ]
    seeds = pd.DataFrame(seed_rows)
    summary_rows = []
    if not seeds.empty:
        numeric = [c for c in seeds.columns if c not in ("scenario", "seed")]
        for scen, g in seeds.groupby("scenario", sort=False):
            for c in numeric:
                x = g[c].to_numpy(dtype=np.float64)
                x = x[np.isfinite(x)]
                if len(x) == 0:
                    continue
                summary_rows.append(
                    {
                        "scenario": str(scen),
                        "metric": c,
                        "mean": float(np.mean(x)),
                        "sd": float(np.std(x, ddof=1)) if len(x) > 1 else np.nan,
                        "min": float(np.min(x)),
                        "max": float(np.max(x)),
                        "seeds": len(x),
                    }
                )
    seeds_summary = pd.DataFrame(summary_rows)
    abl_rows = []
    if cfg.robustness_scenarios:
        sc = cfg.robustness_scenarios[0]
        for v in cfg.ablations:
            r = by_key.get((sc, seed0, v))
            if r is not None:
                abl_rows.append({"variant": v, "scenario": sc, "seed": seed0, **r["headline"]})
    ablations = pd.DataFrame(abl_rows)
    return {
        "scenarios": scenarios,
        "seeds": seeds,
        "seeds_summary": seeds_summary,
        "ablations": ablations,
    }


def _records(frame: pd.DataFrame, column: str) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    rows = frame[frame[column] == MODEL].to_dict(orient="records")
    return [{str(k): v for k, v in r.items()} for r in rows]


TABLE_FILES = (
    "accuracy_holdout",
    "accuracy_fair",
    "coverage_holdout",
    "coverage_fair",
    "calibration_curve",
    "interval_tests",
    "comparisons",
    "series",
    "event_windows",
    "rating_events",
    "flags",
)


def write_outputs(
    results: list[dict[str, Any]], cfg: BacktestConfig, out_dir: Path
) -> dict[str, Any]:
    """Write metrics.json, timings.json and CSV tables atomically; returns the metrics dict."""
    summary = summarize(results, cfg)
    tables = {name: _tagged(results, name) for name in TABLE_FILES}
    for name, frame in {**summary, **tables}.items():
        write_csv(out_dir / f"{name}.csv", frame)
    metrics: dict[str, Any] = {
        "config": {k: v for k, v in dataclasses.asdict(cfg).items() if k != "engine"},
        "engine_levels": list(cfg.engine_config().uncertainty.levels),
        "tasks": {
            r["key"]: {
                "task": r["task"],
                "evaluation_days": r["evaluation_days"],
                "headline": r["headline"],
            }
            for r in results
        },
        "summary": {k: v.to_dict(orient="records") for k, v in summary.items()},
        "hier": {
            "calibration_curve": _records(tables["calibration_curve"], "method"),
            "interval_tests": _records(tables["interval_tests"], "method"),
            "comparisons": _records(tables["comparisons"], "model"),
        },
    }
    overrides = config_diff(cfg.engine)
    if overrides:
        # Recorded only when set, so default runs keep byte-identical metrics files.
        metrics["config_overrides"] = json_safe(overrides)
    write_json(out_dir / "metrics.json", metrics)
    timings = {r["key"]: round(r["seconds"], 3) for r in results}
    write_json(out_dir / "timings.json", {"seconds": timings, "total": sum(timings.values())})
    return metrics


def run_backtest(
    out_dir: str | Path,
    cfg: BacktestConfig | None = None,
    jobs: int = 1,
    progress: Callable[[str], None] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Plan, run and write the full backtest. Returns (metrics, raw task results)."""
    c = cfg or BacktestConfig()
    tasks = plan_tasks(c)
    results = run_tasks(tasks, c, jobs, progress)
    metrics = write_outputs(results, c, Path(out_dir))
    return metrics, results
