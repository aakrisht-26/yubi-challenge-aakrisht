"""Batch layout, padding, masking and status codes."""

from __future__ import annotations

import dataclasses
import datetime as dt

import numpy as np
import pytest

from ivengine.bondmath import (
    STATUS_OK,
    STATUS_OUT_OF_RANGE,
    DayCount,
    FixedRateBond,
    FlowMatrix,
    batch_clean_price,
    batch_dirty_price,
    batch_risk,
    batch_yield,
    dirty_price,
)

D = dt.date

BONDS = [
    FixedRateBond(0.06, 2, DayCount.ACT_ACT_ICMA, D(2024, 1, 15), D(2026, 1, 15)),
    FixedRateBond(0.0, 1, DayCount.ACT_365F, D(2024, 1, 1), D(2029, 1, 1)),
    FixedRateBond(0.08, 12, DayCount.THIRTY_360, D(2020, 1, 31), D(2040, 1, 31)),
]
SETTLE = [D(2024, 4, 15), D(2024, 7, 1), D(2025, 3, 3)]


def test_flow_matrix_pads_shorter_rows_with_masked_zeros() -> None:
    fm = FlowMatrix.from_bonds(BONDS, SETTLE)
    assert fm.amounts.shape == fm.times.shape == fm.mask.shape
    counts = fm.mask.sum(axis=1)
    assert counts.tolist() == [4, 5, fm.amounts.shape[1]]
    assert np.all(fm.amounts[~fm.mask] == 0.0)


def test_garbage_in_padding_does_not_change_results() -> None:
    fm = FlowMatrix.from_bonds(BONDS, SETTLE)
    noisy = dataclasses.replace(
        fm,
        amounts=np.where(fm.mask, fm.amounts, 1e9),
        times=np.where(fm.mask, fm.times, -5.0),
    )
    ys = np.array([0.08, 0.05, 0.07])
    assert np.array_equal(batch_dirty_price(fm, ys), batch_dirty_price(noisy, ys))
    prices = batch_clean_price(fm, ys)
    assert np.array_equal(batch_yield(fm, prices).yields, batch_yield(noisy, prices).yields)


def test_batch_dirty_price_matches_scalar() -> None:
    fm = FlowMatrix.from_bonds(BONDS, SETTLE)
    ys = np.array([0.08, 0.05, 0.07])
    got = batch_dirty_price(fm, ys)
    for i, (b, s) in enumerate(zip(BONDS, SETTLE, strict=True)):
        assert got[i] == pytest.approx(dirty_price(b, s, float(ys[i])), abs=1e-12)


def test_invalid_yields_give_nan_prices_not_exceptions() -> None:
    fm = FlowMatrix.from_bonds(BONDS, SETTLE)
    # NaN, then y = -f for the annual bond and for the monthly bond (valid yields need y > -f).
    ys = np.array([np.nan, -1.0, -12.0])
    prices = batch_dirty_price(fm, ys)
    assert np.all(np.isnan(prices))
    risk = batch_risk(fm, ys)
    assert np.all(np.isnan(risk.modified_duration))


def test_batch_yield_flags_out_of_range_prices() -> None:
    fm = FlowMatrix.from_bonds(BONDS, SETTLE)
    res = batch_yield(fm, np.array([-5.0, np.inf, 101.0]))
    assert res.status.tolist() == [STATUS_OUT_OF_RANGE, STATUS_OUT_OF_RANGE, STATUS_OK]
    assert np.isnan(res.yields[0]) and np.isnan(res.yields[1])
    assert np.isfinite(res.yields[2])


def test_batch_yield_accepts_dirty_prices() -> None:
    fm = FlowMatrix.from_bonds(BONDS, SETTLE)
    ys = np.array([0.08, 0.05, 0.07])
    res = batch_yield(fm, batch_dirty_price(fm, ys), clean=False)
    assert np.all(res.status == STATUS_OK)
    assert np.max(np.abs(res.yields - ys)) <= 1e-12


def test_empty_batch_is_supported() -> None:
    fm = FlowMatrix.from_bonds([], [])
    assert fm.size == 0
    assert batch_dirty_price(fm, np.array([])).shape == (0,)
    assert batch_yield(fm, np.array([])).yields.shape == (0,)


def test_shape_mismatches_raise_value_error() -> None:
    fm = FlowMatrix.from_bonds(BONDS, SETTLE)
    with pytest.raises(ValueError, match="yields must have shape"):
        batch_dirty_price(fm, np.array([0.05]))
    with pytest.raises(ValueError, match="prices must have shape"):
        batch_yield(fm, np.array([100.0]))
    with pytest.raises(ValueError, match="same length"):
        FlowMatrix.from_bonds(BONDS, SETTLE[:2])
    with pytest.raises(ValueError, match="same"):
        FlowMatrix(fm.amounts, fm.times[:, :1], fm.mask, fm.freq, fm.accrued)
    with pytest.raises(ValueError, match="shape"):
        FlowMatrix(fm.amounts, fm.times, fm.mask, fm.freq[:1], fm.accrued)
