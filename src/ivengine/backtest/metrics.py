"""Backtest metrics from a walk-forward run.

Units: errors and widths of spreads and yields in basis points, price widths in price points (per
100 face). Hold-out metrics compare with the observed trade spread (the target the intervals are
calibrated for); fair metrics compare with the simulator's true fair spread (reported, not
guaranteed). Rows without a finite interval are excluded from coverage and counted separately.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from typing import Any

import numpy as np
import pandas as pd

from ivengine import flags as fl
from ivengine.backtest.stats import (
    block_bootstrap_mae_diff,
    block_bootstrap_ratio,
    block_indices,
    christoffersen_cc,
    christoffersen_independence,
    day_clustered_coverage_test,
    diebold_mariano,
    kupiec_pof,
    winkler_score,
)
from ivengine.backtest.walkforward import RATING_BANDS, RATING_BUCKETS
from ivengine.uncertainty.conformal import GROUPS, wilson_interval
from ivengine.uncertainty.intervals import level_tag

BP = 1e4
ILLIQUID = (">60", "never")
ILLIQUID_LABEL = "illiquid (>60 and never)"


def _groups(df: pd.DataFrame) -> Iterator[tuple[str, str, pd.DataFrame]]:
    """(dimension, group, rows): all rows, then each staleness group, then each rating bucket."""
    yield "all", "all", df
    for g in GROUPS:
        sub = df[df["calib_group"] == g]
        if len(sub):
            yield "staleness", g, sub
    sub = df[df["calib_group"].isin(ILLIQUID)]
    if len(sub):
        yield "staleness", ILLIQUID_LABEL, sub
    for b in RATING_BUCKETS:
        sub = df[df["rating_bucket"] == b]
        if len(sub):
            yield "rating", b, sub
    if "rating_band" in df:
        for b in RATING_BANDS:
            sub = df[df["rating_band"] == b]
            if len(sub):
                yield "rating band", b, sub


def _by_method(df: pd.DataFrame) -> Iterator[tuple[str, pd.DataFrame]]:
    for m in pd.unique(df["method"]):
        yield str(m), df[df["method"] == m]


def accuracy(df: pd.DataFrame, pred: str, truth: str) -> pd.DataFrame:
    """MAE, median absolute error and RMSE (bp) per method and group, on rows with both values."""
    rows: list[dict[str, Any]] = []
    if df.empty:
        return pd.DataFrame(rows)
    for method, dm in _by_method(df):
        for dim, group, sub in _groups(dm):
            e = (sub[pred] - sub[truth]).to_numpy(dtype=np.float64)
            e = e[np.isfinite(e)] * BP
            rows.append(
                {
                    "method": method,
                    "dimension": dim,
                    "group": group,
                    "n": len(e),
                    "mae_bp": float(np.mean(np.abs(e))) if len(e) else np.nan,
                    "medae_bp": float(np.median(np.abs(e))) if len(e) else np.nan,
                    "rmse_bp": float(np.sqrt(np.mean(e * e))) if len(e) else np.nan,
                }
            )
    return pd.DataFrame(rows)


def _hits(y: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(finite-interval mask, covered mask) for outcomes y."""
    ok = np.isfinite(lo) & np.isfinite(hi) & np.isfinite(y)
    return ok, ok & (y >= lo) & (y <= hi)


def width_stats(widths: np.ndarray) -> tuple[float, float]:
    """(mean, median) of the finite widths; the one place every width summary comes from."""
    w = np.asarray(widths, dtype=np.float64)
    w = w[np.isfinite(w)]
    if len(w) == 0:
        return (np.nan, np.nan)
    return (float(w.mean()), float(np.median(w)))


class DayIndex:
    """Day codes of one method's rows and a fixed set of block-bootstrap day draws.

    Every coverage figure of the method is resampled with the same draws, so the intervals are
    comparable across groups and levels.
    """

    def __init__(self, asof: pd.Series, rng: np.random.Generator, reps: int) -> None:
        codes, uniques = pd.factorize(asof, sort=True)
        self.codes = codes.astype(np.int64)
        self.t = len(uniques)
        self.idx = block_indices(self.t, reps, rng) if self.t else np.zeros((0, 0), np.int64)

    def per_day(self, mask: np.ndarray, codes: np.ndarray) -> np.ndarray:
        out: np.ndarray = np.bincount(codes[mask], minlength=self.t).astype(np.float64)
        return out

    def coverage_stats(
        self, ok: np.ndarray, cov: np.ndarray, codes: np.ndarray, nominal: float
    ) -> dict[str, float]:
        """Day-block bootstrap interval and day-clustered test for sum(cov) / sum(ok)."""
        if self.t == 0 or not ok.any():
            return {"boot_lo": np.nan, "boot_hi": np.nan, "dk_stat": np.nan, "dk_p": np.nan}
        k = self.per_day(cov, codes)
        n = self.per_day(ok, codes)
        lo, hi = block_bootstrap_ratio(k, n, self.idx)
        test = day_clustered_coverage_test(k, n, nominal)
        return {"boot_lo": lo, "boot_hi": hi, "dk_stat": test.statistic, "dk_p": test.p_value}


def holdout_coverage(
    h: pd.DataFrame, levels: tuple[float, ...], rng: np.random.Generator, reps: int
) -> pd.DataFrame:
    """Coverage of the observed trade spread: Wilson 95% interval (independent observations),
    day-block bootstrap 95% interval and day-clustered test (correlated same-day misses), width
    mean and median, and Winkler score (mean)."""
    rows: list[dict[str, Any]] = []
    if h.empty:
        return pd.DataFrame(rows)
    for method, dm in _by_method(h):
        days = DayIndex(dm["asof"], rng, reps)
        dm = dm.assign(_day=days.codes)
        for dim, group, sub in _groups(dm):
            y = sub["observed_spread"].to_numpy(dtype=np.float64)
            codes = sub["_day"].to_numpy(dtype=np.int64)
            for lv in levels:
                tag = level_tag(lv)
                lo = sub[f"spread_lo_{tag}"].to_numpy(dtype=np.float64)
                hi = sub[f"spread_hi_{tag}"].to_numpy(dtype=np.float64)
                ok, cov = _hits(y, lo, hi)
                n, k = int(ok.sum()), int(cov.sum())
                wl, wh = wilson_interval(k, n)
                w_mean, w_median = width_stats((hi - lo)[ok] * BP)
                sources = (
                    sub["calib_source"].value_counts().sort_index()
                    if "calib_source" in sub
                    else pd.Series(dtype=int)
                )
                wink = winkler_score(lo[ok], hi[ok], y[ok], 1.0 - lv) * BP
                rows.append(
                    {
                        "method": method,
                        "dimension": dim,
                        "group": group,
                        "level": lv,
                        "n": n,
                        "n_no_interval": len(sub) - n,
                        "days": len(np.unique(codes[ok])),
                        "hits": k,
                        "coverage": k / n if n else np.nan,
                        "wilson_lo": wl,
                        "wilson_hi": wh,
                        **days.coverage_stats(ok, cov, codes, lv),
                        "width_spread_bp_mean": w_mean,
                        "width_spread_bp_median": w_median,
                        "winkler_bp_mean": float(wink.mean()) if n else np.nan,
                        "calib_sources": ";".join(f"{k}:{int(v)}" for k, v in sources.items()),
                    }
                )
    return pd.DataFrame(rows)


def fair_coverage(
    v: pd.DataFrame,
    levels: tuple[float, ...],
    report_levels: tuple[float, ...],
    rng: np.random.Generator,
    reps: int,
) -> pd.DataFrame:
    """Coverage of the true fair spread for every live bond-day (Wilson, day-block bootstrap,
    day-clustered test), and width mean and median at report levels."""
    rows: list[dict[str, Any]] = []
    if v.empty:
        return pd.DataFrame(rows)
    for method, dm in _by_method(v):
        days = DayIndex(dm["asof"], rng, reps)
        dm = dm.assign(_day=days.codes)
        for dim, group, sub in _groups(dm):
            codes = sub["_day"].to_numpy(dtype=np.int64)
            for lv in levels:
                tag = level_tag(lv)
                c = sub[f"fair_cov_{tag}"].to_numpy(dtype=np.float64)
                ok = np.isfinite(c)
                cov = ok & (np.nan_to_num(c) > 0.5)
                n, k = int(ok.sum()), int(cov.sum())
                wl, wh = wilson_interval(k, n)
                row: dict[str, object] = {
                    "method": method,
                    "dimension": dim,
                    "group": group,
                    "level": lv,
                    "n": n,
                    "days": len(np.unique(codes[ok])),
                    "hits": k,
                    "coverage": k / n if n else np.nan,
                    "wilson_lo": wl,
                    "wilson_hi": wh,
                    **days.coverage_stats(ok, cov, codes, lv),
                }
                if lv in report_levels:
                    for kind, col in (
                        ("spread_bp", f"width_spread_bp_{tag}"),
                        ("yield_bp", f"width_yield_bp_{tag}"),
                        ("price", f"width_price_{tag}"),
                    ):
                        mean, median = width_stats(sub[col].to_numpy(dtype=np.float64))
                        row[f"width_{kind}_mean"] = mean
                        row[f"width_{kind}_median"] = median
                rows.append(row)
    return pd.DataFrame(rows)


def calibration_curve(hc: pd.DataFrame, fc: pd.DataFrame) -> pd.DataFrame:
    """Nominal vs empirical coverage per method over every level (overall rows only)."""
    if hc.empty:
        return pd.DataFrame()
    a = hc[hc["dimension"] == "all"][
        ["method", "level", "n", "hits", "coverage", "wilson_lo", "wilson_hi", "boot_lo", "boot_hi"]
    ].rename(
        columns={
            "n": "holdout_n",
            "hits": "holdout_hits",
            "coverage": "holdout_coverage",
            "wilson_lo": "holdout_wilson_lo",
            "wilson_hi": "holdout_wilson_hi",
            "boot_lo": "holdout_boot_lo",
            "boot_hi": "holdout_boot_hi",
        }
    )
    if fc.empty:
        return a.reset_index(drop=True)
    b = fc[fc["dimension"] == "all"][["method", "level", "n", "coverage"]].rename(
        columns={"n": "fair_n", "coverage": "fair_coverage"}
    )
    return a.merge(b, on=["method", "level"], how="left").reset_index(drop=True)


def interval_tests(h: pd.DataFrame, levels: tuple[float, ...]) -> pd.DataFrame:
    """Kupiec POF, Christoffersen independence and conditional coverage per method and level,
    and the day-clustered coverage test (Kupiec-style, cluster-robust by day).

    The miss sequence is time-ordered (date, then isin) over hold-outs with a finite interval.
    """
    rows: list[dict[str, Any]] = []
    if h.empty:
        return pd.DataFrame(rows)
    for method, dm in _by_method(h):
        s = dm.sort_values(["asof", "isin"], kind="stable")
        y = s["observed_spread"].to_numpy(dtype=np.float64)
        codes, uniques = pd.factorize(s["asof"], sort=True)
        for lv in levels:
            tag = level_tag(lv)
            lo = s[f"spread_lo_{tag}"].to_numpy(dtype=np.float64)
            hi = s[f"spread_hi_{tag}"].to_numpy(dtype=np.float64)
            ok, cov = _hits(y, lo, hi)
            miss = ~cov[ok]
            alpha = 1.0 - lv
            pof = kupiec_pof(int(miss.sum()), len(miss), alpha)
            ind = christoffersen_independence(miss)
            cc = christoffersen_cc(miss, alpha)
            t = len(uniques)
            dk = day_clustered_coverage_test(
                np.bincount(codes[cov], minlength=t).astype(np.float64),
                np.bincount(codes[ok], minlength=t).astype(np.float64),
                lv,
            )
            rows.append(
                {
                    "method": method,
                    "level": lv,
                    "n": len(miss),
                    "misses": int(miss.sum()),
                    "miss_rate": float(miss.mean()) if len(miss) else np.nan,
                    "nominal_miss": alpha,
                    "kupiec_lr": pof.statistic,
                    "kupiec_p": pof.p_value,
                    "christoffersen_ind_lr": ind.statistic,
                    "christoffersen_ind_p": ind.p_value,
                    "christoffersen_cc_lr": cc.statistic,
                    "christoffersen_cc_p": cc.p_value,
                    "dk_stat": dk.statistic,
                    "dk_p": dk.p_value,
                }
            )
    return pd.DataFrame(rows)


def _daily_abs_sums(
    df: pd.DataFrame, model: str, base: str, pred: str, truth: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per day: sum |err| of model and base over rows where both are finite, and the count."""
    key = ["asof", "isin"]
    a = df[df["method"] == model][[*key, pred, truth]]
    b = df[df["method"] == base][[*key, pred]]
    m = a.merge(b, on=key, suffixes=("_a", "_b"))
    ea = (m[f"{pred}_a"] - m[truth]).abs().to_numpy(dtype=np.float64) * BP
    eb = (m[f"{pred}_b"] - m[truth]).abs().to_numpy(dtype=np.float64) * BP
    ok = np.isfinite(ea) & np.isfinite(eb)
    g = pd.DataFrame({"asof": m["asof"].to_numpy()[ok], "a": ea[ok], "b": eb[ok]})
    agg = g.groupby("asof", sort=True).agg(a=("a", "sum"), b=("b", "sum"), n=("a", "size"))
    return (
        agg["a"].to_numpy(dtype=np.float64),
        agg["b"].to_numpy(dtype=np.float64),
        agg["n"].to_numpy(dtype=np.float64),
    )


def comparisons(
    h: pd.DataFrame,
    v: pd.DataFrame,
    model: str,
    baselines: tuple[str, ...],
    rng: np.random.Generator,
    reps: int,
) -> pd.DataFrame:
    """Diebold-Mariano (daily MAE differential, Newey-West) and day-block bootstrap of the MAE
    difference, model minus each baseline. Negative differences favour the model."""
    rows: list[dict[str, Any]] = []
    targets = (
        ("holdout", h, "predicted_spread", "observed_spread"),
        ("fair", v, "spread", "fair_spread"),
    )
    for target, df, pred, truth in targets:
        if df.empty or model not in set(df["method"]):
            continue
        for base in baselines:
            if base not in set(df["method"]):
                continue
            sa, sb, n = _daily_abs_sums(df, model, base, pred, truth)
            d = np.where(n > 0, (sa - sb) / np.maximum(n, 1), np.nan)
            dm = diebold_mariano(d)
            point, lo, hi = block_bootstrap_mae_diff(sa, sb, n, rng, reps)
            rows.append(
                {
                    "target": target,
                    "model": model,
                    "baseline": base,
                    "days": len(n),
                    "n": int(n.sum()),
                    "mae_model_bp": float(sa.sum() / n.sum()) if n.sum() else np.nan,
                    "mae_baseline_bp": float(sb.sum() / n.sum()) if n.sum() else np.nan,
                    "mae_diff_bp": point,
                    "boot_lo_bp": lo,
                    "boot_hi_bp": hi,
                    "dm_mean_daily_diff_bp": dm.mean_diff,
                    "dm_stat": dm.statistic,
                    "dm_p": dm.p_value,
                    "nw_lags": dm.lags,
                }
            )
    return pd.DataFrame(rows)


def daily_series(
    h: pd.DataFrame, v: pd.DataFrame, report_levels: tuple[float, ...], rolling: int
) -> pd.DataFrame:
    """Per method and day: hold-out count, hits and coverage per level, rolling coverage over the
    last ``rolling`` evaluation days (pooled hits / pooled count), MAE and stress factor."""
    if h.empty:
        return pd.DataFrame()
    parts = []
    for method, dm in _by_method(h):
        y = dm["observed_spread"].to_numpy(dtype=np.float64)
        frame = pd.DataFrame({"asof": dm["asof"].to_numpy()})
        frame["abs_err_bp"] = (dm["predicted_spread"] - dm["observed_spread"]).abs().to_numpy() * BP
        for lv in report_levels:
            tag = level_tag(lv)
            ok, cov = _hits(
                y,
                dm[f"spread_lo_{tag}"].to_numpy(dtype=np.float64),
                dm[f"spread_hi_{tag}"].to_numpy(dtype=np.float64),
            )
            frame[f"n_{tag}"] = ok.astype(np.int64)
            frame[f"hits_{tag}"] = cov.astype(np.int64)
        agg = frame.groupby("asof", sort=True).agg(
            n=("abs_err_bp", "size"),
            mae_bp=("abs_err_bp", "mean"),
            **{f"n_{level_tag(lv)}": (f"n_{level_tag(lv)}", "sum") for lv in report_levels},
            **{f"hits_{level_tag(lv)}": (f"hits_{level_tag(lv)}", "sum") for lv in report_levels},
        )
        for lv in report_levels:
            tag = level_tag(lv)
            agg[f"cov_{tag}"] = agg[f"hits_{tag}"] / agg[f"n_{tag}"].where(agg[f"n_{tag}"] > 0)
            rh = agg[f"hits_{tag}"].rolling(rolling, min_periods=1).sum()
            rn = agg[f"n_{tag}"].rolling(rolling, min_periods=1).sum()
            agg[f"roll_cov_{tag}"] = rh / rn.where(rn > 0)
        sf = v[v["method"] == method].groupby("asof", sort=True)["stress_factor"].first()
        agg = agg.join(sf, how="left")
        agg.insert(0, "method", method)
        parts.append(agg.reset_index())
    return pd.concat(parts, ignore_index=True)


def event_windows(
    series: pd.DataFrame,
    events: pd.DataFrame,
    all_days: list[dt.date],
    window: tuple[int, int],
    kinds: tuple[str, ...] = ("rate_shock", "credit_stress"),
) -> pd.DataFrame:
    """The daily series around each market-wide event, by offset in business days."""
    if series.empty or events.empty:
        return pd.DataFrame()
    index = {d: i for i, d in enumerate(all_days)}
    ev = events[events["event_type"].isin(kinds)]
    parts = []
    s = series.assign(day_index=[index.get(d, -1) for d in series["asof"]])
    for _, e in ev.iterrows():
        d0 = pd.Timestamp(e["date"]).date()
        i0 = index.get(d0)
        if i0 is None:
            continue
        sub = s[(s["day_index"] >= i0 + window[0]) & (s["day_index"] <= i0 + window[1])].copy()
        sub.insert(0, "event_type", str(e["event_type"]))
        sub.insert(1, "event_date", d0)
        sub.insert(2, "offset", sub["day_index"] - i0)
        parts.append(sub)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def rating_event_study(
    h: pd.DataFrame,
    events: pd.DataFrame,
    level: float,
    buckets: tuple[int, ...] = (5, 20, 60),
) -> pd.DataFrame:
    """Hold-out coverage and MAE for bonds whose issuer had a rating action, by business days
    since the most recent action (0-5, 6-20, 21-60, none within 60)."""
    if h.empty:
        return pd.DataFrame()
    acts = events[events["event_type"].isin(("rating_downgrade", "rating_upgrade"))]
    by_issuer: dict[str, np.ndarray] = {
        str(k): np.sort(pd.to_datetime(g["date"]).to_numpy(dtype="datetime64[D]"))
        for k, g in acts.groupby("issuer_id")
    }
    tag = level_tag(level)
    labels = [f"0-{buckets[0]}"] + [
        f"{buckets[i] + 1}-{buckets[i + 1]}" for i in range(len(buckets) - 1)
    ]
    rows: list[dict[str, Any]] = []
    for method, dm in _by_method(h):
        asof = pd.to_datetime(dm["asof"]).to_numpy(dtype="datetime64[D]")
        since = np.full(len(dm), np.nan)
        for i, (iss, d) in enumerate(zip(dm["issuer_id"].tolist(), asof, strict=True)):
            dates = by_issuer.get(str(iss))
            if dates is None:
                continue
            j = int(np.searchsorted(dates, d, side="right"))
            if j:
                since[i] = float(np.busday_count(dates[j - 1], d))
        y = dm["observed_spread"].to_numpy(dtype=np.float64)
        ok, cov = _hits(
            y,
            dm[f"spread_lo_{tag}"].to_numpy(dtype=np.float64),
            dm[f"spread_hi_{tag}"].to_numpy(dtype=np.float64),
        )
        err = np.abs((dm["predicted_spread"] - dm["observed_spread"]).to_numpy()) * BP
        edges = [-1, *buckets]
        masks = [(since > edges[i]) & (since <= edges[i + 1]) for i in range(len(buckets))] + [
            ~(since <= buckets[-1])
        ]
        for label, mask in zip([*labels, f"none within {buckets[-1]}"], masks, strict=True):
            n, k = int((ok & mask).sum()), int((cov & mask).sum())
            wl, wh = wilson_interval(k, n)
            e = err[mask & np.isfinite(err)]
            rows.append(
                {
                    "method": method,
                    "since_action_bd": label,
                    "level": level,
                    "n": n,
                    "coverage": k / n if n else np.nan,
                    "wilson_lo": wl,
                    "wilson_hi": wh,
                    "mae_bp": float(e.mean()) if len(e) else np.nan,
                }
            )
    return pd.DataFrame(rows)


def flag_counts(v: pd.DataFrame) -> pd.DataFrame:
    """Rows carrying each flag, per method (count and share of live bond-days)."""
    rows: list[dict[str, Any]] = []
    if v.empty:
        return pd.DataFrame(rows)
    for method, dm in _by_method(v):
        total = len(dm)
        sets = [set(str(f).split("|")) if isinstance(f, str) and f else set() for f in dm["flags"]]
        for flag in fl.ALL_FLAGS:
            c = sum(1 for s in sets if flag in s)
            rows.append({"method": method, "flag": flag, "count": c, "share": c / total})
    return pd.DataFrame(rows)
