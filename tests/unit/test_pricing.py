"""Hand-computed cash flows, accrued interest, prices, yields and risk measures."""

from __future__ import annotations

import datetime as dt
import math

import pytest

from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
    accrued_interest,
    clean_price,
    dirty_price,
    effective_annual_yield,
    risk_measures,
    settled_flows,
    yield_from_clean_price,
    yield_from_effective_annual,
)
from ivengine.bondmath.daycount import year_fraction

D = dt.date

TWO_YEAR = FixedRateBond(0.06, 2, DayCount.ACT_ACT_ICMA, D(2024, 1, 15), D(2026, 1, 15))
# Closed form at 8% semiannual on a coupon date: annuity of 3 over 4 periods plus 100 discounted.
P0 = 3.0 * (1.0 - 1.04**-4) / 0.04 + 100.0 * 1.04**-4


def test_two_year_icma_bond_on_issue_date_prices_at_closed_form() -> None:
    assert abs(P0 - 96.3701048) < 1e-7
    assert dirty_price(TWO_YEAR, D(2024, 1, 15), 0.08) == pytest.approx(P0, abs=1e-12)
    assert accrued_interest(TWO_YEAR, D(2024, 1, 15)) == 0.0


def test_mid_period_icma_dirty_price_rolls_forward_half_a_period() -> None:
    # 2024-01-15 to 2024-04-15 is 91 of 182 days: accrued 3 * 91/182 = 1.5, and every flow is
    # half a semiannual period closer, so dirty = P0 * 1.04^0.5.
    settlement = D(2024, 4, 15)
    assert accrued_interest(TWO_YEAR, settlement) == pytest.approx(1.5, abs=1e-14)
    flows = settled_flows(TWO_YEAR, settlement)
    assert flows.times == pytest.approx((0.25, 0.75, 1.25, 1.75), abs=1e-15)
    assert flows.amounts == pytest.approx((3.0, 3.0, 3.0, 103.0), abs=1e-13)
    dirty = dirty_price(TWO_YEAR, settlement, 0.08)
    assert dirty == pytest.approx(P0 * math.sqrt(1.04), abs=1e-12)
    assert clean_price(TWO_YEAR, settlement, 0.08) == pytest.approx(dirty - 1.5, abs=1e-12)


def test_30_360_accrued_counts_30_day_months() -> None:
    bond = FixedRateBond(0.06, 2, DayCount.THIRTY_360, D(2024, 1, 15), D(2029, 1, 15))
    # 2024-01-15 to 2024-04-10: 30 * 3 + (10 - 15) = 85 days.
    assert accrued_interest(bond, D(2024, 4, 10)) == pytest.approx(6.0 * 85 / 360, abs=1e-14)


def test_first_segment_is_coupon_fraction_minus_accrued_fraction_e_minus_a() -> None:
    bond = FixedRateBond(0.05, 1, DayCount.THIRTY_360, D(2025, 10, 17), D(2035, 10, 17))
    settlement = D(2030, 5, 31)
    flows = settled_flows(bond, settlement)
    # Accrued 2029-10-17 to 2030-05-31: D1 17, D2 31 kept -> 224 days; coupon period 360 days.
    assert flows.times[0] == pytest.approx((360 - 224) / 360, abs=1e-15)
    # The direct 30/360 count from settlement differs by one day (May 31 -> 30).
    assert year_fraction(DayCount.THIRTY_360, settlement, D(2030, 10, 17)) == 137 / 360
    assert flows.times[1] == pytest.approx(1 + 136 / 360, abs=1e-15)


def test_zero_coupon_act_365f_discounts_redemption_over_actual_days() -> None:
    bond = FixedRateBond(0.0, 1, DayCount.ACT_365F, D(2024, 1, 1), D(2029, 1, 1))
    settlement = D(2024, 7, 1)
    # 2024-07-01 to 2029-01-01 is 1645 days.
    expected = 100.0 * 1.05 ** (-1645 / 365)
    assert dirty_price(bond, settlement, 0.05) == pytest.approx(expected, abs=1e-12)
    assert accrued_interest(bond, settlement) == 0.0


def test_30_360_month_end_bond_is_not_par_at_coupon_yield() -> None:
    # Counterexample to "price = 100 at y = coupon on a coupon date" for 30/360 with month-end
    # coupon dates: Aug 31 -> Feb 28 is 178 days, Feb 28 -> Aug 31 is 183 days, not 180.
    bond = FixedRateBond(0.06, 2, DayCount.THIRTY_360, D(2025, 2, 28), D(2027, 2, 28), eom=True)
    yfs = [p.year_fraction for p in bond.periods]
    assert yfs == [178 / 360 if p.accrual_end.month == 2 else 183 / 360 for p in bond.periods]
    assert abs(clean_price(bond, D(2025, 8, 31), 0.06) - 100.0) > 1e-4


def test_risk_measures_match_hand_formulas_for_two_year_bond() -> None:
    risk = risk_measures(TWO_YEAR, D(2024, 1, 15), 0.08)
    cfs = [3.0, 3.0, 3.0, 103.0]
    ts = [0.5, 1.0, 1.5, 2.0]
    dfs = [1.04 ** (-2 * t) for t in ts]
    p = sum(c * d for c, d in zip(cfs, dfs, strict=True))
    mac = sum(t * c * d for t, c, d in zip(ts, cfs, dfs, strict=True)) / p
    conv = sum(c * d * t * (2 * t + 1) for t, c, d in zip(ts, cfs, dfs, strict=True)) / (
        2 * 1.04**2 * p
    )
    assert risk.macaulay_duration == pytest.approx(mac, abs=1e-12)
    assert risk.modified_duration == pytest.approx(mac / 1.04, abs=1e-12)
    assert risk.convexity == pytest.approx(conv, abs=1e-10)
    assert risk.dv01 == pytest.approx(mac / 1.04 * p * 1e-4, abs=1e-14)


def test_yield_from_clean_price_inverts_closed_form() -> None:
    assert yield_from_clean_price(TWO_YEAR, D(2024, 1, 15), P0) == pytest.approx(0.08, abs=1e-13)


def test_face_value_does_not_change_prices_per_100() -> None:
    big = FixedRateBond(0.06, 2, DayCount.ACT_ACT_ICMA, D(2024, 1, 15), D(2026, 1, 15), face=1e6)
    assert dirty_price(big, D(2024, 4, 15), 0.08) == pytest.approx(
        dirty_price(TWO_YEAR, D(2024, 4, 15), 0.08), abs=1e-12
    )
    assert big.periods[0].amount == pytest.approx(30_000.0, abs=1e-8)


def test_effective_annual_yield_of_semiannual_6_percent_is_6_09_percent() -> None:
    assert effective_annual_yield(0.06, 2) == pytest.approx(0.0609, abs=1e-15)
    assert yield_from_effective_annual(0.0609, 2) == pytest.approx(0.06, abs=1e-15)
    assert effective_annual_yield(0.05, 1) == pytest.approx(0.05, abs=1e-16)


# --- yield solver internals ---------------------------------------------------------------------


def test_safeguarded_step_keeps_newton_inside_closed_bracket() -> None:
    from ivengine.bondmath.pricing import safeguarded_step

    assert safeguarded_step(1.5, 1.0, 2.0, 0.05) == (1.5, 0.05)
    assert safeguarded_step(1.0, 1.0, 2.0, 0.05) == (1.0, 0.05)  # on the bound: kept
    assert safeguarded_step(3.0, 1.0, 2.0, 0.05) == (1.5, 0.05)  # outside: bisect
    assert safeguarded_step(math.nan, 1.0, 2.0, 0.05) == (1.5, 0.05)


def test_safeguarded_step_expands_towards_the_unknown_bracket_end() -> None:
    from ivengine.bondmath.pricing import safeguarded_step

    assert safeguarded_step(math.nan, 1.0, math.inf, 0.05) == (1.05, 0.1)
    assert safeguarded_step(math.nan, -math.inf, 2.0, 0.05) == (1.95, 0.1)
