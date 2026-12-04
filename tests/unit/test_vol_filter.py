"""Volatility-filtered conformal: the stress factor and its effect on coverage."""

from __future__ import annotations

import dataclasses
import datetime as dt
import math

import numpy as np
import pytest
from scipy.stats import chi2  # type: ignore[import-untyped]

from ivengine.config import UncertaintyConfig
from ivengine.uncertainty.calibration import Calibrator
from ivengine.uncertainty.conformal import wilson_interval
from ivengine.uncertainty.volatility import (
    CHI2_1_MEDIAN,
    StressFactor,
    daily_variance,
    ewma_update,
)

PER_DAY = 30


def _days(n: int, start: dt.date = dt.date(2024, 1, 1)) -> list[int]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.toordinal())
        d += dt.timedelta(days=1)
    return out


def _stream(
    days: list[int], shift_at: int, seed: int, factor: float = 2.0
) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    rng = np.random.default_rng(seed)
    out = {}
    for i, d in enumerate(days):
        scale = 1.0 if i < shift_at else factor
        out[d] = (
            np.array(["<=5"] * PER_DAY, dtype=object),
            np.abs(rng.standard_normal(PER_DAY)) * scale,
        )
    return out


def _coverage(
    stream: dict[int, tuple[np.ndarray, np.ndarray]],
    days: list[int],
    vol_filter: bool,
    lo: int,
    hi: int,
) -> tuple[int, int]:
    """Hits and count at 90% over days[lo:hi], intervals q * m_t on the raw scores."""
    cfg = dataclasses.replace(UncertaintyConfig(), mondrian=False, vol_filter=vol_filter)
    cal = Calibrator(cfg, lambda: days, lambda k: stream[k])
    level = cal.levels.index(0.9)
    k = n = 0
    for d in days[lo:hi]:
        c = cal.calibration_at(d)
        q = c.groups["<=5"].quantiles[level] * c.scale
        k += int(np.sum(stream[d][1] <= q))
        n += len(stream[d][1])
    return k, n


def _near_nominal(k: int, n: int, nominal: float = 0.9) -> bool:
    lo, hi = wilson_interval(k, n)
    return lo <= nominal <= hi or abs(k / n - nominal) <= 0.02


# --- primitives ---------------------------------------------------------------------------------


def test_chi_square_median_constant_matches_scipy() -> None:
    assert abs(CHI2_1_MEDIAN - float(chi2.ppf(0.5, 1))) <= 1e-12 * CHI2_1_MEDIAN


def test_daily_variance_is_median_of_squares_over_chi_square_median() -> None:
    z = np.array([0.1, 0.5, 1.0, 2.0, 3.0, np.nan])
    assert daily_variance(z, 5) == pytest.approx(1.0 / CHI2_1_MEDIAN)
    assert math.isnan(daily_variance(z, 6))  # only 5 finite scores


def test_daily_variance_estimates_the_squared_scale_of_gaussian_scores() -> None:
    rng = np.random.default_rng(0)
    z = np.abs(rng.standard_normal(200_000)) * 1.7
    assert daily_variance(z, 5) == pytest.approx(1.7**2, rel=0.02)


def test_stress_factor_recursion_by_hand() -> None:
    days = _days(4)
    # window of 2 business days: days 0 and 1 are the initial window, then EWMA.
    scores = {
        days[0]: np.full(5, 1.0),  # v = 1 / c
        days[1]: np.full(5, 2.0),  # v = 4 / c
        days[2]: np.full(4, 9.0),  # 4 scores < 5: carried forward
        days[3]: np.full(5, 3.0),  # v = 9 / c
    }
    sf = StressFactor(0.94, 5, 2, lambda: days, lambda k: scores[k])
    c = CHI2_1_MEDIAN
    assert sf.m2_at(days[0]) == 1.0  # nothing before the first day
    assert sf.m2_at(days[1]) == pytest.approx(1 / c)
    init = (1 / c + 4 / c) / 2
    assert sf.m2_at(days[2]) == pytest.approx(init)
    assert sf.m2_at(days[3]) == pytest.approx(init)  # day 2 carried forward
    assert sf.m2_at(days[3] + 1) == pytest.approx(ewma_update(init, 9 / c, 0.94))
    assert sf.at(days[3] + 1) == pytest.approx(math.sqrt(0.94 * init + 0.06 * 9 / c))


# --- coverage -----------------------------------------------------------------------------------


def test_filtered_coverage_recovers_within_15_days_after_scale_doubles_unfiltered_does_not() -> (
    None
):
    """Scale doubles at day 100; coverage on days 15-29 after the shift, pooled over 20 streams.

    Criterion (as in the backtest acceptance): within the Wilson interval of 90% or within 2
    points. The filtered version overshoots slightly after recovering (the EWMA lags, so the first
    post-shift days enter the window with inflated devolatilised scores); see methodology 13.5.
    """
    days = _days(130)
    kf = ku = n = 0
    for seed in range(20):
        stream = _stream(days, 100, seed)
        a, m = _coverage(stream, days, True, 115, 130)
        b, _ = _coverage(stream, days, False, 115, 130)
        kf, ku, n = kf + a, ku + b, n + m
    assert _near_nominal(kf, n)
    assert kf / n >= 0.9  # recovered (it overshoots slightly, it does not fall short)
    assert not _near_nominal(ku, n)
    assert ku / n < 0.85


def test_filtered_and_unfiltered_agree_on_a_stationary_stream() -> None:
    days = _days(260)
    stream = _stream(days, 10**9, seed=11)
    kf, n = _coverage(stream, days, True, 61, 260)
    ku, _ = _coverage(stream, days, False, 61, 260)
    assert abs(kf / n - ku / n) <= 0.01
    assert _near_nominal(kf, n)
    assert _near_nominal(ku, n)


def test_stress_factor_does_not_look_ahead() -> None:
    days = _days(120)
    stream = _stream(days, 60, seed=5)
    t = days[90]
    altered = dict(stream)
    for d in days[90:]:
        altered[d] = (stream[d][0], stream[d][1] * 50.0)
    cfg = UncertaintyConfig()
    a = Calibrator(cfg, lambda: days, lambda k: stream[k])
    b = Calibrator(cfg, lambda: days, lambda k: altered[k])
    assert a.scale_at(t) == b.scale_at(t)
    ca, cb = a.calibration_at(t), b.calibration_at(t)
    assert ca.scale == cb.scale
    for g in ca.groups:
        np.testing.assert_array_equal(ca.groups[g].quantiles, cb.groups[g].quantiles)
    assert a.scale_at(days[91]) != b.scale_at(days[91])  # day t itself enters the next day


def test_stress_factor_is_deterministic() -> None:
    days = _days(150)
    stream = _stream(days, 70, seed=9)
    runs = []
    for _ in range(2):
        sf = StressFactor(0.94, 5, 60, lambda: days, lambda k: stream[k][1])
        runs.append([sf.m2_at(d) for d in days])
    assert runs[0] == runs[1]
    # Querying out of order gives the same values as querying in order.
    sf = StressFactor(0.94, 5, 60, lambda: days, lambda k: stream[k][1])
    backwards = [sf.m2_at(d) for d in reversed(days)][::-1]
    assert backwards == runs[0]


def test_filter_off_gives_unit_scale() -> None:
    days = _days(80)
    stream = _stream(days, 40, seed=2)
    cfg = dataclasses.replace(UncertaintyConfig(), vol_filter=False)
    cal = Calibrator(cfg, lambda: days, lambda k: stream[k])
    assert cal.calibration_at(days[-1]).scale == 1.0
