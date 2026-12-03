"""Seeded random bond generation shared by the parity tests and the throughput measurement."""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass

import numpy as np

from ivengine.bondmath import DayCount, FixedRateBond

FREQUENCIES = (1, 2, 4, 12)
DAY_COUNTS = tuple(DayCount)
FIRST_DATE = dt.date(2000, 1, 1)
LAST_DATE = dt.date(2060, 12, 31)


@dataclass(frozen=True)
class Case:
    bond: FixedRateBond
    settlement: dt.date
    yield_: float


def _random_day(rng: np.random.Generator, year: int, month: int) -> int:
    last = calendar.monthrange(year, month)[1]
    # Overweight days 28 to 31 so month-end and clipping rules are exercised often.
    if rng.random() < 0.5:
        return min(int(rng.integers(28, 32)), last)
    return int(rng.integers(1, last + 1))


def random_bond(
    rng: np.random.Generator,
    max_years: int = 50,
    day_counts: tuple[DayCount, ...] = DAY_COUNTS,
    frequencies: tuple[int, ...] = FREQUENCIES,
) -> FixedRateBond:
    """Random bond with issue and maturity inside 2000 to 2060."""
    while True:
        y_issue = int(rng.integers(FIRST_DATE.year, LAST_DATE.year))
        m_issue = int(rng.integers(1, 13))
        issue = dt.date(y_issue, m_issue, _random_day(rng, y_issue, m_issue))
        tenor_months = int(rng.integers(1, 12 * max_years + 1))
        idx = y_issue * 12 + m_issue - 1 + tenor_months
        y_mat, m0 = divmod(idx, 12)
        if y_mat > LAST_DATE.year:
            continue
        maturity = dt.date(y_mat, m0 + 1, _random_day(rng, y_mat, m0 + 1))
        if maturity <= issue:
            continue
        coupon = 0.0 if rng.random() < 0.1 else float(np.round(rng.uniform(0.0, 0.15), 6))
        return FixedRateBond(
            coupon_rate=coupon,
            freq=int(rng.choice(frequencies)),
            day_count=day_counts[int(rng.integers(len(day_counts)))],
            issue_date=issue,
            maturity_date=maturity,
            face=100.0,
            eom=bool(rng.random() < 0.5),
        )


def random_settlement(rng: np.random.Generator, bond: FixedRateBond) -> dt.date:
    """Settlement in [issue, maturity), with extra weight on coupon dates and boundaries."""
    u = rng.random()
    if u < 0.15:
        dates = bond.schedule[:-1]
        return dates[int(rng.integers(len(dates)))]
    if u < 0.2:
        return bond.issue_date
    if u < 0.25:
        return bond.maturity_date - dt.timedelta(days=1)
    span = (bond.maturity_date - bond.issue_date).days
    return bond.issue_date + dt.timedelta(days=int(rng.integers(0, span)))


def random_cases(seed: int, n: int, max_years: int = 50) -> list[Case]:
    rng = np.random.default_rng(seed)
    cases = []
    for _ in range(n):
        bond = random_bond(rng, max_years=max_years)
        settlement = random_settlement(rng, bond)
        y = float(rng.uniform(-0.02, 0.40))
        cases.append(Case(bond, settlement, y))
    return cases
