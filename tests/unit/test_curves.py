"""Risk-free curve: exact recovery, robustness to one bad quote, continuity, staleness flags."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from ivengine import flags
from ivengine.config import CurveConfig
from ivengine.curves import CurveBook, fit_curve, loadings
from ivengine.curves.nelson_siegel import _l1_l2

TENORS = np.array([0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 30.0])
CASES = [
    ((0.072, -0.008, 0.004), 2.0),
    ((0.070, 0.010, -0.020), 0.8),
    ((0.075, -0.015, 0.010), 5.0),
]


@pytest.mark.parametrize(("betas", "lam"), CASES)
def test_noiseless_nelson_siegel_quotes_recover_the_parameters(
    betas: tuple[float, float, float], lam: float
) -> None:
    y = loadings(TENORS, (lam,)) @ np.array(betas)
    fit = fit_curve(TENORS, y, CurveConfig())
    assert fit.model == "NS"
    assert fit.lambdas[0] == pytest.approx(lam, rel=1e-6)
    assert np.allclose(fit.betas, betas, atol=1e-7)
    assert fit.rmse_bp < 1e-5


@pytest.mark.parametrize(("betas", "lam"), CASES)
@pytest.mark.parametrize("k", range(len(TENORS)))
@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_one_quote_off_by_100bp_moves_the_curve_under_2bp_at_other_tenors(
    betas: tuple[float, float, float], lam: float, k: int, sign: float
) -> None:
    y = loadings(TENORS, (lam,)) @ np.array(betas)
    clean = fit_curve(TENORS, y, CurveConfig())
    bad = y.copy()
    bad[k] += sign * 0.01
    fit = fit_curve(TENORS, bad, CurveConfig())
    others = np.delete(TENORS, k)
    assert np.max(np.abs(fit.eay(others) - clean.eay(others))) * 1e4 < 2.0
    assert fit.huber_weights[k] == 0.0


def test_bad_quote_with_noise_matches_the_fit_without_that_quote() -> None:
    rng = np.random.default_rng(3)
    y = loadings(TENORS, (2.0,)) @ np.array(CASES[0][0]) + 1e-4 * rng.standard_normal(len(TENORS))
    bad = y.copy()
    bad[5] += 0.01
    with_bad = fit_curve(TENORS, bad, CurveConfig())
    without = fit_curve(np.delete(TENORS, 5), np.delete(y, 5), CurveConfig())
    grid = np.linspace(0.25, 30, 200)
    assert np.max(np.abs(with_bad.eay(grid) - without.eay(grid))) * 1e4 < 0.5


def test_loadings_are_continuous_as_tenor_goes_to_zero() -> None:
    x = np.array([0.0, 1e-12, 1e-8, 1e-6 * (1 - 1e-9), 1e-6 * (1 + 1e-9), 1e-4])
    l1, l2 = _l1_l2(x)
    assert np.all(np.isfinite(l1)) and np.all(np.isfinite(l2))
    assert l1[0] == 1.0 and l2[0] == 0.0
    assert abs(l1[3] - l1[4]) < 1e-12 and abs(l2[3] - l2[4]) < 1e-12
    fit = fit_curve(TENORS, loadings(TENORS, (2.0,)) @ np.array(CASES[0][0]), CurveConfig())
    near = fit.eay(np.array([0.0, 1e-10, 1e-6, 1e-3]))
    # Changes scale with the step (slope of a few hundred bp per year at most), no jump at 0.
    assert abs(near[1] - near[0]) < 1e-11
    assert abs(near[2] - near[0]) < 1e-7
    assert abs(near[3] - near[0]) < 1e-4
    assert near[0] == pytest.approx(fit.betas[0] + fit.betas[1], abs=1e-12)


def test_fit_needs_at_least_three_quotes() -> None:
    with pytest.raises(ValueError, match="at least 3 quotes"):
        fit_curve(np.array([1.0, 2.0]), np.array([0.07, 0.071]), CurveConfig())


def _semi(t: np.ndarray | float) -> np.ndarray:
    """A smooth upward-sloping semiannual curve."""
    return np.asarray(0.065 + 0.008 * (1 - np.exp(-np.asarray(t) / 3.0)))


def _book(dates: list[dt.date], freq: int = 2, tenors: np.ndarray = TENORS) -> CurveBook:
    rows = [
        {
            "quote_date": pd.Timestamp(d),
            "tenor_years": t,
            "yield": float(_semi(t)),
            "compounding_freq": freq,
        }
        for d in dates
        for t in tenors
    ]
    return CurveBook(pd.DataFrame(rows), CurveConfig())


def test_quotes_are_converted_to_effective_annual_before_fitting() -> None:
    book = _book([dt.date(2025, 3, 3)], freq=2)
    fit = book.lookup(dt.date(2025, 3, 3)).curve
    assert fit is not None
    expected = (1 + _semi(TENORS) / 2) ** 2 - 1
    assert np.max(np.abs(fit.eay(TENORS) - expected)) * 1e4 < 0.5
    assert min(fit.huber_weights) > 0.0


def test_genuine_misfit_is_downweighted_but_not_rejected() -> None:
    # A curve rising linearly to 30y is outside the NS family: the 30y quote misfits by about
    # 26 bp. That is model error, not a gross quote error, so it keeps a positive weight.
    y = (1 + (0.07 + 0.001 * TENORS) / 2) ** 2 - 1
    fit = fit_curve(TENORS, y, CurveConfig())
    assert min(fit.huber_weights) > 0.0


def test_curve_staleness_fallback_and_flags() -> None:
    book = _book([dt.date(2025, 3, 3), dt.date(2025, 3, 10)])  # Mondays
    same = book.lookup(dt.date(2025, 3, 3))
    assert same.curve is not None and same.flags == frozenset()
    later = book.lookup(dt.date(2025, 3, 7))  # 4 business days after the quote
    assert later.quote_date == dt.date(2025, 3, 3) and later.flags == {flags.CURVE_STALE}
    edge = book.lookup(dt.date(2025, 3, 17))  # 5 business days after 2025-03-10
    assert edge.quote_date == dt.date(2025, 3, 10) and edge.flags == {flags.CURVE_STALE}
    gone = book.lookup(dt.date(2025, 3, 18))  # 6 business days
    assert gone.curve is None and gone.flags == {flags.NO_CURVE}
    before = book.lookup(dt.date(2025, 2, 28))
    assert before.curve is None and before.flags == {flags.NO_CURVE}


def test_date_with_too_few_quotes_falls_back_to_an_earlier_date() -> None:
    rows = [
        {
            "quote_date": pd.Timestamp("2025-03-03"),
            "tenor_years": t,
            "yield": 0.07,
            "compounding_freq": 2,
        }
        for t in TENORS
    ] + [
        {
            "quote_date": pd.Timestamp("2025-03-04"),
            "tenor_years": t,
            "yield": 0.08,
            "compounding_freq": 2,
        }
        for t in (1.0, 5.0)
    ]
    book = CurveBook(pd.DataFrame(rows), CurveConfig())
    lk = book.lookup(dt.date(2025, 3, 4))
    assert lk.quote_date == dt.date(2025, 3, 3)
    assert lk.flags == {flags.CURVE_STALE}
