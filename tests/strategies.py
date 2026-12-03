"""Hypothesis strategies for random bonds, settlements and yields."""

from __future__ import annotations

import datetime as dt

from hypothesis import strategies as st

from ivengine.bondmath import DayCount, FixedRateBond

FIRST = dt.date(2000, 1, 1)
LAST = dt.date(2060, 12, 31)

day_counts = st.sampled_from(list(DayCount))
frequencies = st.sampled_from([1, 2, 4, 12])
yields = st.floats(min_value=-0.02, max_value=0.40, allow_nan=False, allow_infinity=False)
coupons = st.one_of(
    st.just(0.0),
    st.floats(min_value=0.0, max_value=0.20, allow_nan=False, allow_infinity=False),
)


@st.composite
def bonds(
    draw: st.DrawFn,
    day_count: st.SearchStrategy[DayCount] = day_counts,
    max_days: int = 50 * 366,
) -> FixedRateBond:
    issue = draw(st.dates(min_value=FIRST, max_value=LAST - dt.timedelta(days=2)))
    span_max = min(max_days, (LAST - issue).days)
    span = draw(st.integers(min_value=1, max_value=span_max))
    maturity = issue + dt.timedelta(days=span)
    return FixedRateBond(
        coupon_rate=draw(coupons),
        freq=draw(frequencies),
        day_count=draw(day_count),
        issue_date=issue,
        maturity_date=maturity,
        face=draw(st.sampled_from([100.0, 1000.0, 1e6])),
        eom=draw(st.booleans()),
    )


@st.composite
def settlements(draw: st.DrawFn, bond: FixedRateBond) -> dt.date:
    """Any settlement in [issue, maturity), with coupon dates drawn explicitly half the time."""
    if draw(st.booleans()):
        return draw(st.sampled_from(bond.schedule[:-1]))
    span = (bond.maturity_date - bond.issue_date).days
    return bond.issue_date + dt.timedelta(days=draw(st.integers(0, span - 1)))


@st.composite
def bond_settlements(
    draw: st.DrawFn, day_count: st.SearchStrategy[DayCount] = day_counts
) -> tuple[FixedRateBond, dt.date]:
    bond = draw(bonds(day_count=day_count))
    return bond, draw(settlements(bond))
