"""Hand-computed day-count values for every supported convention."""

from __future__ import annotations

import datetime as dt

import pytest

from ivengine.bondmath import DayCount, year_fraction
from ivengine.bondmath.daycount import day_count_days

D = dt.date


def test_act_365f_divides_actual_days_by_365() -> None:
    assert year_fraction(DayCount.ACT_365F, D(2024, 1, 1), D(2024, 7, 1)) == 182 / 365


def test_act_360_divides_actual_days_by_360() -> None:
    assert year_fraction(DayCount.ACT_360, D(2024, 1, 1), D(2024, 7, 1)) == 182 / 360


@pytest.mark.parametrize(
    ("d1", "d2", "days"),
    [
        (D(2023, 1, 31), D(2023, 2, 28), 28),  # D1 31 -> 30, D2 28 kept
        (D(2024, 1, 31), D(2024, 2, 29), 29),  # leap February
        (D(2023, 1, 31), D(2023, 3, 31), 60),  # D1 31 -> 30, then D2 31 -> 30
        (D(2023, 2, 28), D(2023, 3, 31), 33),  # D1 28 < 30, so D2 31 is kept
        (D(2024, 2, 29), D(2024, 3, 31), 32),  # D1 29 < 30, so D2 31 is kept
        (D(2023, 3, 31), D(2023, 4, 30), 30),
        (D(2023, 1, 30), D(2023, 1, 31), 0),  # D1 30, so D2 31 -> 30
        (D(2023, 1, 15), D(2023, 3, 31), 76),
        (D(2023, 3, 31), D(2024, 3, 31), 360),
    ],
)
def test_30_360_bond_basis_month_end_rules(d1: dt.date, d2: dt.date, days: int) -> None:
    assert day_count_days(DayCount.THIRTY_360, d1, d2) == days
    assert year_fraction(DayCount.THIRTY_360, d1, d2) == days / 360


@pytest.mark.parametrize(
    ("d1", "d2", "days"),
    [
        (D(2023, 1, 31), D(2023, 2, 28), 28),
        (D(2023, 2, 28), D(2023, 3, 31), 32),  # D2 31 -> 30 regardless of D1
        (D(2024, 2, 29), D(2024, 3, 31), 31),
        (D(2023, 1, 15), D(2023, 3, 31), 75),
        (D(2023, 1, 31), D(2023, 3, 31), 60),
        (D(2023, 1, 30), D(2023, 1, 31), 0),
    ],
)
def test_30e_360_eurobond_month_end_rules(d1: dt.date, d2: dt.date, days: int) -> None:
    assert day_count_days(DayCount.THIRTY_E_360, d1, d2) == days
    assert year_fraction(DayCount.THIRTY_E_360, d1, d2) == days / 360


def test_icma_period_containing_feb_29() -> None:
    # Reference period 2024-02-15 to 2024-08-15 has 182 days; Feb 15 to Mar 15 2024 is 29 days.
    yf = year_fraction(
        DayCount.ACT_ACT_ICMA, D(2024, 2, 15), D(2024, 3, 15), D(2024, 2, 15), D(2024, 8, 15), 2
    )
    assert yf == 29 / (2 * 182)


def test_icma_period_ending_on_feb_29() -> None:
    # 2023-08-31 to 2024-02-29 is 182 days; 2023-08-31 to 2024-01-31 is 153 days.
    yf = year_fraction(
        DayCount.ACT_ACT_ICMA, D(2023, 8, 31), D(2024, 1, 31), D(2023, 8, 31), D(2024, 2, 29), 2
    )
    assert yf == 153 / (2 * 182)


def test_icma_annual_period_spanning_leap_day() -> None:
    yf = year_fraction(
        DayCount.ACT_ACT_ICMA, D(2024, 2, 28), D(2024, 3, 1), D(2023, 3, 1), D(2024, 3, 1), 1
    )
    assert yf == 2 / 366


def test_full_regular_icma_period_is_one_over_frequency() -> None:
    for freq, start, end in [
        (1, D(2023, 6, 30), D(2024, 6, 30)),
        (2, D(2024, 2, 29), D(2024, 8, 31)),
        (4, D(2024, 11, 30), D(2025, 2, 28)),
        (12, D(2024, 1, 31), D(2024, 2, 29)),
    ]:
        assert year_fraction(DayCount.ACT_ACT_ICMA, start, end, start, end, freq) == pytest.approx(
            1 / freq, abs=1e-16
        )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ACT/365F", DayCount.ACT_365F),
        ("act/365f", DayCount.ACT_365F),
        ("Act/360", DayCount.ACT_360),
        ("30/360", DayCount.THIRTY_360),
        ("30e/360", DayCount.THIRTY_E_360),
        ("act/act-icma", DayCount.ACT_ACT_ICMA),
    ],
)
def test_parse_accepts_supported_names_case_insensitively(text: str, expected: DayCount) -> None:
    assert DayCount.parse(text) is expected


@pytest.mark.parametrize("text", ["ACT/365", " ACT/360", "30/360 ", "ACT/ACT", "30E/360 ISDA", ""])
def test_parse_rejects_unknown_names_and_names_the_value(text: str) -> None:
    with pytest.raises(ValueError, match="unknown day_count") as exc:
        DayCount.parse(text)
    assert repr(text) in str(exc.value)


def test_icma_long_first_period_adds_fractions_of_two_reference_periods() -> None:
    yf = year_fraction(
        DayCount.ACT_ACT_ICMA,
        D(2025, 11, 29),
        D(2026, 2, 28),
        D(2025, 11, 30),
        D(2026, 2, 28),
        4,
        ref_prior=D(2025, 8, 31),
    )
    assert yf == 1 / (4 * 91) + 90 / (4 * 90)
    # An interval that ends before ref_start uses only the prior reference period.
    head = year_fraction(
        DayCount.ACT_ACT_ICMA,
        D(2025, 11, 29),
        D(2025, 11, 30),
        D(2025, 11, 30),
        D(2026, 2, 28),
        4,
        ref_prior=D(2025, 8, 31),
    )
    assert head == 1 / (4 * 91)


def test_icma_long_first_period_rejects_start_before_prior_quasi_coupon() -> None:
    with pytest.raises(ValueError, match="before the prior quasi-coupon date"):
        year_fraction(
            DayCount.ACT_ACT_ICMA,
            D(2025, 8, 1),
            D(2026, 2, 28),
            D(2025, 11, 30),
            D(2026, 2, 28),
            4,
            ref_prior=D(2025, 8, 31),
        )


def test_icma_implied_coupons_per_year_round_half_away_from_zero() -> None:
    from ivengine.bondmath.daycount import _lround

    assert [_lround(x) for x in (0.5, 1.5, 2.5, 2.4, -2.5)] == [1, 2, 3, 2, -3]
    # A 228-day reference period: lround(12 * 228 / 365 = 7.496) = 7 months (just below the half),
    # then lround(12 / 7 = 1.71) = 2 coupons per year.
    yf = year_fraction(
        DayCount.ACT_ACT_ICMA, D(2025, 1, 1), D(2025, 1, 2), D(2025, 1, 1), D(2025, 8, 17), 2
    )
    assert (D(2025, 8, 17) - D(2025, 1, 1)).days == 228
    assert yf == 1 / (228 * 2)


def test_icma_reference_period_shorter_than_16_days_uses_one_year() -> None:
    yf = year_fraction(
        DayCount.ACT_ACT_ICMA, D(2024, 3, 1), D(2024, 3, 11), D(2024, 3, 1), D(2024, 3, 15), 12
    )
    assert yf == 10 / 365
