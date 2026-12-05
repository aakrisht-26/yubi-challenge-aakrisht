"""Generalization study: the unchanged engine with its default configuration on simulator variants
that were never used during development.

Every variant starts from the baseline simulator preset and changes one aspect of the market
(spread levels, trade noise, trading intensity, sector names and rating mix, history length,
universe size, curve regime, instrument conventions), except issuer_repricing, which is the
issuer_repricing scenario preset (calm plus six issuer moves with no rating action). Each variant
runs on three seeds that were never used during development. Nothing in ``EngineConfig`` is
changed: the engine runs with the defaults plus the backtest's level grid, exactly as in the main
backtest.

Per (variant, seed) the walk-forward of :mod:`ivengine.backtest.walkforward` runs hold-outs for
hier, last_spread and matrix and values every live bond with hier. The three seeds are then
pooled (ISINs prefixed with the seed) and evaluated with the backtest's metrics, so coverage
intervals are day-block bootstrap intervals over the pooled hold-outs.

The short-history variant values each as-of date on a market cut to the last
``SHORT_HISTORY_DAYS`` business days of trades and quotes before it (bonds and point-in-time
ratings are kept), so every valuation sees only that much price history.

For issuer_repricing, ``repricing_events.csv`` follows each move: the mean absolute error of the
issuer's live hier valuations against the true spread, and the share of them whose 90% interval
contains it, at fixed business-day offsets from the event day.

Like the rest of ``backtest/`` this module reads the simulator's ground truth; the engine never
does.
"""

from __future__ import annotations

import dataclasses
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

from ivengine.atomic import write_csv, write_json
from ivengine.backtest.runner import MODEL, BacktestConfig, evaluate, headline, read_truth
from ivengine.backtest.walkforward import WalkForward, business_dates, walk_forward
from ivengine.data import MarketData, load_market_data
from ivengine.sim import SimConfig, run_simulation, scenario_config
from ivengine.sim.config import SECTORS

GEN_SEEDS: tuple[int, ...] = (31001, 31002, 31003)
"""Seeds never used during development (the backtest uses 20261206 to 20261210)."""

METHODS: tuple[str, ...] = ("hier", "last_spread", "matrix")
SHORT_HISTORY_DAYS = 40
SHORT_HISTORY_HORIZON = 120
SHORT_HISTORY_FIRST = 60
SHORT_HISTORY_STEP = 3
"""Short-history as-of dates: business days 60, 63, ... of a 120-day market."""

UNSEEN_SECTORS: dict[str, str] = dict(
    zip(
        SECTORS,
        (
            "Water Utilities",
            "Shipping",
            "Pharmaceuticals",
            "Retail",
            "Media",
            "Agribusiness",
            "Hotels",
            "Specialty Chemicals",
        ),
        strict=True,
    )
)
"""Sector names that appear nowhere in the code base or the development data."""

LOW_RATING_WEIGHTS: tuple[float, ...] = (
    0.05,  # AAA
    0.05,  # AA+
    0.05,  # AA
    0.05,  # AA-
    0.12,  # A+
    0.14,  # A
    0.14,  # A-
    0.14,  # BBB+
    0.12,  # BBB
    0.09,  # BBB-
    0.03,  # BB+
    0.02,  # BB
    0.0,
    0.0,
    0.0,
    0.0,
    0.0,
    0.0,
)
"""Initial rating mix shifted to A and BBB (the default is 30% AAA and 85% AA- or better)."""

EVENT_OFFSETS: tuple[int, ...] = (0, 2, 5, 10, 20, 40)
"""Business days after an issuer repricing at which repricing_events.csv measures the error."""

UNIVERSE_ISSUERS = 1130
"""About 4,000 bonds (the default 120 issuers give about 425)."""


def _scale_spreads(cfg: SimConfig, k: float) -> SimConfig:
    s = cfg.spreads
    return dataclasses.replace(
        cfg,
        spreads=dataclasses.replace(
            s,
            base_aaa=s.base_aaa * k,
            tenor_slope=s.tenor_slope * k,
            seniority_addons=tuple(a * k for a in s.seniority_addons),
        ),
    )


def _trading(cfg: SimConfig, **kw: Any) -> SimConfig:
    return dataclasses.replace(cfg, trading=dataclasses.replace(cfg.trading, **kw))


def _curve(cfg: SimConfig, **kw: Any) -> SimConfig:
    return dataclasses.replace(cfg, curve=dataclasses.replace(cfg.curve, **kw))


def _bonds(cfg: SimConfig, **kw: Any) -> SimConfig:
    return dataclasses.replace(cfg, bonds=dataclasses.replace(cfg.bonds, **kw))


def _issuers(cfg: SimConfig, **kw: Any) -> SimConfig:
    return dataclasses.replace(cfg, issuers=dataclasses.replace(cfg.issuers, **kw))


@dataclass(frozen=True)
class Variant:
    name: str
    group: str
    description: str
    sim: Callable[[SimConfig], SimConfig]
    rename_sectors: bool = False
    grid: bool = False
    """Evaluate only on the short-history as-of grid (business days 60, 63, ...)."""
    history_days: int | None = None
    """Business days of trades and quotes kept before each as-of date (None: all of them)."""
    repricings: bool = False
    """Follow the simulator's issuer_repricing events (repricing_events.csv)."""


VARIANTS: tuple[Variant, ...] = (
    Variant("reference", "-", "baseline preset, unchanged", lambda c: c),
    Variant(
        "spread_x2",
        "a",
        "spread levels x2 (rating base, tenor term and seniority add-ons)",
        lambda c: _scale_spreads(c, 2.0),
    ),
    Variant("spread_x0.5", "a", "spread levels x0.5", lambda c: _scale_spreads(c, 0.5)),
    Variant(
        "noise_x3",
        "b",
        "trade yield noise x3 (and its cap)",
        lambda c: _trading(
            c, yield_noise=3 * c.trading.yield_noise, yield_noise_cap=3 * c.trading.yield_noise_cap
        ),
    ),
    Variant(
        "intensity_x0.3",
        "c",
        "trading intensity x0.3",
        lambda c: _trading(c, intensity_multiplier=0.3),
    ),
    Variant(
        "intensity_x3", "c", "trading intensity x3", lambda c: _trading(c, intensity_multiplier=3.0)
    ),
    Variant(
        "unseen_sectors_low_ratings",
        "d",
        "8 sector names never seen before; initial ratings shifted to A and BBB",
        lambda c: _issuers(c, rating_weights=LOW_RATING_WEIGHTS),
        rename_sectors=True,
    ),
    Variant(
        "short_history",
        "e",
        f"only {SHORT_HISTORY_DAYS} business days of trades and quotes before each as-of date",
        lambda c: dataclasses.replace(
            c, calendar=dataclasses.replace(c.calendar, horizon_days=SHORT_HISTORY_HORIZON)
        ),
        grid=True,
        history_days=SHORT_HISTORY_DAYS,
    ),
    Variant(
        "short_history_control",
        "e",
        "the same markets and as-of dates as short_history, with the full history",
        lambda c: dataclasses.replace(
            c, calendar=dataclasses.replace(c.calendar, horizon_days=SHORT_HISTORY_HORIZON)
        ),
        grid=True,
    ),
    Variant(
        "universe_4000",
        "f",
        f"{UNIVERSE_ISSUERS} issuers, about 4,000 bonds",
        lambda c: _issuers(c, count=UNIVERSE_ISSUERS),
    ),
    Variant(
        "curve_inverted",
        "g",
        "inverted curve (short end about 150 bp above the long end)",
        lambda c: _curve(c, slope_mean=0.0150),
    ),
    Variant("curve_level_4pct", "g", "curve level near 4%", lambda c: _curve(c, level_mean=0.040)),
    Variant(
        "curve_level_10pct", "g", "curve level near 10%", lambda c: _curve(c, level_mean=0.100)
    ),
    Variant(
        "semiannual_30360",
        "h",
        "75% semiannual coupons; 30/360 and 30E/360 on 70% of bonds",
        lambda c: _bonds(
            c,
            freq_weights=(0.15, 0.75, 0.07, 0.03),
            day_count_weights=(0.15, 0.10, 0.45, 0.05, 0.25),
        ),
    ),
    Variant(
        "issuer_repricing",
        "i",
        "calm plus six persistent issuer moves (+150, -100, +250, +80, -60, +120 bp), "
        "no rating action",
        lambda c: scenario_config("issuer_repricing", c),
        repricings=True,
    ),
)
VARIANT_NAMES: tuple[str, ...] = tuple(v.name for v in VARIANTS)


def variant(name: str) -> Variant:
    for v in VARIANTS:
        if v.name == name:
            return v
    raise ValueError(f"unknown variant {name!r}; choose one of: {', '.join(VARIANT_NAMES)}")


@dataclass(frozen=True)
class GenConfig:
    variants: tuple[str, ...] = VARIANT_NAMES
    seeds: tuple[int, ...] = GEN_SEEDS
    backtest: BacktestConfig = field(default_factory=BacktestConfig)
    """Start day, level grid and bootstrap settings; its engine config is the default one."""
    issuers: int | None = None
    horizon_days: int | None = None
    """Smaller markets for tests; applied before the variant (a variant's own setting wins)."""

    def base_sim(self) -> SimConfig:
        base = SimConfig()
        if self.issuers is not None:
            base = _issuers(base, count=self.issuers)
        if self.horizon_days is not None:
            base = dataclasses.replace(
                base, calendar=dataclasses.replace(base.calendar, horizon_days=self.horizon_days)
            )
        return base


def _rename_sectors(root: Path) -> None:
    path = root / "bonds.csv"
    bonds = pd.read_csv(path, dtype=str, keep_default_na=False)
    bonds["sector"] = bonds["sector"].map(UNSEEN_SECTORS)
    write_csv(path, bonds)


def _cut(market: MarketData, days: list[Any], i: int, n: int) -> MarketData:
    """The market as of ``days[i]`` with only the last ``n`` business days of trades and quotes."""
    start = pd.Timestamp(days[max(0, i - n)])
    end = pd.Timestamp(days[i])
    view = market.as_of(end)
    tr = view.trades
    rf = view.riskfree_quotes
    return MarketData(
        view.bonds,
        view.rating_actions,
        tr[pd.to_datetime(tr["trade_date"]) >= start],
        rf[pd.to_datetime(rf["quote_date"]) >= start],
        end,
    )


def _on_days(frame: pd.DataFrame, days: set[Any]) -> pd.DataFrame:
    if frame.empty:
        return frame
    asof = pd.to_datetime(frame["asof"]).dt.date
    return frame[asof.isin(days).to_numpy()].reset_index(drop=True)


def _concat(walks: list[WalkForward]) -> WalkForward:
    days = tuple(sorted({d for w in walks for d in w.days}))
    h = [w.holdouts for w in walks if not w.holdouts.empty]
    v = [w.values for w in walks if not w.values.empty]
    return WalkForward(
        days,
        walks[0].levels,
        walks[0].report_levels,
        pd.concat(h, ignore_index=True) if h else pd.DataFrame(),
        pd.concat(v, ignore_index=True) if v else pd.DataFrame(),
    )


def run_one(name: str, seed: int, cfg: GenConfig) -> dict[str, Any]:
    """Simulate one (variant, seed), walk forward and return the walk, the calendar and counts."""
    t0 = time.perf_counter()
    var = variant(name)
    bt = cfg.backtest
    engine_cfg = bt.engine_config()
    with tempfile.TemporaryDirectory(prefix="ive_gen_") as tmp:
        root = Path(tmp)
        run_simulation(root, seed=seed, scenario="baseline", config=var.sim(cfg.base_sim()))
        if var.rename_sectors:
            _rename_sectors(root)
        market, report = load_market_data(root)
        fair, events = read_truth(root)
        days = business_dates(market)
        grid = days[SHORT_HISTORY_FIRST::SHORT_HISTORY_STEP]
        if var.grid and var.history_days is not None:
            parts = []
            for i in range(SHORT_HISTORY_FIRST, len(days), SHORT_HISTORY_STEP):
                cut = _cut(market, days, i, var.history_days)
                n_days = len(business_dates(cut))
                parts.append(
                    walk_forward(
                        cut,
                        engine_cfg,
                        METHODS,
                        n_days - 1,
                        bt.report_levels,
                        fair,
                        value_methods=(MODEL,),
                    )
                )
            wf = _concat(parts)
        elif var.grid:
            full = walk_forward(
                market,
                engine_cfg,
                METHODS,
                SHORT_HISTORY_FIRST,
                bt.report_levels,
                fair,
                value_methods=(MODEL,),
            )
            keep = set(grid)
            wf = WalkForward(
                tuple(grid),
                full.levels,
                full.report_levels,
                _on_days(full.holdouts, keep),
                _on_days(full.values, keep),
            )
        else:
            wf = walk_forward(
                market,
                engine_cfg,
                METHODS,
                bt.start_day,
                bt.report_levels,
                fair,
                value_methods=(MODEL,),
            )
    reprice = repricing_rows(wf, events, market, days, seed) if var.repricings else []
    return {
        "variant": name,
        "seed": seed,
        "walk": wf,
        "repricings": reprice,
        "days": days,
        "bonds": len(market.bonds),
        "issuers": int(market.bonds["issuer_id"].nunique()),
        "sectors": sorted(market.bonds["sector"].unique().tolist()),
        "trades": len(market.trades),
        "quarantined": report.quarantined_count,
        **_market_facts(market),
        "seconds": time.perf_counter() - t0,
    }


def repricing_rows(
    wf: WalkForward, events: pd.DataFrame, market: MarketData, days: list[Any], seed: int
) -> list[dict[str, Any]]:
    """Per issuer_repricing event and offset: error and 90% fair coverage of the issuer's live
    hier valuations, and the business days from the event to the issuer's first trade."""
    ev = events[events["event_type"] == "issuer_repricing"]
    v = wf.values
    if ev.empty or v.empty:
        return []
    v = v[v["method"] == MODEL]
    issuer_of = market.bonds.set_index("isin")["issuer_id"]
    v_issuer = v["isin"].map(issuer_of)
    v_day = pd.to_datetime(v["asof"]).dt.date
    trade_day = pd.to_datetime(market.trades["trade_date"]).dt.date
    trade_issuer = market.trades["isin"].map(issuer_of)
    index = {d: i for i, d in enumerate(days)}
    t_days = [index[d] for d in trade_day.tolist() if d in index]
    t_issuers = [
        str(x) for x, d in zip(trade_issuer.tolist(), trade_day.tolist(), strict=True) if d in index
    ]
    rows: list[dict[str, Any]] = []
    for e_date, e_issuer, e_value in zip(
        ev["date"].tolist(), ev["issuer_id"].astype(str).tolist(), ev["value"].tolist(), strict=True
    ):
        i0 = index[e_date]
        traded = sorted(
            t for t, k in zip(t_days, t_issuers, strict=True) if k == e_issuer and t >= i0
        )
        first = traded[0] - i0 if traded else np.nan
        for off in EVENT_OFFSETS:
            if i0 + off >= len(days):
                continue
            sel = (v_issuer == e_issuer).to_numpy() & (v_day == days[i0 + off]).to_numpy()
            err = (v.loc[sel, "spread"] - v.loc[sel, "fair_spread"]).abs().to_numpy() * 1e4
            cov = v.loc[sel, "fair_cov_90"].to_numpy(dtype=np.float64)
            rows.append(
                {
                    "seed": seed,
                    "event_date": str(e_date),
                    "issuer_id": e_issuer,
                    "move_bp": round(float(e_value) * 1e4, 1),
                    "first_trade_offset": first,
                    "trades_by_offset": sum(1 for t in traded if t - i0 <= off),
                    "offset": off,
                    "bonds": int(sel.sum()),
                    "fair_mae_bp": float(np.nanmean(err)) if err.size else np.nan,
                    "fair_cov90": float(np.nanmean(cov)) if np.isfinite(cov).any() else np.nan,
                }
            )
    return rows


def _market_facts(market: MarketData) -> dict[str, float]:
    """What the variant changed, measured on the generated input: mean risk-free yield at the
    shortest and longest quoted tenor, mean rating ordinal and bond conventions."""
    q = market.riskfree_quotes
    short = q[q["tenor_years"] == q["tenor_years"].min()]["yield"].mean()
    long_ = q[q["tenor_years"] == q["tenor_years"].max()]["yield"].mean()
    b = market.bonds
    ra = market.rating_actions
    first = ra.sort_values("effective_date", kind="stable").groupby("issuer_id").head(1)
    return {
        "rf_short_mean": float(short),
        "rf_long_mean": float(long_),
        "initial_rating_ordinal_mean": float(first["rating_ordinal"].mean()),
        "share_semiannual": float((b["coupon_freq"] == 2).mean()),
        "share_30_360": float(b["day_count"].isin(["30/360", "30E/360"]).mean()),
    }


def _run_one_args(args: tuple[str, int, GenConfig]) -> dict[str, Any]:
    return run_one(*args)


def _prefixed(frame: pd.DataFrame, seed: int) -> pd.DataFrame:
    if frame.empty:
        return frame
    out = frame.copy()
    out["isin"] = f"{seed}:" + out["isin"].astype(str)
    if "issuer_id" in out.columns:
        out["issuer_id"] = f"{seed}:" + out["issuer_id"].astype(str)
    return out


NO_EVENTS = pd.DataFrame(
    {
        c: pd.Series(dtype=object)
        for c in ("date", "event_type", "issuer_id", "isin", "trade_id", "value")
    }
)
"""Event studies are not part of this study (the variants share the baseline events)."""


def pool_seeds(runs: list[dict[str, Any]], cfg: GenConfig) -> dict[str, pd.DataFrame]:
    """Evaluate the seeds of one variant together (ISINs prefixed with the seed)."""
    walks = []
    for r in runs:
        w: WalkForward = r["walk"]
        walks.append(
            WalkForward(
                w.days,
                w.levels,
                w.report_levels,
                _prefixed(w.holdouts, r["seed"]),
                _prefixed(w.values, r["seed"]),
            )
        )
    wf = _concat(walks)
    all_days = sorted({d for r in runs for d in r["days"]})
    return evaluate(wf, NO_EVENTS, all_days, METHODS, cfg.backtest)


def _mae(tables: dict[str, pd.DataFrame], method: str) -> float:
    acc = tables["accuracy_holdout"]
    r = acc[(acc["method"] == method) & (acc["dimension"] == "all")]
    return float(r["mae_bp"].iloc[0]) if len(r) else np.nan


def _dm_p(tables: dict[str, pd.DataFrame], base: str) -> float:
    c = tables["comparisons"]
    r = c[(c["target"] == "holdout") & (c["baseline"] == base)] if len(c) else c
    return float(r["dm_p"].iloc[0]) if len(r) and "dm_p" in r.columns else np.nan


def summary_row(name: str, runs: list[dict[str, Any]], tables: dict[str, pd.DataFrame]) -> dict:
    """One row of the summary table for a variant (pooled over its seeds)."""
    head = headline(tables)
    h = pd.concat([r["walk"].holdouts for r in runs], ignore_index=True)
    hh = h[h["method"] == MODEL] if not h.empty else h
    finite90 = (
        np.isfinite(hh["spread_lo_90"].to_numpy(dtype=np.float64)) if len(hh) else np.array([])
    )
    return {
        "variant": name,
        "group": variant(name).group,
        "seeds": len(runs),
        "bonds_mean": float(np.mean([r["bonds"] for r in runs])),
        **{
            k: float(np.mean([r[k] for r in runs]))
            for k in (
                "rf_short_mean",
                "rf_long_mean",
                "initial_rating_ordinal_mean",
                "share_semiannual",
                "share_30_360",
            )
        },
        "trades_mean": float(np.mean([r["trades"] for r in runs])),
        "holdouts_hier": len(hh),
        "live_valuations_hier": int(
            sum(int((r["walk"].values["method"] == MODEL).sum()) for r in runs)
        ),
        "holdouts_with_interval90": int(finite90.sum()),
        "mae_hier_bp": _mae(tables, MODEL),
        "mae_last_spread_bp": _mae(tables, "last_spread"),
        "mae_matrix_bp": _mae(tables, "matrix"),
        "dm_p_vs_last_spread": _dm_p(tables, "last_spread"),
        "dm_p_vs_matrix": _dm_p(tables, "matrix"),
        "cov90": head["cov90"],
        "cov90_boot_lo": head["cov90_boot_lo"],
        "cov90_boot_hi": head["cov90_boot_hi"],
        "cov90_illiquid": head["cov90[illiquid]"],
        "cov90_illiquid_n": head["cov90[illiquid]_n"],
        "cov90_illiquid_boot_lo": head["cov90[illiquid]_boot_lo"],
        "cov90_illiquid_boot_hi": head["cov90[illiquid]_boot_hi"],
        "holdout_width90_spread_bp_mean": head.get("holdout_width90_spread_bp_mean", np.nan),
        "live_width90_spread_bp_mean": head["live_width90_spread_bp_mean"],
        "fair_mae_hier_bp": head["mae_fair_bp"],
        "fair_cov90": head["fair_cov90"],
        "seconds": float(sum(r["seconds"] for r in runs)),
    }


def seed_row(r: dict[str, Any], cfg: GenConfig) -> dict[str, Any]:
    """Per-seed headline (each seed evaluated on its own)."""
    tables = pool_seeds([r], cfg)
    head = headline(tables)
    return {
        "variant": r["variant"],
        "seed": r["seed"],
        "bonds": r["bonds"],
        "issuers": r["issuers"],
        "trades": r["trades"],
        "quarantined": r["quarantined"],
        "mae_hier_bp": _mae(tables, MODEL),
        "mae_last_spread_bp": _mae(tables, "last_spread"),
        "mae_matrix_bp": _mae(tables, "matrix"),
        "cov90": head["cov90"],
        "cov90_boot_lo": head["cov90_boot_lo"],
        "cov90_boot_hi": head["cov90_boot_hi"],
        "cov90_illiquid": head["cov90[illiquid]"],
        "cov90_illiquid_n": head["cov90[illiquid]_n"],
        "live_width90_spread_bp_mean": head["live_width90_spread_bp_mean"],
        "seconds": r["seconds"],
    }


def calib_source_counts(name: str, runs: list[dict[str, Any]]) -> pd.DataFrame:
    """Rung of the calibration ladder used at 90%, over hier hold-outs (pooled seeds)."""
    h = pd.concat([r["walk"].holdouts for r in runs], ignore_index=True)
    if h.empty or "calib_source" not in h.columns:
        return pd.DataFrame(columns=["variant", "calib_source", "count", "share"])
    s = h.loc[h["method"] == MODEL, "calib_source"].fillna("none").astype(str)
    c = s.value_counts().sort_index()
    return pd.DataFrame(
        {
            "variant": name,
            "calib_source": c.index,
            "count": c.to_numpy(),
            "share": c.to_numpy() / max(1, len(s)),
        }
    )


def flag_counts(name: str, tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Flags on hier's live valuations (pooled seeds)."""
    f = tables["flags"]
    if f.empty:
        return pd.DataFrame(columns=["variant", "flag", "count"])
    f = f[(f["method"] == MODEL) & (f["count"] > 0)]
    return pd.DataFrame({"variant": name, "flag": f["flag"], "count": f["count"].astype(int)})


def run_study(
    out_dir: str | Path,
    cfg: GenConfig | None = None,
    jobs: int = 1,
    progress: Callable[[str], None] | None = None,
) -> dict[str, pd.DataFrame]:
    """Run every (variant, seed), pool seeds per variant and write the study tables."""
    cfg = cfg or GenConfig()
    out = Path(out_dir)
    say = progress or (lambda _m: None)
    args = [(name, seed, cfg) for name in cfg.variants for seed in cfg.seeds]
    results: list[dict[str, Any]] = []
    if jobs <= 1:
        for a in args:
            results.append(run_one(*a))
            say(f"{a[0]}/seed{a[1]}: {results[-1]['seconds']:.1f} s")
    else:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=jobs, mp_context=ctx) as pool:
            for a, res in zip(args, pool.map(_run_one_args, args), strict=True):
                results.append(res)
                say(f"{a[0]}/seed{a[1]}: {res['seconds']:.1f} s")
    summary, seeds, sources, flags = [], [], [], []
    reprice = [row for r in results for row in r["repricings"]]
    for name in cfg.variants:
        runs = [r for r in results if r["variant"] == name]
        tables = pool_seeds(runs, cfg)
        summary.append(summary_row(name, runs, tables))
        seeds += [seed_row(r, cfg) for r in runs]
        sources.append(calib_source_counts(name, runs))
        flags.append(flag_counts(name, tables))
    frames = {
        "summary": pd.DataFrame(summary),
        "seeds": pd.DataFrame(seeds),
        "calib_sources": pd.concat(sources, ignore_index=True),
        "flags": pd.concat(flags, ignore_index=True),
        "variants": pd.DataFrame(
            [
                {
                    "variant": v.name,
                    "group": v.group,
                    "description": v.description,
                    "sectors": ";".join(
                        next(r["sectors"] for r in results if r["variant"] == v.name)
                    ),
                }
                for v in VARIANTS
                if v.name in cfg.variants
            ]
        ),
    }
    if reprice:
        frames["repricing_events"] = pd.DataFrame(reprice)
    for k, f in frames.items():
        write_csv(out / f"{k}.csv", f)
    write_json(
        out / "study.json",
        {
            "seeds": list(cfg.seeds),
            "variants": list(cfg.variants),
            "methods": list(METHODS),
            "start_day": cfg.backtest.start_day,
            "short_history_days": SHORT_HISTORY_DAYS,
            "bootstrap_reps": cfg.backtest.bootstrap_reps,
            "engine_config": "EngineConfig() defaults plus the backtest level grid",
            "seconds": {f"{r['variant']}/seed{r['seed']}": r["seconds"] for r in results},
        },
    )
    return frames
