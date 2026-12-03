"""Property-based invariants of the bond math core over random bonds, settlements and yields.

Bonds span all five day counts and four frequencies with dates from 2000 to 2060; yields are
drawn from -2% to 40%.
"""

from __future__ import annotations

import datetime as dt
import itertools
import math

import numpy as np
from hypothesis import assume, given
from hypothesis import strategies as st

from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
    FlowMatrix,
    accrued_interest,
    batch_clean_price,
    batch_dirty_price,
    batch_risk,
    batch_yield,
    clean_price,
    dirty_price,
    effective_annual_yield,
    risk_measures,
    settled_flows,
    yield_from_clean_price,
    yield_from_dirty_price,
    yield_from_effective_annual,
)
from ivengine.bondmath.batch import STATUS_OK
from ivengine.bondmath.schedule import uses_eom
from strategies import bond_settlements, bonds, yields


def _yield_sensitive(bond: FixedRateBond, settlement: dt.date) -> bool:
    flows = settled_flows(bond, settlement)
    return any(c > 0.0 and t > 0.0 for c, t in zip(flows.amounts, flows.times, strict=True))


@given(bond_settlements(), yields)
def test_yield_round_trip_recovers_yield_within_1e_10(
    case: tuple[FixedRateBond, dt.date], y: float
) -> None:
    bond, settlement = case
    assume(_yield_sensitive(bond, settlement))
    price = clean_price(bond, settlement, y)
    assert abs(yield_from_clean_price(bond, settlement, price) - y) <= 1e-10


@given(bond_settlements(), yields)
def test_price_round_trip_recovers_price_within_1e_9(
    case: tuple[FixedRateBond, dt.date], y: float
) -> None:
    bond, settlement = case
    assume(_yield_sensitive(bond, settlement))
    dirty = dirty_price(bond, settlement, y)
    solved = yield_from_dirty_price(bond, settlement, dirty)
    assert abs(dirty_price(bond, settlement, solved) - dirty) <= 1e-9


@given(bond_settlements(), yields, st.floats(min_value=1e-4, max_value=0.4))
def test_price_is_strictly_decreasing_and_convex_in_yield(
    case: tuple[FixedRateBond, dt.date], y: float, gap: float
) -> None:
    bond, settlement = case
    assume(_yield_sensitive(bond, settlement))
    y_lo, y_hi = y, y + gap
    p_lo = clean_price(bond, settlement, y_lo)
    p_mid = clean_price(bond, settlement, 0.5 * (y_lo + y_hi))
    p_hi = clean_price(bond, settlement, y_hi)
    assert p_lo > p_mid > p_hi
    # Midpoint convexity, with a rounding allowance of a few ulps of the price level.
    assert p_lo + p_hi - 2.0 * p_mid >= -1e-12 * max(1.0, abs(p_lo))
    assert risk_measures(bond, settlement, y).convexity > 0.0


@given(bond_settlements(), yields)
def test_clean_is_dirty_minus_accrued_exactly(
    case: tuple[FixedRateBond, dt.date], y: float
) -> None:
    bond, settlement = case
    dirty = dirty_price(bond, settlement, y)
    accrued = accrued_interest(bond, settlement)
    clean = clean_price(bond, settlement, y)
    assert clean == dirty - accrued
    # Adding back reproduces dirty up to the rounding of one subtraction.
    assert abs((clean + accrued) - dirty) <= 2.0 * math.ulp(dirty)


@given(bond_settlements())
def test_accrued_is_between_zero_and_the_current_coupon(
    case: tuple[FixedRateBond, dt.date],
) -> None:
    bond, settlement = case
    period = bond.periods[bond.current_period_index(settlement)]
    coupon_per_100 = period.amount * 100.0 / bond.face
    accrued = accrued_interest(bond, settlement)
    assert 0.0 <= accrued <= coupon_per_100 + 1e-12


@given(bonds(), st.data())
def test_accrued_is_zero_on_coupon_dates_and_issue_date(
    bond: FixedRateBond, data: st.DataObject
) -> None:
    settlement = data.draw(st.sampled_from(bond.schedule[:-1]))
    assert accrued_interest(bond, settlement) == 0.0


def _par_conventions(bond: FixedRateBond) -> bool:
    if bond.day_count is DayCount.ACT_ACT_ICMA:
        return True
    if bond.day_count in (DayCount.THIRTY_360, DayCount.THIRTY_E_360):
        # Every regular 30/360 period is exactly 1/f years only when coupon dates share a day of
        # month that no 30/360 adjustment touches (see tests/unit for the month-end counterexample).
        return bond.maturity_date.day <= 28 and not uses_eom(bond.maturity_date, bond.eom)
    return False


@given(
    bonds(
        day_count=st.sampled_from(
            [DayCount.ACT_ACT_ICMA, DayCount.THIRTY_360, DayCount.THIRTY_E_360]
        )
    ),
    st.data(),
)
def test_price_is_par_on_coupon_dates_when_yield_equals_coupon(
    bond: FixedRateBond, data: st.DataObject
) -> None:
    assume(_par_conventions(bond))
    assume(len(bond.schedule) >= 3)
    settlement = data.draw(st.sampled_from(bond.schedule[1:-1]))
    assert abs(clean_price(bond, settlement, bond.coupon_rate) - 100.0) <= 1e-10


@given(bond_settlements(), yields)
def test_analytic_dv01_and_convexity_match_central_finite_differences(
    case: tuple[FixedRateBond, dt.date], y: float
) -> None:
    bond, settlement = case
    assume(_yield_sensitive(bond, settlement))
    h = 1e-5
    p_up = dirty_price(bond, settlement, y + h)
    p_dn = dirty_price(bond, settlement, y - h)
    risk = risk_measures(bond, settlement, y)
    p0 = risk.dirty_price
    fd_dv01 = (p_dn - p_up) / (2.0 * h) * 1e-4
    assert math.isclose(risk.dv01, fd_dv01, rel_tol=1e-6, abs_tol=1e-10)
    h2 = 1e-4
    q_up = dirty_price(bond, settlement, y + h2)
    q_dn = dirty_price(bond, settlement, y - h2)
    fd_convexity = (q_up - 2.0 * p0 + q_dn) / (h2 * h2) / p0
    assert math.isclose(risk.convexity, fd_convexity, rel_tol=1e-4, abs_tol=1e-4)
    assert math.isclose(risk.macaulay_duration, risk.modified_duration * (1 + y / bond.freq))


@given(st.lists(st.tuples(bond_settlements(), yields), min_size=1, max_size=12))
def test_batch_path_equals_scalar_path_to_1e_12(
    cases: list[tuple[tuple[FixedRateBond, dt.date], float]],
) -> None:
    pairs = [c[0] for c in cases]
    ys = np.array([c[1] for c in cases])
    fm = FlowMatrix.from_bonds([b for b, _ in pairs], [s for _, s in pairs])
    dirty = batch_dirty_price(fm, ys)
    clean = batch_clean_price(fm, ys)
    risk = batch_risk(fm, ys)
    solved = batch_yield(fm, clean)
    for i, ((bond, settlement), y) in enumerate(cases):
        ref = risk_measures(bond, settlement, y)
        assert abs(dirty[i] - ref.dirty_price) <= 1e-12 * max(1.0, abs(ref.dirty_price))
        assert abs(clean[i] - ref.clean_price) <= 1e-12 * max(1.0, abs(ref.dirty_price))
        for got, want in (
            (risk.macaulay_duration[i], ref.macaulay_duration),
            (risk.modified_duration[i], ref.modified_duration),
            (risk.convexity[i], ref.convexity),
            (risk.dv01[i], ref.dv01),
        ):
            assert abs(got - want) <= 1e-12 * max(1.0, abs(want))
        if _yield_sensitive(bond, settlement):
            assert solved.status[i] == STATUS_OK
            scalar_y = yield_from_clean_price(bond, settlement, float(clean[i]))
            assert abs(solved.yields[i] - scalar_y) <= 1e-12


@given(bonds())
def test_schedule_is_strictly_increasing_from_issue_to_maturity(bond: FixedRateBond) -> None:
    dates = bond.schedule
    assert dates[0] == bond.issue_date
    assert dates[-1] == bond.maturity_date
    assert all(a < b for a, b in itertools.pairwise(dates))
    assert len(bond.periods) == len(dates) - 1


@given(yields, st.sampled_from([1, 2, 4, 12]))
def test_effective_annual_yield_round_trips(y: float, freq: int) -> None:
    eay = effective_annual_yield(y, freq)
    assert abs(yield_from_effective_annual(eay, freq) - y) <= 1e-14
    # Bernoulli: (1 + y/f)^f >= 1 + y, so compounding never lowers the annual rate.
    assert eay >= y - 1e-15
