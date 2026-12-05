"""Valuation run: value every live bond as of a date and write every output file.

Used by ``ivengine value`` (real data: no backtest, no fair values) and by the demo (which adds
the backtest tables, the simulator's fair values and a quote check to the report).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ivengine import __version__, engine
from ivengine.atomic import json_safe, write_atomic, write_json
from ivengine.bench.environment import environment
from ivengine.config import EngineConfig
from ivengine.data import DataQualityReport, MarketData
from ivengine.overrides import config_diff
from ivengine.report.html import FanSeries, ReportContext, build_report
from ivengine.report.outputs import (
    config_hash,
    data_quality_dict,
    data_sha256,
    export_frame,
    num,
    sequential_total,
    valuation_headline,
    write_valuations,
)

FAN_BONDS = 3
FAN_WINDOW_DAYS = 120


def engine_config(
    levels: tuple[float, ...] | None = None, base: EngineConfig | None = None
) -> EngineConfig:
    """``base`` (default: the defaults) with the given interval levels, or its own levels, plus
    the grade level (90%)."""
    cfg = base or EngineConfig()
    u = cfg.uncertainty
    lv = tuple(sorted(set(levels or u.levels) | {u.grade_level}))
    if lv == u.levels:
        return cfg
    return dataclasses.replace(cfg, uncertainty=dataclasses.replace(u, levels=lv))


def market_dates(market: MarketData, asof: dt.date) -> list[dt.date]:
    """Risk-free quote dates on or before ``asof`` (the valuation calendar), ascending."""
    q = pd.to_datetime(market.riskfree_quotes["quote_date"]).dt.date
    return sorted(d for d in set(q.tolist()) if d <= asof)


def fan_bonds(table: pd.DataFrame, n: int = FAN_BONDS, window: int = FAN_WINDOW_DAYS) -> list[str]:
    """The n most stale bonds whose last trade falls inside the chart window (so the chart shows
    the print and the interval widening after it), with a finite valuation."""
    t = table[
        table["staleness_bd"].notna()
        & (table["staleness_bd"] < window)
        & table["clean_price"].notna()
    ]
    t = t.sort_values(["staleness_bd", "isin"], ascending=[False, True], kind="stable")
    return t["isin"].head(n).tolist()


def fan_series(
    market: MarketData,
    cfg: EngineConfig,
    method: str,
    asof: dt.date,
    isins: list[str],
    fair: pd.DataFrame | None = None,
    window: int = FAN_WINDOW_DAYS,
) -> list[FanSeries]:
    """Valuation history of ``isins`` over the last ``window`` calendar dates up to ``asof``."""
    days = market_dates(market, asof)[-window:]
    if not isins or not days:
        return []
    hist: dict[str, dict[str, list[Any]]] = {
        i: {k: [] for k in ("dates", "point", "lo50", "hi50", "lo90", "hi90")} for i in isins
    }
    for d in days:
        f = engine.value(d, market, cfg, method).frame.set_index("isin")
        for i in isins:
            if i not in f.index:
                continue
            r = f.loc[i]
            h = hist[i]
            h["dates"].append(d)
            h["point"].append(num(r["clean_price"]))
            for key, col in (
                ("lo50", "price_lo_50"),
                ("hi50", "price_hi_50"),
                ("lo90", "price_lo_90"),
                ("hi90", "price_hi_90"),
            ):
                h[key].append(num(r[col]) if col in r and pd.notna(r[col]) else np.nan)
    trades = market.trades
    out = []
    last = engine.value(asof, market, cfg, method).frame.set_index("isin")
    for i in isins:
        h = hist[i]
        tr = trades[(trades["isin"] == i)]
        tr_dates = pd.to_datetime(tr["trade_date"]).dt.date
        keep = (tr_dates >= days[0]) & (tr_dates <= asof)
        row = last.loc[i] if i in last.index else None
        info = (
            ""
            if row is None
            else (
                f"{row['rating'] or 'unrated'}, {row['sector']}, {row['tenor_years']:.1f}y, "
                f"last trade {row['last_obs_date']}, staleness {row['staleness_bd']:.0f} bd"
            )
        )
        fs = FanSeries(
            isin=i,
            info=info,
            dates=h["dates"],
            point=h["point"],
            lo50=h["lo50"],
            hi50=h["hi50"],
            lo90=h["lo90"],
            hi90=h["hi90"],
            trade_dates=tr_dates[keep].tolist(),
            trade_prices=tr.loc[keep.to_numpy(), "clean_price"].astype(float).tolist(),
        )
        if fair is not None and len(fair):
            fv = fair[(fair["isin"] == i)]
            fd = pd.to_datetime(fv["date"]).dt.date
            k = (fd >= days[0]) & (fd <= asof)
            fs.fair_dates = fd[k].tolist()
            fs.fair_prices = fv.loc[k.to_numpy(), "fair_clean_price"].astype(float).tolist()
        out.append(fs)
    return out


@dataclass
class ValueResult:
    valuations: engine.Valuations
    table: pd.DataFrame
    summary: dict[str, Any]
    config: EngineConfig
    view: MarketData
    stages: list[tuple[str, float]] = field(default_factory=list)
    quote: dict[str, Any] | None = None


QuoteFn = Callable[[MarketData, EngineConfig, pd.DataFrame], dict[str, Any] | None]


@dataclass
class ValueComputation:
    """The engine work of a valuation run (valuations, fan charts, quote check), without any
    file written. It can be computed in another process and handed to :func:`run_value`."""

    valuations: engine.Valuations
    fans: list[FanSeries]
    quote: dict[str, Any] | None
    stages: list[tuple[str, float]]


def compute_value(
    market: MarketData,
    asof: dt.date,
    method: str = "hier",
    levels: tuple[float, ...] | None = None,
    fair: pd.DataFrame | None = None,
    quote_fn: QuoteFn | None = None,
    base: EngineConfig | None = None,
) -> ValueComputation:
    """Value as of ``asof`` (data dated on or before it only), then the fan-chart histories and
    the optional quote check, each timed."""
    cfg = engine_config(levels, base)
    view = market.as_of(asof)
    t0 = time.perf_counter()
    v = engine.value(asof, view, cfg, method)
    lv = tuple(sorted(cfg.uncertainty.levels))
    table = export_frame(v, lv)
    stages = [("value", time.perf_counter() - t0)]
    t1 = time.perf_counter()
    fans = fan_series(view, cfg, method, asof, fan_bonds(table), fair)
    stages.append(("fan charts", time.perf_counter() - t1))
    quote = None
    if quote_fn is not None:
        t2 = time.perf_counter()
        quote = quote_fn(view, cfg, table)
        stages.append(("check-quote", time.perf_counter() - t2))
    return ValueComputation(v, fans, quote, stages)


def run_value(
    market: MarketData,
    report: DataQualityReport,
    data_dir: Path,
    asof: dt.date,
    out_dir: Path,
    method: str = "hier",
    levels: tuple[float, ...] | None = None,
    fair: pd.DataFrame | None = None,
    backtest: dict[str, pd.DataFrame] | None = None,
    stress_events: pd.DataFrame | None = None,
    quote_fn: QuoteFn | None = None,
    extra_summary: dict[str, Any] | None = None,
    stages: list[tuple[str, float]] | None = None,
    title: str = "IVE valuation report",
    started_at: float | None = None,
    computed: ValueComputation | None = None,
    computed_label: str = "",
    base: EngineConfig | None = None,
) -> ValueResult:
    """Value as of ``asof`` using only data dated on or before it, and write every output.

    ``computed`` is the engine work done elsewhere (the demo computes it in a worker process
    while the backtest runs); its stage names get ``computed_label`` appended."""
    cfg = engine_config(levels, base)
    view = market.as_of(asof)
    if computed is None:
        computed = compute_value(market, asof, method, levels, fair, quote_fn, base)
        label = ""
    else:
        label = computed_label
    v, fans, quote = computed.valuations, computed.fans, computed.quote
    t0 = time.perf_counter()
    lv = tuple(sorted(cfg.uncertainty.levels))
    meta: dict[str, Any] = {
        "data_dir": str(data_dir),
        "data_sha256": data_sha256(data_dir),
        "config_sha256": config_hash(cfg),
        "method": method,
    }
    table = write_valuations(out_dir, v, lv, meta)
    dq = data_quality_dict(report)
    write_json(out_dir / "data_quality.json", dq)
    all_stages = [*(stages or []), *((n + label, s) for n, s in computed.stages)]
    all_stages.append(("write outputs", time.perf_counter() - t0))
    env = environment()
    summary: dict[str, Any] = {
        "asof": str(asof),
        "method": method,
        "levels": list(lv),
        "data_dir": str(data_dir),
        "data_sha256": meta["data_sha256"],
        "config_sha256": meta["config_sha256"],
        "ivengine_version": __version__,
        "valuation": valuation_headline(table),
        "data_quality": {
            k: dq[k]
            for k in (
                "structural_error_count",
                "quarantined_count",
                "quarantined_by_reason",
                "duplicates_removed",
            )
        },
        "environment": env,
        "config_overrides": json_safe(config_diff(base or EngineConfig())),
        **(extra_summary or {}),
    }
    t2 = time.perf_counter()
    run_info = {
        "data": str(data_dir),
        "as of": str(asof),
        "method": method,
        "live bonds": len(table),
        "valued": summary["valuation"]["bonds_valued"],
        "with a 90% interval": summary["valuation"]["bonds_with_interval_90"],
        "data sha256": meta["data_sha256"]["all"][:16] + "...",
        "config sha256": meta["config_sha256"][:16] + "...",
    }
    headline = extra_summary.get("report_headline") if extra_summary else None
    ctx = ReportContext(
        title=title,
        run=run_info,
        stages=all_stages,
        environment=env,
        valuations=table,
        data_quality=dq,
        fans=fans,
        backtest=backtest,
        stress_events=stress_events,
        quote=quote,
        headline=headline,
    )
    page = build_report(ctx)
    write_atomic(out_dir / "report.html", page.encode("utf-8"))
    all_stages.append(("report", time.perf_counter() - t2))
    summary["timings_seconds"] = {name: round(sec, 3) for name, sec in all_stages}
    summary["timings_seconds"]["total"] = round(sequential_total(all_stages), 3)
    if started_at is not None:
        summary["timings_seconds"]["wall_clock"] = round(time.perf_counter() - started_at, 3)
    summary.pop("report_headline", None)
    if quote is not None:
        summary["quote_check"] = quote
    write_json(out_dir / "summary.json", summary)
    return ValueResult(v, table, summary, cfg, view, all_stages, quote)


def quote_check(
    view: MarketData,
    cfg: EngineConfig,
    asof: dt.date,
    isin: str,
    price: float,
    method: str = "hier",
) -> dict[str, Any]:
    """check_quote plus the bond's model price and 90% clean-price range.

    ``view`` should already be ``market.as_of(asof)``.
    """
    q = engine.check_quote(isin, price, asof, view, cfg, method)
    row = engine.value(asof, view, cfg, method).frame.set_index("isin").loc[isin]
    return {
        "isin": q.isin,
        "asof": str(q.asof),
        "clean_price": q.clean_price,
        "quote_spread": q.quote_spread,
        "model_spread": q.model_spread,
        "model_clean_price": num(row["clean_price"]),
        "price_lo_90": num(row.get("price_lo_90", np.nan)),
        "price_hi_90": num(row.get("price_hi_90", np.nan)),
        "sigma_hat": q.sigma_hat,
        "score": q.score,
        "p_value": q.p_value,
        "calib_group": q.calib_group,
        "calib_n": q.calib_n,
        "verdict": q.verdict,
    }
