"""Boundary dates, extreme tenors and yields, and precise errors for every invalid input."""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pytest

from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
    FlowMatrix,
    accrued_interest,
    batch_dirty_price,
    batch_yield,
    clean_price,
    dirty_price,
    effective_annual_yield,
    risk_measures,
    settled_flows,
    year_fraction,
    yield_from_clean_price,
    yield_from_dirty_price,
    yield_from_effective_annual,
)
from ivengine.bondmath.batch import STATUS_OUT_OF_RANGE
from ivengine.bondmath.schedule import is_month_end

D = dt.date
ALL_DC = list(DayCount)


def _bond(dc: DayCount = DayCount.ACT_ACT_ICMA, **kw: object) -> FixedRateBond:
    args: dict[str, object] = {
        "coupon_rate": 0.07,
        "freq": 2,
        "day_count": dc,
        "issue_date": D(2024, 2, 29),
        "maturity_date": D(2034, 2, 28),
        "face": 100.0,
        "eom": True,
    }
    args.update(kw)
    return FixedRateBond(**args)  # type: ignore[arg-type]


# --- boundary settlements -----------------------------------------------------------------------


@pytest.mark.parametrize("dc", ALL_DC)
def test_settlement_on_issue_date_has_zero_accrued_and_all_flows(dc: DayCount) -> None:
    bond = _bond(dc)
    flows = settled_flows(bond, bond.issue_date)
    assert accrued_interest(bond, bond.issue_date) == 0.0
    assert len(flows.amounts) == len(bond.periods)
    assert clean_price(bond, bond.issue_date, 0.07) == dirty_price(bond, bond.issue_date, 0.07)


@pytest.mark.parametrize("dc", ALL_DC)
def test_settlement_on_coupon_date_excludes_that_coupon(dc: DayCount) -> None:
    bond = _bond(dc)
    coupon_date = bond.schedule[3]
    flows = settled_flows(bond, coupon_date)
    assert flows.dates[0] == bond.schedule[4]
    assert accrued_interest(bond, coupon_date) == 0.0
    assert len(flows.amounts) == len(bond.periods) - 3


@pytest.mark.parametrize("dc", ALL_DC)
def test_settlement_day_before_maturity_leaves_one_flow(dc: DayCount) -> None:
    bond = _bond(dc, maturity_date=D(2034, 2, 15), eom=False)
    settlement = D(2034, 2, 14)
    flows = settled_flows(bond, settlement)
    assert flows.dates == (bond.maturity_date,)
    last = bond.periods[-1]
    assert flows.amounts[0] == pytest.approx(100.0 + last.amount, abs=1e-12)
    y = yield_from_clean_price(bond, settlement, clean_price(bond, settlement, 0.05))
    assert y == pytest.approx(0.05, abs=1e-10)


def test_30_360_day_before_a_31st_maturity_has_no_yield_sensitivity() -> None:
    # 2034-01-30 to 2034-01-31 is 0 days under 30/360: the price cannot identify a yield.
    bond = _bond(DayCount.THIRTY_360, maturity_date=D(2034, 1, 31), eom=False)
    settlement = D(2034, 1, 30)
    assert settled_flows(bond, settlement).times == (0.0,)
    p = clean_price(bond, settlement, 0.05)
    assert p == clean_price(bond, settlement, 0.30)
    with pytest.raises(ValueError, match="does not depend on yield"):
        yield_from_clean_price(bond, settlement, p)
    risk = risk_measures(bond, settlement, 0.05)
    assert risk.modified_duration == 0.0
    fm = FlowMatrix.from_bonds([bond], [settlement])
    assert batch_yield(fm, np.array([p])).status[0] == STATUS_OUT_OF_RANGE


# --- leap days and month ends -------------------------------------------------------------------


@pytest.mark.parametrize("dc", ALL_DC)
def test_feb_29_settlement_and_maturity_round_trip(dc: DayCount) -> None:
    bond = _bond(dc, issue_date=D(2020, 2, 29), maturity_date=D(2032, 2, 29), freq=4)
    for settlement in (D(2024, 2, 29), D(2028, 2, 29), D(2028, 3, 1), D(2031, 2, 28)):
        price = clean_price(bond, settlement, 0.065)
        assert yield_from_clean_price(bond, settlement, price) == pytest.approx(0.065, abs=1e-10)
        assert 0.0 <= accrued_interest(bond, settlement) <= 100 * 0.07 / 4 * 1.1
    assert bond.schedule[-1] == D(2032, 2, 29)
    assert D(2024, 2, 29) in bond.schedule


@pytest.mark.parametrize("eom", [True, False])
def test_monthly_bond_maturing_on_the_31st(eom: bool) -> None:
    bond = _bond(
        DayCount.THIRTY_E_360,
        freq=12,
        issue_date=D(2024, 1, 31),
        maturity_date=D(2026, 12, 31),
        eom=eom,
    )
    days = [d.day for d in bond.schedule[1:]]
    # Every coupon lands on the last day of its month (31 clipped to 30, 29 or 28).
    assert all(is_month_end(d) for d in bond.schedule[1:])
    assert max(days) == 31 and min(days) == 28
    assert len(bond.periods) == 35


# --- extreme tenors, coupons and yields --------------------------------------------------------


@pytest.mark.parametrize("freq", [1, 2, 4, 12])
def test_fifty_year_bond_prices_and_round_trips(freq: int) -> None:
    bond = _bond(
        DayCount.ACT_365F, freq=freq, issue_date=D(2010, 6, 30), maturity_date=D(2060, 6, 30)
    )
    settlement = D(2010, 7, 1)
    assert len(settled_flows(bond, settlement).amounts) == 50 * freq
    for y in (-0.02, 0.0, 0.07, 0.4):
        price = clean_price(bond, settlement, y)
        assert yield_from_clean_price(bond, settlement, price) == pytest.approx(y, abs=1e-10)


def test_zero_coupon_bond_has_no_coupons_and_duration_near_maturity() -> None:
    bond = _bond(DayCount.ACT_ACT_ICMA, coupon_rate=0.0, freq=2)
    settlement = D(2024, 2, 29)
    risk = risk_measures(bond, settlement, 0.06)
    flows = settled_flows(bond, settlement)
    assert all(a == 0.0 for a in flows.amounts[:-1]) and flows.amounts[-1] == 100.0
    assert risk.macaulay_duration == pytest.approx(flows.times[-1], abs=1e-12)
    assert accrued_interest(bond, D(2025, 6, 1)) == 0.0


def test_negative_yields_price_above_par_and_invert() -> None:
    bond = _bond(DayCount.ACT_360, coupon_rate=0.0)
    settlement = D(2025, 1, 10)
    price = clean_price(bond, settlement, -0.015)
    assert price > 100.0
    assert yield_from_clean_price(bond, settlement, price) == pytest.approx(-0.015, abs=1e-10)


@pytest.mark.parametrize("y", [1.0, 5.0, 25.0])
def test_very_high_yields_still_invert(y: float) -> None:
    bond = _bond(DayCount.ACT_365F)
    settlement = D(2025, 1, 10)
    price = dirty_price(bond, settlement, y)
    assert 0.0 < price < 10.0
    assert yield_from_dirty_price(bond, settlement, price) == pytest.approx(y, rel=1e-10)


def test_yield_close_to_minus_frequency_is_valid_but_overflow_is_reported() -> None:
    bond = _bond(DayCount.ACT_365F, freq=1, issue_date=D(2010, 1, 10), maturity_date=D(2060, 1, 10))
    settlement = D(2010, 1, 10)
    assert dirty_price(bond, settlement, -0.5) > 100.0
    # 50 years at (1 + y)^-50 with 1 + y = 1e-12 is about 1e600: reported, not returned as inf.
    with pytest.raises(ValueError, match="overflows"):
        dirty_price(bond, settlement, -0.999999999999)


# --- invalid inputs -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"day_count": "ACT/365"}, "unknown day_count 'ACT/365'"),
        ({"day_count": 365}, "day_count must be a string"),
        ({"freq": 3}, "freq must be one of 1, 2, 4, 12, got 3"),
        ({"freq": True}, "freq must be one of"),
        ({"freq": 2.0}, "freq must be one of"),
        ({"maturity_date": D(2024, 2, 29)}, "must be after issue_date"),
        ({"maturity_date": D(2020, 1, 1)}, "must be after issue_date"),
        ({"coupon_rate": -0.01}, "coupon_rate must be >= 0"),
        ({"coupon_rate": math.nan}, "coupon_rate must be a finite number"),
        ({"coupon_rate": math.inf}, "coupon_rate must be a finite number"),
        ({"coupon_rate": "0.05"}, "coupon_rate must be a finite number"),
        ({"face": 0.0}, "face must be > 0"),
        ({"face": -100.0}, "face must be > 0"),
        ({"face": math.nan}, "face must be a finite number"),
        ({"issue_date": dt.datetime(2024, 2, 29, 12, 0)}, "issue_date must be a datetime.date"),
        ({"maturity_date": "2034-02-28"}, "maturity_date must be a datetime.date"),
        ({"eom": 1}, "eom must be a bool"),
    ],
)
def test_invalid_bond_fields_raise_precise_value_errors(
    kwargs: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message.replace("(", r"\(").replace(")", r"\)")):
        _bond(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "settlement", [D(2024, 2, 28), D(2034, 2, 28), D(2040, 1, 1), dt.datetime(2025, 1, 1, 9)]
)
def test_settlement_outside_issue_to_maturity_raises(settlement: dt.date) -> None:
    with pytest.raises(ValueError, match="settlement"):
        accrued_interest(_bond(), settlement)


@pytest.mark.parametrize("y", [-2.0, -3.0, math.nan, math.inf, -math.inf])
def test_invalid_yields_raise(y: float) -> None:
    with pytest.raises(ValueError, match="yield must be"):
        dirty_price(_bond(), D(2025, 1, 10), y)


@pytest.mark.parametrize("price", [0.0, -1.0, math.nan, math.inf])
def test_prices_no_valid_yield_can_produce_raise(price: float) -> None:
    with pytest.raises(ValueError, match="price"):
        yield_from_dirty_price(_bond(), D(2025, 1, 10), price)


def test_clean_price_below_minus_accrued_raises() -> None:
    bond = _bond()
    settlement = D(2025, 1, 10)
    with pytest.raises(ValueError, match="no valid yield produces it"):
        yield_from_clean_price(bond, settlement, -accrued_interest(bond, settlement))


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: effective_annual_yield(-2.0, 2), "yield must be finite and > -freq"),
        (lambda: effective_annual_yield(0.05, 6), "freq must be one of"),
        (lambda: yield_from_effective_annual(-1.0, 2), "effective annual yield must be"),
        (lambda: yield_from_effective_annual(math.nan, 2), "effective annual yield must be"),
        (
            lambda: year_fraction(DayCount.ACT_360, D(2025, 2, 1), D(2025, 1, 1)),
            "requires d1 <= d2",
        ),
        (
            lambda: year_fraction(DayCount.ACT_ACT_ICMA, D(2025, 1, 1), D(2025, 2, 1)),
            "requires ref_start, ref_end and freq",
        ),
        (
            lambda: year_fraction(
                DayCount.ACT_ACT_ICMA, D(2025, 1, 1), D(2025, 9, 1), D(2025, 1, 1), D(2025, 7, 1), 2
            ),
            "a long first period needs ref_prior",
        ),
        (
            lambda: year_fraction(
                DayCount.ACT_ACT_ICMA, D(2025, 1, 1), D(2025, 1, 1), D(2025, 1, 1), D(2025, 1, 1), 2
            ),
            "must be non-empty",
        ),
    ],
)
def test_invalid_helper_inputs_raise_precise_value_errors(call: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        call()  # type: ignore[operator]


def test_batch_never_raises_on_bad_prices_or_yields() -> None:
    fm = FlowMatrix.from_bonds([_bond(), _bond(DayCount.ACT_360)], [D(2025, 1, 10)] * 2)
    assert np.isnan(batch_dirty_price(fm, np.array([np.nan, -2.0]))).all()
    res = batch_yield(fm, np.array([np.nan, -50.0]))
    assert (res.status == STATUS_OUT_OF_RANGE).all()


def test_astronomical_price_is_solved_in_log_space_without_overflow() -> None:
    # A 50-year monthly zero-coupon bond priced at 1e307 needs (1 + y/12)^-600 of about 1e305:
    # the discount exponent passes 700, which used to be capped to inf and misread as "price
    # above target". The solver works with ln P, so it lands on the exact root.
    bond = _bond(
        DayCount.ACT_ACT_ICMA,
        coupon_rate=0.0,
        freq=12,
        issue_date=D(2010, 1, 31),
        maturity_date=D(2060, 1, 31),
    )
    settlement = bond.issue_date
    price = 1e307
    x_root = (math.log(100.0) - math.log(price)) / 600.0
    expected = 12.0 * math.expm1(x_root)
    assert yield_from_dirty_price(bond, settlement, price) == pytest.approx(expected, rel=1e-12)
    fm = FlowMatrix.from_bonds([bond], [settlement])
    res = batch_yield(fm, np.array([price]), clean=False)
    assert res.yields[0] == pytest.approx(expected, rel=1e-12)
