"""Prediction intervals in spread, yield and price, and confidence grades.

For a bond with point spread s_hat, scale sigma_hat, calibrated quantile q at a level and stress
factor m_t (1 without the volatility filter):

    spread interval  [s_hat - q sigma_hat m_t, s_hat + q sigma_hat m_t]
    eay              = curve_eay(tenor) + spread
    yield            = f ((1 + eay)^(1/f) - 1)            (the bond's own compounding f)
    price interval   [P(y_hi), P(y_lo)]                    (clean, bondmath)

Each map is strictly increasing (spread -> eay -> yield) or strictly decreasing (yield -> price), so
a spread lies in the spread interval exactly when its yield lies in the yield interval and exactly
when its price lies in the price interval: coverage transfers without loss.

A spread bound with curve_eay + bound <= -1 has no yield (the effective annual yield must exceed
-100%): its yield and price bounds are NaN and the bond gets INTERVAL_BOUND_INVALID.

Grade from the half-width of the ``grade_level`` yield interval: A, B, C up to the configured bp
thresholds, D above them or when no finite interval exists.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from ivengine import flags as fl
from ivengine.bondmath import FlowMatrix, batch_clean_price
from ivengine.config import UncertaintyConfig
from ivengine.uncertainty.calibration import Calibration
from ivengine.uncertainty.conformal import staleness_group

FloatArray = NDArray[np.float64]
GRADES = ("A", "B", "C", "D")


def level_tag(level: float) -> str:
    return f"{round(level * 100):d}"


def yield_from_spread(spread: FloatArray, curve_eay: FloatArray, freq: FloatArray) -> FloatArray:
    eay = curve_eay + spread
    # np.where evaluates both branches: log1p(-1) would warn about a division by zero.
    with np.errstate(invalid="ignore", divide="ignore"):
        out: FloatArray = np.where(eay > -1.0, freq * np.expm1(np.log1p(eay) / freq), np.nan)
    return out


def interval_block(
    spread: FloatArray,
    sigma_hat: FloatArray,
    staleness: FloatArray,
    curve_eay: FloatArray,
    freq: FloatArray,
    fm: FlowMatrix | None,
    calibration: Calibration,
    cfg: UncertaintyConfig,
) -> tuple[dict[str, object], list[set[str]]]:
    """Interval columns per level plus calibration metadata and grade, and per-bond flags."""
    n = len(spread)
    groups = staleness_group(staleness, cfg.staleness_edges)
    cols: dict[str, object] = {
        "calib_group": groups,
        "calib_source": np.empty(n, dtype=object),
        "calib_n": np.zeros(n, dtype=np.int64),
    }
    flag_sets: list[set[str]] = [set() for _ in range(n)]
    q = np.full((n, len(calibration.levels)), np.nan)
    alphas = np.full((n, len(calibration.levels)), np.nan)
    for i, g in enumerate(groups):
        gc = calibration.groups[str(g)]
        q[i] = gc.quantiles
        alphas[i] = gc.alphas
        cols["calib_n"][i] = gc.n  # type: ignore[index]
        cols["calib_source"][i] = gc.ref_source  # type: ignore[index]
        flag_sets[i] |= gc.flags
    valid = np.isfinite(spread) & np.isfinite(sigma_hat)
    grade_idx = (
        calibration.levels.index(cfg.grade_level) if cfg.grade_level in calibration.levels else -1
    )
    half_width_bp = np.full(n, np.nan)
    for j, level in enumerate(calibration.levels):
        tag = level_tag(level)
        width = q[:, j] * sigma_hat * calibration.scale
        ok = valid & np.isfinite(width)
        lo = np.where(ok, spread - width, np.nan)
        hi = np.where(ok, spread + width, np.nan)
        y_lo = yield_from_spread(lo, curve_eay, freq)
        y_hi = yield_from_spread(hi, curve_eay, freq)
        # A finite spread bound whose effective annual yield is at or below -1 has no yield or
        # price: say so instead of leaving a silent NaN.
        out_of_domain = np.isfinite(curve_eay) & (
            (np.isfinite(lo) & ~np.isfinite(y_lo)) | (np.isfinite(hi) & ~np.isfinite(y_hi))
        )
        for bad in np.flatnonzero(out_of_domain).tolist():
            flag_sets[bad].add(fl.INTERVAL_BOUND_INVALID)
        cols[f"spread_lo_{tag}"] = lo
        cols[f"spread_hi_{tag}"] = hi
        cols[f"yield_lo_{tag}"] = y_lo
        cols[f"yield_hi_{tag}"] = y_hi
        if fm is not None and n:
            p_hi = np.where(
                np.isfinite(y_lo),
                batch_clean_price(fm, np.where(np.isfinite(y_lo), y_lo, 0.0)),
                np.nan,
            )
            p_lo = np.where(
                np.isfinite(y_hi),
                batch_clean_price(fm, np.where(np.isfinite(y_hi), y_hi, 0.0)),
                np.nan,
            )
        else:
            p_lo = p_hi = np.full(n, np.nan)
        cols[f"price_lo_{tag}"] = p_lo
        cols[f"price_hi_{tag}"] = p_hi
        cols[f"alpha_eff_{tag}"] = alphas[:, j]
        if j == grade_idx:
            half_width_bp = (y_hi - y_lo) / 2.0 * 1e4
    grades = np.full(n, "D", dtype=object)
    for t, g in zip(cfg.grade_thresholds_bp, GRADES, strict=False):
        pick = np.isfinite(half_width_bp) & (half_width_bp <= t) & (grades == "D")
        grades[pick] = g
    for i in range(n):
        if fl.INSUFFICIENT_CALIBRATION in flag_sets[i]:
            grades[i] = "D"
    cols["yield_half_width_bp"] = half_width_bp
    cols["grade"] = grades
    return cols, flag_sets
