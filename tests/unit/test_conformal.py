"""Conformal primitives, calibrator (Mondrian fallback, ACI) and interval mapping."""

from __future__ import annotations

import dataclasses
import datetime as dt
import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.stats import kstest

from ivengine import flags
from ivengine.bondmath import (
    FixedRateBond,
    FlowMatrix,
    batch_clean_price,
    clean_price,
    settled_flows,
)
from ivengine.config import UncertaintyConfig
from ivengine.uncertainty.calibration import Calibrator
from ivengine.uncertainty.conformal import (
    conformal_index,
    conformal_pvalue,
    conformal_quantile,
    nest,
    staleness_group,
    wilson_interval,
)
from ivengine.uncertainty.intervals import yield_from_spread
from strategies import bond_settlements

# --- exact finite-sample quantile ---------------------------------------------------------------


def test_n9_alpha10_gives_the_largest_score() -> None:
    s = np.sort(np.arange(1.0, 10.0))
    assert conformal_index(9, 0.1) == 9  # ceil(10 * 0.9) = 9 despite 0.9 * 10 = 9.000000000000002
    assert conformal_quantile(s, 0.1) == 9.0


def test_n8_alpha10_is_infinite() -> None:
    assert conformal_index(8, 0.1) == 9
    assert conformal_quantile(np.arange(1.0, 9.0), 0.1) == math.inf


def test_ties_and_pvalues_count_scores_at_least_as_large() -> None:
    s = np.array([1.0, 1.0, 1.0, 2.0, 2.0])
    assert conformal_quantile(s, 0.5) == 1.0  # k = ceil(6 * 0.5) = 3
    assert conformal_quantile(s, 0.3) == 2.0  # k = ceil(4.2) = 5
    assert conformal_pvalue(s, 1.0) == pytest.approx(6 / 6)
    assert conformal_pvalue(s, 1.5) == pytest.approx(3 / 6)
    assert conformal_pvalue(s, 9.0) == pytest.approx(1 / 6)


def test_split_conformal_coverage_on_exchangeable_data() -> None:
    # 500 seeded repetitions, n = 24, alpha = 0.1: E[coverage] = k / (n + 1) = 23 / 25 = 0.92,
    # inside [1 - alpha, 1 - alpha + 1 / (n + 1)] = [0.90, 0.94].
    rng = np.random.default_rng(2026)
    n, alpha, n_test, reps = 24, 0.1, 200, 500
    cov = np.empty(reps)
    for r in range(reps):
        cal = np.sort(np.abs(rng.standard_normal(n)))
        q = conformal_quantile(cal, alpha)
        cov[r] = np.mean(np.abs(rng.standard_normal(n_test)) <= q)
    se = cov.std(ddof=1) / math.sqrt(reps)
    assert 1 - alpha - 4 * se <= cov.mean() <= 1 - alpha + 1 / (n + 1) + 4 * se
    assert cov.mean() == pytest.approx(23 / 25, abs=4 * se)


@settings(max_examples=200, deadline=None)
@given(q=st.lists(st.floats(0, 50, allow_nan=False) | st.just(math.inf), min_size=2, max_size=6))
def test_nesting_makes_quantiles_non_decreasing_by_level(q: list[float]) -> None:
    out = nest(np.array(q))
    assert np.all(out[1:] >= out[:-1])
    assert np.all(out >= np.array(q))


def test_staleness_groups() -> None:
    g = staleness_group(np.array([0, 5, 6, 20, 21, 60, 61, np.nan]), (5, 20, 60))
    assert g.tolist() == ["<=5", "<=5", "6-20", "6-20", "21-60", "21-60", ">60", "never"]


def test_wilson_interval_contains_the_proportion() -> None:
    lo, hi = wilson_interval(90, 100)
    assert lo < 0.9 < hi and lo > 0.82 and hi < 0.95
    assert all(math.isnan(x) for x in wilson_interval(0, 0))


def test_pvalues_are_uniform_under_exchangeability() -> None:
    # Marginal uniformity: each p-value uses a fresh exchangeable calibration set.
    rng = np.random.default_rng(7)
    p = np.array(
        [
            conformal_pvalue(np.abs(rng.standard_normal(199)), abs(rng.standard_normal()))
            for _ in range(2000)
        ]
    )
    assert kstest(p, "uniform").pvalue > 0.01
    assert conformal_pvalue(np.abs(rng.standard_normal(199)), 0.0) == 1.0


# --- calibrator ---------------------------------------------------------------------------------


def _days(n: int, start: dt.date = dt.date(2024, 1, 1)) -> list[int]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.toordinal())
        d += dt.timedelta(days=1)
    return out


def _calibrator(cfg: UncertaintyConfig, days: list[int], scores: dict[int, tuple]) -> Calibrator:
    return Calibrator(cfg, lambda: days, lambda k: scores[k])


def test_tiny_calibration_sets_pool_or_go_insufficient_never_fake() -> None:
    days = _days(2)  # 6 pooled scores
    groups = np.array(["<=5", "<=5", "never"], dtype=object)
    scores = {d: (groups, np.array([0.5, 1.0, 1.5])) for d in days}
    cal = _calibrator(UncertaintyConfig(), days, scores).calibration_at(days[-1] + 1)
    for g in cal.groups.values():
        assert flags.GROUP_POOLED in g.flags
        # 6 pooled scores: finite at 50% (k = 4), infinite at 90% (k = 7 > 6)
        assert np.isfinite(g.quantiles[0])
        assert np.isinf(g.quantiles[2]) and flags.INSUFFICIENT_CALIBRATION in g.flags
    empty = _calibrator(UncertaintyConfig(), [], {}).calibration_at(days[0])
    assert all(np.isinf(g.quantiles).all() for g in empty.groups.values())


def test_group_uses_its_own_scores_and_pools_only_levels_it_cannot_certify() -> None:
    days = _days(41)
    rng = np.random.default_rng(1)
    scores = {
        d: (np.array(["<=5"] * 10 + ["never"] * 2, dtype=object), np.abs(rng.standard_normal(12)))
        for d in days
    }
    cal = _calibrator(dataclasses.replace(UncertaintyConfig(), aci=False), days, scores)
    c = cal.calibration_at(days[-1] + 1)  # window: the 40 days before -> 400 and 80 scores
    assert c.groups["<=5"].source == ("<=5",) * 5
    assert flags.GROUP_POOLED not in c.groups["<=5"].flags
    # 80 scores certify up to 95% (k = 77) but not 99% (k = 81 > 80): only that level pools.
    assert c.groups["never"].source == ("never",) * 4 + ("pooled",)
    assert flags.GROUP_POOLED in c.groups["never"].flags
    assert flags.INSUFFICIENT_CALIBRATION not in c.groups["never"].flags


def _stream(days: list[int], shift_at: int, seed: int = 3) -> dict[int, tuple]:
    rng = np.random.default_rng(seed)
    out = {}
    for i, d in enumerate(days):
        scale = 1.0 if i < shift_at else 2.0
        out[d] = (np.array(["<=5"] * 30, dtype=object), np.abs(rng.standard_normal(30)) * scale)
    return out


def test_aci_keeps_long_run_miss_rate_within_the_gibbs_candes_bound() -> None:
    days = _days(600)
    stream = _stream(days, shift_at=300)
    gamma, alpha = 0.05, 0.1
    base = dataclasses.replace(
        UncertaintyConfig(),
        mondrian=False,
        aci_gamma=gamma,
        calib_window_days=60,
        vol_filter=False,  # ACI alone; the filter has its own tests
    )
    aci = _calibrator(base, days, stream)
    plain = _calibrator(dataclasses.replace(base, aci=False), days, stream)
    level = aci.levels.index(0.9)
    miss_aci, miss_plain = [], []
    for d in days[61:]:
        s = stream[d][1]
        miss_aci.append(np.mean(s > aci.calibration_at(d).groups["<=5"].quantiles[level]))
        miss_plain.append(np.mean(s > plain.calibration_at(d).groups["<=5"].quantiles[level]))
    t = len(miss_aci)
    bound = (max(alpha, 1 - alpha) + gamma) / (gamma * t)
    assert abs(np.mean(miss_aci) - alpha) <= bound
    first = slice(300 - 61, 300 - 61 + 20)  # the 20 days right after the scale doubles
    after = slice(300 - 61, 300 - 61 + 60)
    # Plain split under-covers until its 60-day window has refilled with post-shift scores.
    assert np.mean(miss_plain[first]) > alpha + 0.15
    assert np.mean(miss_plain[after]) > alpha + 0.05
    assert np.mean(miss_aci[after]) < np.mean(miss_plain[after])


# --- interval mapping ---------------------------------------------------------------------------


@settings(max_examples=150, deadline=None)
@given(
    case=bond_settlements(),
    spread=st.floats(-0.01, 0.10),
    width=st.floats(0.0, 0.05),
    y_test=st.floats(-0.02, 0.40),
)
def test_yield_inside_interval_exactly_when_price_inside_price_interval(
    case: tuple[FixedRateBond, dt.date], spread: float, width: float, y_test: float
) -> None:
    bond, settlement = case
    flows = settled_flows(bond, settlement)
    if not any(c > 0 and t > 0 for c, t in zip(flows.amounts, flows.times, strict=True)):
        return  # price does not depend on yield
    curve = np.array([0.07])
    f = np.array([float(bond.freq)])
    y_mid = yield_from_spread(np.array([spread]), curve, f)[0]
    y_lo = yield_from_spread(np.array([spread - width]), curve, f)[0]
    y_hi = yield_from_spread(np.array([spread + width]), curve, f)[0]
    fm = FlowMatrix.from_flows([flows])
    p_hi, p_mid, p_lo = (batch_clean_price(fm, np.array([y]))[0] for y in (y_lo, y_mid, y_hi))
    assert p_lo <= p_mid <= p_hi
    p_test = clean_price(bond, settlement, y_test)
    in_yield = y_lo <= y_test <= y_hi
    in_price = p_lo <= p_test <= p_hi
    if abs(y_test - y_lo) > 1e-12 and abs(y_test - y_hi) > 1e-12:
        assert in_yield == in_price
