"""QuantLib reference computations for the parity tests.

Setup: NullCalendar, Unadjusted, DateGeneration.Backward, endOfMonth = bond.eom, settlementDays 0,
evaluation date = settlement, BondFunctions with Compounded at the bond's frequency. Day counters:
Actual365Fixed, Actual360, Thirty360(BondBasis), Thirty360(European), ActualActual(ISMA, schedule).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

import QuantLib as ql  # noqa: N813

from ivengine.bondmath import DayCount, FixedRateBond

FREQ = {1: ql.Annual, 2: ql.Semiannual, 4: ql.Quarterly, 12: ql.Monthly}
YIELD_ACCURACY = 1e-14
MAX_ITERATIONS = 10_000


def ql_date(d: dt.date) -> Any:
    return ql.Date(d.day, d.month, d.year)


def py_date(d: Any) -> dt.date:
    return dt.date(d.year(), d.month(), d.dayOfMonth())


@dataclass
class QlBond:
    bond: Any
    schedule: Any
    day_counter: Any
    frequency: Any


def build(bond: FixedRateBond) -> QlBond:
    schedule = ql.Schedule(
        ql_date(bond.issue_date),
        ql_date(bond.maturity_date),
        ql.Period(FREQ[bond.freq]),
        ql.NullCalendar(),
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Backward,
        bond.eom,
    )
    dc: Any
    if bond.day_count is DayCount.ACT_365F:
        dc = ql.Actual365Fixed()
    elif bond.day_count is DayCount.ACT_360:
        dc = ql.Actual360()
    elif bond.day_count is DayCount.THIRTY_360:
        dc = ql.Thirty360(ql.Thirty360.BondBasis)
    elif bond.day_count is DayCount.THIRTY_E_360:
        dc = ql.Thirty360(ql.Thirty360.European)
    else:
        dc = ql.ActualActual(ql.ActualActual.ISMA, schedule)
    qb = ql.FixedRateBond(
        0,
        bond.face,
        schedule,
        [bond.coupon_rate],
        dc,
        ql.Unadjusted,
        100.0,
        ql_date(bond.issue_date),
    )
    return QlBond(qb, schedule, dc, FREQ[bond.freq])


def schedule_dates(qb: QlBond) -> tuple[dt.date, ...]:
    return tuple(py_date(d) for d in qb.schedule)


def set_evaluation_date(settlement: dt.date) -> None:
    ql.Settings.instance().evaluationDate = ql_date(settlement)


def accrued(qb: QlBond, settlement: dt.date) -> float:
    return float(ql.BondFunctions.accruedAmount(qb.bond, ql_date(settlement)))


def clean_price(qb: QlBond, settlement: dt.date, y: float) -> float:
    return float(
        ql.BondFunctions.cleanPrice(
            qb.bond, y, qb.day_counter, ql.Compounded, qb.frequency, ql_date(settlement)
        )
    )


def bond_yield(qb: QlBond, settlement: dt.date, clean: float) -> float:
    return float(
        ql.BondFunctions.bondYield(
            qb.bond,
            ql.BondPrice(clean, ql.BondPrice.Clean),
            qb.day_counter,
            ql.Compounded,
            qb.frequency,
            ql_date(settlement),
            YIELD_ACCURACY,
            MAX_ITERATIONS,
            0.05,
        )
    )


def modified_duration(qb: QlBond, settlement: dt.date, y: float) -> float:
    return float(
        ql.BondFunctions.duration(
            qb.bond,
            y,
            qb.day_counter,
            ql.Compounded,
            qb.frequency,
            ql.Duration.Modified,
            ql_date(settlement),
        )
    )


def convexity(qb: QlBond, settlement: dt.date, y: float) -> float:
    return float(
        ql.BondFunctions.convexity(
            qb.bond, y, qb.day_counter, ql.Compounded, qb.frequency, ql_date(settlement)
        )
    )
