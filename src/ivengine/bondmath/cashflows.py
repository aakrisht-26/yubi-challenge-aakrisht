"""Settlement-dependent cash flows, accrued interest and discounting times.

Conventions:

- Coupon amount = face * rate * yf(accrual_start, accrual_end, ref_start, ref_end); redemption =
  face at maturity. Flows dated on the settlement date are excluded (the buyer does not receive
  them). Settlement must satisfy issue_date <= settlement < maturity_date.
- Accrued = face * rate * a, with a = yf(accrual_start, settlement, reference period of the
  current coupon); it is 0 on coupon dates and on the issue date.
- Discounting times T_k accumulate year fractions coupon by coupon. The first segment, from
  settlement to the next coupon date, is the remaining part of the current coupon period:
  T_1 = yf(accrual_start, c_1) - a ("E minus A"). Each later segment is that coupon's own year
  fraction: T_k = T_(k-1) + yf(c_(k-1), c_k). The redemption is paid on the last coupon date, so
  it adds no time. This is QuantLib 1.44 ``CashFlows::npv`` with an ``InterestRate`` (stepwise
  discount time) and the street convention for 30/360 and ACT/ACT-ICMA. For ACT/365F, ACT/360
  and ACT/ACT-ICMA the first segment equals yf(settlement, c_1); for 30/360 and 30E/360 it can
  differ by a day when a 31st is adjusted (for example May 31 to Oct 17 is 136/360 here, while
  yf(May 31, Oct 17) is 137/360).
- Amounts and accrued are expressed per 100 of face, so prices fall out directly per 100.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from ivengine.bondmath.bond import CouponPeriod, FixedRateBond
from ivengine.bondmath.daycount import year_fraction


@dataclass(frozen=True)
class SettledFlows:
    """Future payments of a bond seen from a settlement date, per 100 of face.

    ``amounts[k]`` is paid on ``dates[k]`` at discounting time ``times[k]`` (years under the
    yield convention). The redemption is merged into the final payment.
    """

    settlement: dt.date
    freq: int
    dates: tuple[dt.date, ...]
    amounts: tuple[float, ...]
    times: tuple[float, ...]
    accrued: float


def _accrued_fraction(bond: FixedRateBond, period: CouponPeriod, settlement: dt.date) -> float:
    return year_fraction(
        bond.day_count,
        period.accrual_start,
        settlement,
        period.ref_start,
        period.ref_end,
        bond.freq,
    )


def accrued_interest(bond: FixedRateBond, settlement: dt.date) -> float:
    """Accrued interest per 100 of face at ``settlement``."""
    period = bond.periods[bond.current_period_index(settlement)]
    return 100.0 * bond.coupon_rate * _accrued_fraction(bond, period, settlement)


def settled_flows(bond: FixedRateBond, settlement: dt.date) -> SettledFlows:
    """Cash flows strictly after ``settlement`` with their discounting times."""
    first = bond.current_period_index(settlement)
    current = bond.periods[first]
    accrued_yf = _accrued_fraction(bond, current, settlement)
    scale = 100.0 / bond.face
    dates: list[dt.date] = []
    amounts: list[float] = []
    times: list[float] = []
    t = -accrued_yf
    for period in bond.periods[first:]:
        t += period.year_fraction
        dates.append(period.accrual_end)
        amounts.append(period.amount * scale)
        times.append(t)
    amounts[-1] += 100.0
    return SettledFlows(
        settlement=settlement,
        freq=bond.freq,
        dates=tuple(dates),
        amounts=tuple(amounts),
        times=tuple(times),
        accrued=100.0 * bond.coupon_rate * accrued_yf,
    )
