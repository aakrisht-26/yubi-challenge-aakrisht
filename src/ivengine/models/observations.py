"""Trade-level G-spreads and bond-day observations.

For each trade (settlement = trade date, the documented T+0 simplification):

    y      = yield from the clean price (bondmath batch solver, the bond's own compounding)
    eay    = (1 + y/f)^f - 1
    tau    = (maturity - trade date) / 365  (ACT/365F years)
    spread = eay - curve_eay(trade date)(tau)          (G-spread on an effective-annual basis)

Trades without a usable curve (NO_CURVE) or whose price no valid yield can produce are dropped
and counted. Outlier stage (a): within a bond-day with at least 3 prints, prints further than
``intraday_outlier_bp`` from the notional-weighted median are dropped. The remaining prints are
aggregated to one observation per bond per day: notional-weighted median spread and clean price,
total notional and print count, so a bond that trades many times a day does not dominate.

Every quantity for a trade dated d uses only data dated on or before d (the curve of d, the
rating effective on d), so the table can be built once and filtered by date without lookahead.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from ivengine.bondmath import FixedRateBond, FlowMatrix, batch_yield, settled_flows
from ivengine.bondmath.batch import STATUS_OK
from ivengine.config import ObservationConfig
from ivengine.curves import CurveBook
from ivengine.data import MarketData

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


def weighted_median(values: FloatArray, weights: FloatArray) -> float:
    """Lower weighted median: the smallest value whose cumulative weight reaches half."""
    order = np.argsort(values, kind="stable")
    v = values[order]
    c = np.cumsum(weights[order])
    return float(v[int(np.searchsorted(c, 0.5 * c[-1]))])


def group_weighted_median(groups: IntArray, values: FloatArray, weights: FloatArray) -> FloatArray:
    """Lower weighted median of ``values`` within each group id 0..G-1 (vectorized)."""
    if groups.size == 0:
        return np.zeros(0)
    order = np.lexsort((values, groups))
    g, v, w = groups[order], values[order], weights[order]
    n_groups = int(g.max()) + 1
    total = np.bincount(g, weights=w, minlength=n_groups)
    cum = np.cumsum(w)
    start = np.searchsorted(g, np.arange(n_groups))
    before = np.where(start > 0, cum[np.maximum(start - 1, 0)], 0.0)
    within = cum - before[g]
    reached = within >= 0.5 * total[g] - 1e-12 * total[g]
    first = np.full(n_groups, -1, dtype=np.int64)
    idx = np.flatnonzero(reached)
    gi = g[idx]
    keep = np.r_[True, gi[1:] != gi[:-1]]
    first[gi[keep]] = idx[keep]
    out: FloatArray = v[first]
    return out


@dataclass(frozen=True)
class ObservationSet:
    trades: pd.DataFrame
    """Per trade: trade_id, date, isin, clean_price, notional, yield, eay, tenor, curve_eay,
    spread, status (ok, no_curve, no_yield, intraday_outlier)."""
    obs: pd.DataFrame
    """Per bond-day (sorted by date, isin): date, isin, spread, clean_price, notional,
    n_trades, tenor, spread_dispersion (notional-weighted variance of print spreads)."""


def build_observations(
    market: MarketData,
    curves: CurveBook,
    bonds: dict[str, FixedRateBond],
    config: ObservationConfig,
) -> ObservationSet:
    trades = market.trades
    out = trades[["trade_id", "trade_date", "isin", "clean_price", "notional"]].copy()
    out = out.rename(columns={"trade_date": "date"})
    out["date"] = [d.date() for d in pd.to_datetime(out["date"])]
    n = len(out)
    dates: list[dt.date] = out["date"].tolist()
    isins: list[str] = out["isin"].tolist()
    status = np.array(["ok"] * n, dtype=object)
    tenor = np.array(
        [(bonds[i].maturity_date - d).days / 365.0 for i, d in zip(isins, dates, strict=True)],
        dtype=np.float64,
    )
    curve_eay = np.full(n, np.nan)
    date_arr = np.array(dates, dtype="datetime64[D]")
    for d in sorted(set(dates)):
        rows = np.flatnonzero(date_arr == np.datetime64(d))
        lk = curves.lookup(d)
        if lk.curve is None:
            status[rows] = "no_curve"
        else:
            curve_eay[rows] = lk.curve.eay(tenor[rows])

    idx = np.flatnonzero(status == "ok")
    yields = np.full(n, np.nan)
    if idx.size:
        fm = FlowMatrix.from_flows([settled_flows(bonds[isins[i]], dates[i]) for i in idx])
        res = batch_yield(fm, out["clean_price"].to_numpy(dtype=np.float64)[idx], clean=True)
        good = res.status == STATUS_OK
        yields[idx[good]] = res.yields[good]
        status[idx[~good]] = "no_yield"
    freq = np.array([bonds[i].freq for i in isins], dtype=np.float64)
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        eay = np.expm1(freq * np.log1p(yields / np.maximum(freq, 1.0)))
    # A price so extreme that its effective annual yield is not a finite number above -1 (a
    # yield at the bottom of its domain, or one whose compounding overflows) carries no usable
    # spread: treat it like a price without a yield.
    unusable = (status == "ok") & ~(np.isfinite(eay) & (eay > -1.0))
    status[unusable] = "no_yield"
    eay[unusable] = np.nan
    spread = eay - curve_eay
    notional = out["notional"].to_numpy(dtype=np.float64)
    price = out["clean_price"].to_numpy(dtype=np.float64)

    # Stage (a): within bond-days of 3+ prints, drop prints far from the weighted median.
    ok = np.flatnonzero(status == "ok")
    keys = pd.MultiIndex.from_arrays([date_arr[ok], np.array(isins, dtype=object)[ok]])
    gid, _ = pd.factorize(keys)
    gid = gid.astype(np.int64)
    if ok.size:
        med = group_weighted_median(gid, spread[ok], notional[ok])
        count = np.bincount(gid)
        far = (count[gid] >= 3) & (
            np.abs(spread[ok] - med[gid]) > config.intraday_outlier_bp * 1e-4
        )
        status[ok[far]] = "intraday_outlier"

    out["yield"] = yields
    out["eay"] = eay
    out["tenor"] = tenor
    out["curve_eay"] = curve_eay
    out["spread"] = spread
    out["status"] = status

    clean = np.flatnonzero(status == "ok")
    keys = pd.MultiIndex.from_arrays([date_arr[clean], np.array(isins, dtype=object)[clean]])
    gid, uniq = pd.factorize(keys, sort=True)
    gid = gid.astype(np.int64)
    s, w, p = spread[clean], notional[clean], price[clean]
    n_groups = len(uniq)
    wsum = np.bincount(gid, weights=w, minlength=n_groups)
    mean = np.bincount(gid, weights=w * s, minlength=n_groups) / np.maximum(wsum, 1e-300)
    count = np.bincount(gid, minlength=n_groups)
    disp = np.bincount(gid, weights=w * (s - mean[gid]) ** 2, minlength=n_groups) / np.maximum(
        wsum, 1e-300
    )
    first_row = np.full(n_groups, 0, dtype=np.int64)
    first_row[gid[::-1]] = np.arange(len(gid))[::-1]
    obs = pd.DataFrame(
        {
            "date": [pd.Timestamp(k[0]).date() for k in uniq] if n_groups else [],
            "isin": [k[1] for k in uniq] if n_groups else [],
            "spread": group_weighted_median(gid, s, w),
            "clean_price": group_weighted_median(gid, p, w),
            "notional": wsum,
            "n_trades": count,
            "tenor": tenor[clean][first_row] if n_groups else [],
            "spread_dispersion": np.where(count > 1, disp, np.nan),
        }
    )
    return ObservationSet(out, obs)
