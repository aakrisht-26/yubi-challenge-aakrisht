"""Backtest statistics against hand-computed values."""

from __future__ import annotations

import math

import numpy as np
import pytest

from ivengine.backtest.stats import (
    block_bootstrap_mae_diff,
    christoffersen_cc,
    christoffersen_independence,
    diebold_mariano,
    kupiec_pof,
    newey_west_lags,
    newey_west_variance,
    transition_counts,
    winkler_score,
)
from ivengine.uncertainty.conformal import wilson_interval


def test_wilson_interval_matches_the_textbook_value_for_8_of_10() -> None:
    # p = 0.8, n = 10, z = 1.959964: centre (0.8 + z^2/20) / (1 + z^2/10) = 0.71671,
    # half = z sqrt(0.016 + z^2/400) / (1 + z^2/10) = 0.22654.
    lo, hi = wilson_interval(8, 10)
    assert lo == pytest.approx(0.49016, abs=1e-5)
    assert hi == pytest.approx(0.94332, abs=1e-5)


def test_wilson_interval_at_the_boundaries() -> None:
    lo, hi = wilson_interval(0, 20)
    assert lo == pytest.approx(0.0, abs=1e-12) and 0 < hi < 0.2
    lo, hi = wilson_interval(20, 20)
    assert hi == pytest.approx(1.0) and 0.8 < lo < 1
    assert all(math.isnan(x) for x in wilson_interval(0, 0))


def test_kupiec_lr_by_hand() -> None:
    # 10 misses in 100 at p = 0.05:
    # ll0 = 90 ln 0.95 + 10 ln 0.05 = -4.616396 - 29.957323 = -34.573719
    # ll1 = 90 ln 0.90 + 10 ln 0.10 = -9.482446 - 23.025851 = -32.508297
    # LR = -2 (ll0 - ll1) = 4.130844; for one degree of freedom P(chi2 > x) = erfc(sqrt(x / 2)).
    r = kupiec_pof(10, 100, 0.05)
    assert r.statistic == pytest.approx(4.130844, abs=1e-6)
    assert r.p_value == pytest.approx(math.erfc(math.sqrt(4.130844 / 2)), abs=1e-6)
    assert r.df == 1


def test_kupiec_is_zero_at_the_nominal_rate_and_handles_zero_misses() -> None:
    assert kupiec_pof(10, 100, 0.10).statistic == pytest.approx(0.0, abs=1e-12)
    assert kupiec_pof(10, 100, 0.10).p_value == pytest.approx(1.0)
    # 0 misses in 50 at p = 0.1: LR = -2 * 50 ln 0.9 = 10.536052
    assert kupiec_pof(0, 50, 0.10).statistic == pytest.approx(10.536052, abs=1e-6)
    assert math.isnan(kupiec_pof(0, 0, 0.1).statistic)


def test_christoffersen_independence_by_hand() -> None:
    seq = np.array([0, 0, 1, 1, 0, 1, 0, 0, 0, 1], dtype=bool)
    assert transition_counts(seq) == (3, 3, 2, 1)
    # pi0 = 1/2, pi1 = 1/3, pi = 4/9
    # ll0 = 5 ln(5/9) + 4 ln(4/9) = -6.182654
    # ll1 = 3 ln 0.5 + 3 ln 0.5 + 2 ln(2/3) + ln(1/3) = -6.068426
    r = christoffersen_independence(seq)
    assert r.statistic == pytest.approx(0.228457, abs=1e-6)
    assert r.p_value == pytest.approx(math.erfc(math.sqrt(0.228457 / 2)), abs=1e-6)


def test_christoffersen_detects_clustered_misses_and_cc_adds_pof() -> None:
    clustered = np.array([0] * 45 + [1] * 10 + [0] * 45, dtype=bool)
    r = christoffersen_independence(clustered)
    assert r.p_value < 1e-6
    cc = christoffersen_cc(clustered, 0.1)
    pof = kupiec_pof(10, 100, 0.1)
    assert cc.statistic == pytest.approx(pof.statistic + r.statistic)
    assert cc.df == 2
    # Without any miss the transition matrix has an empty row: undefined, not a fake p-value.
    assert math.isnan(christoffersen_independence(np.zeros(20, dtype=bool)).p_value)


def test_newey_west_lag_rule() -> None:
    assert newey_west_lags(100) == 4
    assert newey_west_lags(190) == 4  # 4 * 1.9^(2/9) = 4.61
    assert newey_west_lags(1000) == 6  # 4 * 10^(2/9) = 6.67


def test_diebold_mariano_on_a_known_series() -> None:
    # d = 1..5, mean 3, e = (-2, -1, 0, 1, 2): g0 = 10/5 = 2, g1 = (2 + 0 + 0 + 2)/5 = 0.8,
    # S(L=1) = 2 + 2 (1 - 1/2) 0.8 = 2.8, DM = 3 / sqrt(2.8 / 5) = 4.008919.
    d = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    assert newey_west_variance(d, 1) == pytest.approx(2.8)
    r = diebold_mariano(d, lags=1)
    assert r.mean_diff == pytest.approx(3.0)
    assert r.statistic == pytest.approx(4.008919, abs=1e-6)
    assert r.p_value == pytest.approx(6.0991e-5, rel=1e-3)
    # Lag 0 is the plain t-statistic with divisor T: 3 / sqrt(2 / 5).
    assert diebold_mariano(d, lags=0).statistic == pytest.approx(3 / math.sqrt(0.4))


def test_diebold_mariano_symmetric_series_has_zero_statistic() -> None:
    r = diebold_mariano(np.array([1.0, -1.0, 2.0, -2.0, 0.5, -0.5]))
    assert r.statistic == pytest.approx(0.0, abs=1e-12)
    assert r.p_value == pytest.approx(1.0)
    assert math.isnan(diebold_mariano(np.array([1.0, 2.0])).statistic)


def test_winkler_score_by_hand() -> None:
    lo, hi = np.array([1.0, 1.0, 1.0]), np.array([3.0, 3.0, 3.0])
    y = np.array([2.0, 0.0, 4.5])
    # inside: width 2; below by 1: 2 + (2/0.1) 1 = 22; above by 1.5: 2 + 20 * 1.5 = 32
    np.testing.assert_allclose(winkler_score(lo, hi, y, 0.1), [2.0, 22.0, 32.0])


def test_block_bootstrap_constant_difference_and_determinism() -> None:
    n = np.array([10.0, 5.0, 8.0, 12.0, 6.0, 9.0, 7.0])
    sb = n * 4.0
    sa = n * 3.0  # MAE difference exactly -1 every day
    point, lo, hi = block_bootstrap_mae_diff(sa, sb, n, np.random.default_rng(1), reps=500)
    assert point == pytest.approx(-1.0)
    assert lo == pytest.approx(-1.0) and hi == pytest.approx(-1.0)
    rng_a, rng_b = np.random.default_rng(7), np.random.default_rng(7)
    noisy = sa + np.array([3.0, -2.0, 5.0, -1.0, 0.0, 2.0, -4.0])
    a = block_bootstrap_mae_diff(noisy, sb, n, rng_a, reps=300)
    b = block_bootstrap_mae_diff(noisy, sb, n, rng_b, reps=300)
    assert a == b
    assert a[1] <= a[0] <= a[2]


def test_block_bootstrap_ratio_constant_ratio_and_indices_shape() -> None:
    from ivengine.backtest.stats import block_bootstrap_ratio, block_indices

    idx = block_indices(10, 200, np.random.default_rng(3))
    assert idx.shape == (200, 10) and idx.min() >= 0 and idx.max() <= 9
    n = np.array([10.0, 20.0, 5.0, 8.0, 12.0, 9.0, 11.0, 7.0, 6.0, 13.0])
    lo, hi = block_bootstrap_ratio(0.9 * n, n, idx)
    assert lo == pytest.approx(0.9) and hi == pytest.approx(0.9)


def test_day_clustered_coverage_test_by_hand() -> None:
    from ivengine.backtest.stats import day_clustered_coverage_test

    # d = k - 0.9 n = (0, -1, +1, 0): mean 0, statistic 0.
    r = day_clustered_coverage_test(
        np.array([9.0, 8.0, 10.0, 9.0]), np.array([10.0, 10.0, 10.0, 10.0]), 0.9, lags=0
    )
    assert r.statistic == pytest.approx(0.0, abs=1e-12)
    # Days without observations are dropped; the rest is the DM form on d_t.
    k, n = np.array([10.0, 0.0, 7.0, 10.0, 6.0]), np.array([10.0, 0.0, 10.0, 10.0, 10.0])
    d = np.array([1.0, -2.0, 1.0, -3.0])
    expected = diebold_mariano(d, lags=1)
    got = day_clustered_coverage_test(k, n, 0.9, lags=1)
    assert got.statistic == pytest.approx(expected.statistic)
    assert got.p_value == pytest.approx(expected.p_value)


def test_clustered_interval_is_wider_than_wilson_when_misses_share_days() -> None:
    """All bonds miss together on 10% of days: Wilson treats 4,000 misses-or-hits as independent,
    the day bootstrap sees about 200 independent days."""
    from ivengine.backtest.stats import block_bootstrap_ratio, block_indices

    rng = np.random.default_rng(11)
    days, per_day = 200, 20
    bad = rng.random(days) < 0.1
    k = np.where(bad, 0.0, per_day * 1.0)
    n = np.full(days, per_day * 1.0)
    w_lo, w_hi = wilson_interval(int(k.sum()), int(n.sum()))
    b_lo, b_hi = block_bootstrap_ratio(k, n, block_indices(days, 2000, rng, block=1))
    assert (b_hi - b_lo) > 3 * (w_hi - w_lo)
