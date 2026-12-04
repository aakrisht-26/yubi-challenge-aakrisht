"""Walk-forward evaluation: value and hold-out every business day after a warm-up.

For each method and each business day t from ``start_day`` to the end of the data:

- ``engine.value(t)`` for every live bond (point estimate and intervals), compared with the true
  fair spread when ground truth is supplied;
- ``engine.holdout(t)`` for the bonds that traded on t, compared with the observed trade spread.

Days are processed in date order, so the adaptive alphas (ACI) and the stress factor run
sequentially through the horizon exactly as they would in production. The engine never sees the
truth: it is joined to the engine's output afterwards.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ivengine import engine
from ivengine.config import EngineConfig
from ivengine.data import MarketData
from ivengine.uncertainty.intervals import level_tag

RATING_BUCKETS: tuple[str, ...] = ("AAA", "AA", "A", "BBB", "BB and below", "unrated")


RATING_BANDS: tuple[str, ...] = ("AAA to AA-", "A+ to A-", "BBB+ and below")
"""The level-index rating bands (LevelIndexConfig.band_edges), for reporting."""


def rating_band_label(bucket: str) -> str:
    """Level-index band of a rating bucket ("unrated" stays unrated)."""
    if bucket in ("AAA", "AA"):
        return RATING_BANDS[0]
    if bucket == "A":
        return RATING_BANDS[1]
    if bucket in ("BBB", "BB and below"):
        return RATING_BANDS[2]
    return "unrated"


def rating_bucket(rating: object) -> str:
    """AAA, AA (AA+/AA/AA-), A, BBB, "BB and below" (sub-investment grade and D), "unrated"."""
    if not isinstance(rating, str) or not rating:
        return "unrated"
    base = rating.rstrip("+-")
    return base if base in ("AAA", "AA", "A", "BBB") else "BB and below"


def business_dates(market: MarketData) -> list[dt.date]:
    """The dates of the input's risk-free quotes, ascending: the backtest calendar."""
    q = pd.to_datetime(market.riskfree_quotes["quote_date"]).dt.date
    return sorted(set(q.tolist()))


@dataclass(frozen=True)
class WalkForward:
    days: tuple[dt.date, ...]
    """Evaluation days, ascending."""
    levels: tuple[float, ...]
    """Every level the engine was run with (the calibration-curve grid)."""
    report_levels: tuple[float, ...]
    holdouts: pd.DataFrame
    """One row per method and hold-out observation: errors, scores, spread intervals per level."""
    values: pd.DataFrame
    """One row per method and live bond-day: point spread, truth, widths, fair coverage."""


HOLDOUT_KEEP = (
    "asof",
    "method",
    "isin",
    "issuer_id",
    "calib_group",
    "rating",
    "observed_spread",
    "predicted_spread",
    "error",
    "sigma_hat",
    "score",
    "stress_factor",
    "calib_source",
    "flags",
)


def walk_forward(
    market: MarketData,
    config: EngineConfig,
    methods: tuple[str, ...],
    start_day: int,
    report_levels: tuple[float, ...],
    fair: pd.DataFrame | None = None,
    value_methods: tuple[str, ...] | None = None,
) -> WalkForward:
    """Run value() and holdout() for each method over the business days from ``start_day``.

    ``value_methods`` limits the daily valuation of every live bond (the fair-value metrics) to
    those methods; hold-outs always run for every method. None values every method.
    """
    valued = methods if value_methods is None else value_methods
    all_days = business_dates(market)
    days = tuple(all_days[start_day:])
    levels = tuple(sorted(config.uncertainty.levels))
    tags = [level_tag(lv) for lv in levels]
    rtags = [level_tag(lv) for lv in report_levels]
    fair_by_day: dict[dt.date, pd.Series] = {}
    if fair is not None and not fair.empty:
        f = fair.assign(date=pd.to_datetime(fair["date"]).dt.date)
        for d, g in f.groupby("date", sort=False):
            fair_by_day[pd.Timestamp(str(d)).date()] = g.set_index("isin")["fair_spread"]
    h_parts: list[pd.DataFrame] = []
    v_parts: list[pd.DataFrame] = []
    for method in methods:
        for t in days:
            h = engine.holdout(t, market, config, method)
            if not h.empty:
                keep = [c for c in HOLDOUT_KEEP if c in h.columns]
                bounds = [f"spread_{s}_{tag}" for tag in tags for s in ("lo", "hi")]
                h_parts.append(h[keep + bounds].copy())
            if method not in valued:
                continue
            v = engine.value(t, market, config, method).frame
            if v.empty:
                continue
            truth = fair_by_day.get(t)
            fair_s = (
                v["isin"].map(truth).to_numpy(dtype=np.float64)
                if truth is not None
                else np.full(len(v), np.nan)
            )
            out = pd.DataFrame(
                {
                    "asof": v["asof"],
                    "method": method,
                    "isin": v["isin"],
                    "calib_group": v.get("calib_group", pd.Series(np.nan, index=v.index)),
                    "rating": v["rating"],
                    "grade": v.get("grade", pd.Series(np.nan, index=v.index)),
                    "flags": v["flags"],
                    "spread": v["spread"],
                    "sigma_hat": v["sigma_hat"],
                    "stress_factor": v.get("stress_factor", pd.Series(np.nan, index=v.index)),
                    "fair_spread": fair_s,
                }
            )
            for tag in tags:
                lo = v[f"spread_lo_{tag}"].to_numpy(dtype=np.float64)
                hi = v[f"spread_hi_{tag}"].to_numpy(dtype=np.float64)
                ok = np.isfinite(lo) & np.isfinite(fair_s)
                # 1 covered, 0 missed, NaN when no finite interval or no truth.
                out[f"fair_cov_{tag}"] = np.where(
                    ok, ((fair_s >= lo) & (fair_s <= hi)).astype(np.float64), np.nan
                )
            for tag in rtags:
                out[f"width_spread_bp_{tag}"] = (
                    v[f"spread_hi_{tag}"] - v[f"spread_lo_{tag}"]
                ) * 1e4
                out[f"width_yield_bp_{tag}"] = (v[f"yield_hi_{tag}"] - v[f"yield_lo_{tag}"]) * 1e4
                out[f"width_price_{tag}"] = v[f"price_hi_{tag}"] - v[f"price_lo_{tag}"]
            v_parts.append(out)
    holdouts = pd.concat(h_parts, ignore_index=True) if h_parts else pd.DataFrame()
    values = pd.concat(v_parts, ignore_index=True) if v_parts else pd.DataFrame()
    for frame in (holdouts, values):
        if not frame.empty:
            frame["rating_bucket"] = [rating_bucket(r) for r in frame["rating"]]
            frame["rating_band"] = [rating_band_label(b) for b in frame["rating_bucket"]]
    return WalkForward(days, levels, tuple(report_levels), holdouts, values)
