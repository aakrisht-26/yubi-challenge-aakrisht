"""Hand-checked schedules: EOM handling, clipping and short first stubs."""

from __future__ import annotations

import datetime as dt

from ivengine.bondmath import DayCount, FixedRateBond, generate_schedule
from ivengine.bondmath.schedule import shift_months

D = dt.date


def test_eom_on_with_february_28_maturity_in_non_leap_year_uses_month_ends() -> None:
    dates = generate_schedule(D(2025, 3, 10), D(2027, 2, 28), 2, eom=True)
    assert dates == (D(2025, 3, 10), D(2025, 8, 31), D(2026, 2, 28), D(2026, 8, 31), D(2027, 2, 28))


def test_eom_off_with_february_28_maturity_keeps_day_28() -> None:
    dates = generate_schedule(D(2025, 3, 10), D(2027, 2, 28), 2, eom=False)
    assert dates == (D(2025, 3, 10), D(2025, 8, 28), D(2026, 2, 28), D(2026, 8, 28), D(2027, 2, 28))


def test_eom_on_with_leap_day_maturity_uses_month_ends() -> None:
    dates = generate_schedule(D(2027, 3, 1), D(2028, 2, 29), 4, eom=True)
    assert dates == (D(2027, 3, 1), D(2027, 5, 31), D(2027, 8, 31), D(2027, 11, 30), D(2028, 2, 29))


def test_eom_has_no_effect_when_maturity_is_not_a_month_end() -> None:
    on = generate_schedule(D(2025, 1, 1), D(2027, 3, 30), 2, eom=True)
    off = generate_schedule(D(2025, 1, 1), D(2027, 3, 30), 2, eom=False)
    assert on == off
    assert on[1:] == (
        D(2025, 3, 30),
        D(2025, 9, 30),
        D(2026, 3, 30),
        D(2026, 9, 30),
        D(2027, 3, 30),
    )


def test_monthly_schedule_maturing_on_the_31st_is_computed_from_maturity_not_iterated() -> None:
    # Without EOM the day of month is the maturity's day clipped per month, so it returns to 31
    # after February instead of drifting to 28.
    dates = generate_schedule(D(2025, 1, 31), D(2025, 7, 31), 12, eom=False)
    assert dates == (
        D(2025, 1, 31),
        D(2025, 2, 28),
        D(2025, 3, 31),
        D(2025, 4, 30),
        D(2025, 5, 31),
        D(2025, 6, 30),
        D(2025, 7, 31),
    )


def test_issue_on_a_generated_date_gives_a_regular_first_period() -> None:
    bond = FixedRateBond(0.05, 2, DayCount.ACT_ACT_ICMA, D(2025, 1, 15), D(2027, 1, 15))
    first = bond.periods[0]
    assert (first.accrual_start, first.accrual_end) == (D(2025, 1, 15), D(2025, 7, 15))
    assert first.ref_start == first.accrual_start
    assert first.year_fraction == 0.5


def test_short_first_stub_reference_period_is_one_coupon_period_before_first_coupon() -> None:
    bond = FixedRateBond(
        0.06, 2, DayCount.ACT_ACT_ICMA, D(2025, 3, 10), D(2027, 2, 28), face=100.0, eom=True
    )
    first = bond.periods[0]
    assert (first.accrual_start, first.accrual_end) == (D(2025, 3, 10), D(2025, 8, 31))
    assert (first.ref_start, first.ref_end) == (D(2025, 2, 28), D(2025, 8, 31))
    # 2025-03-10 to 2025-08-31 is 174 days; the reference period has 184 days.
    assert first.year_fraction == 174 / (2 * 184)
    assert first.amount == 100.0 * 0.06 * 174 / 368


def test_short_first_stub_amount_under_30_360() -> None:
    bond = FixedRateBond(0.06, 2, DayCount.THIRTY_360, D(2025, 3, 10), D(2027, 2, 28), eom=True)
    # 30/360 from 2025-03-10 to 2025-08-31: D2 31 kept (D1 10), 150 + 21 = 171 days.
    assert bond.periods[0].year_fraction == 171 / 360


def test_shift_months_clips_or_snaps_to_month_end() -> None:
    assert shift_months(D(2025, 8, 31), -6, month_end=False) == D(2025, 2, 28)
    assert shift_months(D(2025, 2, 28), 6, month_end=False) == D(2025, 8, 28)
    assert shift_months(D(2025, 2, 28), 6, month_end=True) == D(2025, 8, 31)
    assert shift_months(D(2023, 3, 31), -1, month_end=False) == D(2023, 2, 28)
    assert shift_months(D(2024, 3, 31), -1, month_end=False) == D(2024, 2, 29)
    assert shift_months(D(2024, 12, 15), 1, month_end=False) == D(2025, 1, 15)
