"""Hand-checked schedules: EOM handling, clipping and short first stubs."""

from __future__ import annotations

import datetime as dt

import pytest

from ivengine.bondmath import DayCount, FixedRateBond, accrued_interest, generate_schedule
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


# --- EOM quasi-coupon dates: QuantLib rule (pinned where the old maturity-tied rule disagreed) ---


def test_eom_first_coupon_month_end_snaps_stub_reference_start() -> None:
    # Maturity 2030-03-30 is not a month end, but the first coupon 2025-09-30 is. With eom=True
    # the quasi-coupon date is 2025-03-31 (old rule: 2025-03-30). 2025-04-15 to 2025-09-30 is
    # 168 days; 2025-03-31 to 2025-09-30 is 183 days.
    bond = FixedRateBond(
        0.05, 2, DayCount.ACT_ACT_ICMA, D(2025, 4, 15), D(2030, 3, 30), face=100.0, eom=True
    )
    first = bond.periods[0]
    assert first.ref_start == D(2025, 3, 31)
    assert first.ref_prior is None
    assert first.year_fraction == 168 / (2 * 183)


def test_same_bond_without_eom_keeps_clipped_quasi_coupon_date() -> None:
    bond = FixedRateBond(
        0.05, 2, DayCount.ACT_ACT_ICMA, D(2025, 4, 15), D(2030, 3, 30), face=100.0, eom=False
    )
    first = bond.periods[0]
    assert first.ref_start == D(2025, 3, 30)
    assert first.year_fraction == 168 / (2 * 184)


def test_february_month_end_first_coupon_snaps_to_august_31() -> None:
    # Maturity 2027-08-30, semiannual: first coupon after 2025-09-10 is 2026-02-28 (clipped, a
    # month end). Quasi-coupon date 2025-08-31 (old rule: 2025-08-28; generated date 2025-08-30).
    bond = FixedRateBond(0.06, 2, DayCount.ACT_ACT_ICMA, D(2025, 9, 10), D(2027, 8, 30), eom=True)
    first = bond.periods[0]
    assert (first.accrual_start, first.accrual_end) == (D(2025, 9, 10), D(2026, 2, 28))
    assert first.ref_start == D(2025, 8, 31)
    # 2025-09-10 to 2026-02-28 is 171 days; 2025-08-31 to 2026-02-28 is 181 days.
    assert first.year_fraction == 171 / (2 * 181)


def test_snapped_quasi_coupon_after_issue_makes_a_long_first_period() -> None:
    # Maturity 2030-05-28, quarterly, issue 2025-11-29: first coupon 2026-02-28 (a month end),
    # quasi-coupon 2025-11-30 is after the issue date, so the first period is long with a prior
    # quasi-coupon 2025-08-31. yf = 1/(4 * 91) + 90/(4 * 90). The old rule gave a short stub
    # with reference start 2025-11-28.
    bond = FixedRateBond(0.05, 4, DayCount.ACT_ACT_ICMA, D(2025, 11, 29), D(2030, 5, 28), eom=True)
    first = bond.periods[0]
    assert (first.ref_prior, first.ref_start, first.ref_end) == (
        D(2025, 8, 31),
        D(2025, 11, 30),
        D(2026, 2, 28),
    )
    assert first.year_fraction == 1 / (4 * 91) + 90 / (4 * 90)
    # Accrued at 2026-01-10: 1 day in the prior reference period plus 41 days in the next.
    assert accrued_interest(bond, D(2026, 1, 10)) == pytest.approx(
        100 * 0.05 * (1 / 364 + 41 / 360), abs=1e-14
    )


def test_eom_flag_does_not_move_schedule_dates_when_maturity_is_not_a_month_end() -> None:
    # Only the quasi-coupon date snaps; coupon dates keep the maturity's day, clipped (QuantLib
    # Schedule applies EOM only when the maturity itself is a month end).
    on = FixedRateBond(0.05, 4, DayCount.ACT_ACT_ICMA, D(2025, 11, 29), D(2030, 5, 28), eom=True)
    off = FixedRateBond(0.05, 4, DayCount.ACT_ACT_ICMA, D(2025, 11, 29), D(2030, 5, 28), eom=False)
    assert on.schedule == off.schedule
    assert on.schedule[1:4] == (D(2026, 2, 28), D(2026, 5, 28), D(2026, 8, 28))


# --- single irregular period: QuantLib notional end and implied coupons per year ---------------


def test_single_period_annual_stub_uses_notional_end_issue_plus_one_year() -> None:
    # Issue 2025-04-09, maturity 2026-03-30: reference period (2025-03-30, 2026-04-09), 375 days,
    # implied coupons per year lround(12 / lround(12 * 375 / 365)) = 1, so yf = 355/375
    # (the ICMA rule with the maturity as reference end would give 355/365).
    bond = FixedRateBond(0.04, 1, DayCount.ACT_ACT_ICMA, D(2025, 4, 9), D(2026, 3, 30))
    first = bond.periods[0]
    assert (first.ref_start, first.ref_end) == (D(2025, 3, 30), D(2026, 4, 9))
    assert first.year_fraction == 355 / 375


def test_single_period_quarterly_stub_implies_two_coupons_per_year() -> None:
    # Issue 2004-12-21, maturity 2005-01-29, quarterly: reference period (2004-10-29,
    # 2005-03-21), 143 days -> lround(12 * 143 / 365) = 5 months -> lround(12 / 5) = 2 coupons
    # per year, so yf = 39 / (143 * 2). Using f = 4 would give 39 / 572.
    bond = FixedRateBond(0.05, 4, DayCount.ACT_ACT_ICMA, D(2004, 12, 21), D(2005, 1, 29), eom=False)
    first = bond.periods[0]
    assert (first.ref_start, first.ref_end) == (D(2004, 10, 29), D(2005, 3, 21))
    assert first.year_fraction == 39 / (143 * 2)
    assert accrued_interest(bond, D(2005, 1, 1)) == pytest.approx(5.0 * 11 / 286, abs=1e-14)


def test_single_period_notional_end_snaps_when_issue_is_a_month_end() -> None:
    # Issue 2031-02-28 (a month end), eom=True, semiannual, maturity 2031-05-30: notional end
    # 2031-08-31; reference period (2030-11-30, 2031-08-31) is 274 days -> 9 months -> 1 coupon
    # per year, yf = 91 / 274.
    bond = FixedRateBond(0.05, 2, DayCount.ACT_ACT_ICMA, D(2031, 2, 28), D(2031, 5, 30), eom=True)
    first = bond.periods[0]
    assert (first.ref_start, first.ref_end) == (D(2030, 11, 30), D(2031, 8, 31))
    assert first.year_fraction == 91 / 274
