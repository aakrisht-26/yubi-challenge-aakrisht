"""Interval bounds outside the yield domain: NaN with INTERVAL_BOUND_INVALID, never a silent NaN."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from ivengine import flags
from ivengine.bondmath import DayCount, FixedRateBond, FlowMatrix, settled_flows
from ivengine.config import UncertaintyConfig
from ivengine.uncertainty.calibration import Calibration, GroupCalibration
from ivengine.uncertainty.conformal import GROUPS
from ivengine.uncertainty.intervals import interval_block, level_tag

CFG = UncertaintyConfig()


def _calibration(q: float) -> Calibration:
    levels = CFG.levels
    groups = {
        g: GroupCalibration(
            group=g,
            source=(g,) * len(levels),
            n=100,
            quantiles=np.full(len(levels), q),
            alphas=np.array([1.0 - x for x in levels]),
            scores=np.linspace(0.0, q, 100),
            flags=frozenset(),
            ref_source=g,
        )
        for g in GROUPS
    }
    return Calibration(key=0, levels=levels, groups=groups, n_pooled=500)


def _block(spread: list[float], sigma: list[float], q: float) -> tuple[dict[str, object], list]:
    t = dt.date(2025, 6, 2)
    bond = FixedRateBond(
        0.08, 2, DayCount.parse("ACT/365F"), dt.date(2022, 1, 15), dt.date(2030, 1, 15)
    )
    n = len(spread)
    fm = FlowMatrix.from_flows([settled_flows(bond, t)] * n)
    return interval_block(
        np.array(spread),
        np.array(sigma),
        np.full(n, 3.0),
        np.full(n, 0.07),
        np.full(n, 2.0),
        fm,
        _calibration(q),
        CFG,
    )


@pytest.mark.filterwarnings("error")
def test_lower_bound_below_minus_100pct_eay_is_flagged_not_silent() -> None:
    # spread 1%, half-width 2 x 1 = 200% at every level: the lower bound's eay is
    # 0.07 + 0.01 - 2 = -1.92, below -100%.
    cols, fl_sets = _block([0.01, 0.01], [1.0, 0.001], q=2.0)
    tag = level_tag(0.9)
    lo = np.asarray(cols[f"spread_lo_{tag}"])
    y_lo = np.asarray(cols[f"yield_lo_{tag}"])
    p_hi = np.asarray(cols[f"price_hi_{tag}"])
    assert np.isfinite(lo[0]) and np.isnan(y_lo[0]) and np.isnan(p_hi[0])
    assert flags.INTERVAL_BOUND_INVALID in fl_sets[0]
    # The other bond's bounds are all finite and carry no such flag.
    assert np.isfinite(y_lo[1]) and np.isfinite(p_hi[1])
    assert flags.INTERVAL_BOUND_INVALID not in fl_sets[1]
    assert np.asarray(cols["grade"])[0] == "D"


@pytest.mark.filterwarnings("error")
def test_bound_exactly_at_minus_100pct_eay_is_flagged() -> None:
    # spread + half-width brings eay to exactly -1: no yield exists there either.
    cols, fl_sets = _block([0.03], [1.1], q=1.0)
    tag = level_tag(0.9)
    assert float(np.asarray(cols[f"spread_lo_{tag}"])[0]) + 0.07 <= -1.0 + 1e-15
    assert flags.INTERVAL_BOUND_INVALID in fl_sets[0]


def test_flag_has_a_plain_english_meaning() -> None:
    assert flags.INTERVAL_BOUND_INVALID in flags.ALL_FLAGS
    assert flags.MEANINGS[flags.INTERVAL_BOUND_INVALID]
