"""Day-count conventions.

Supported conventions (names are parsed case-insensitively, nothing else is accepted):

- ``ACT/365F``: yf = days(d1, d2) / 365.
- ``ACT/360``: yf = days(d1, d2) / 360.
- ``30/360``: ISDA Bond Basis, identical to QuantLib ``Thirty360(BondBasis)``.
  D1 = 31 -> 30; if D2 = 31 and (adjusted) D1 is 30 -> D2 = 30.
  yf = (360 (Y2 - Y1) + 30 (M2 - M1) + (D2 - D1)) / 360.
- ``30E/360``: Eurobond basis, identical to QuantLib ``Thirty360(European)``.
  D1 = 31 -> 30, D2 = 31 -> 30, same formula as above.
- ``ACT/ACT-ICMA``: yf = days(d1, d2) / (f * days(ref_start, ref_end)), where the reference
  period is the coupon period (or quasi-coupon period for a stub) of a bond paying f coupons per
  year. The interval [d1, d2] must lie inside one reference period, except for a long first
  period: when ``ref_prior`` (the quasi-coupon date before ``ref_start``) is given, the part of
  [d1, d2] before ``ref_start`` is measured in (ref_prior, ref_start) and the rest in
  (ref_start, ref_end), and the two fractions are added (QuantLib ``ActualActual(ISMA,
  schedule)``).

``days`` is the actual number of calendar days. Dates are unadjusted ``datetime.date`` values.
"""

from __future__ import annotations

import datetime as dt
from enum import Enum


class DayCount(Enum):
    """Day-count convention identifiers. The value is the canonical name."""

    ACT_365F = "ACT/365F"
    ACT_360 = "ACT/360"
    THIRTY_360 = "30/360"
    THIRTY_E_360 = "30E/360"
    ACT_ACT_ICMA = "ACT/ACT-ICMA"

    @classmethod
    def parse(cls, value: str | DayCount) -> DayCount:
        """Parse a convention name strictly and case-insensitively.

        Raises ``ValueError`` naming the offending value if it is not one of the supported names.
        """
        if isinstance(value, DayCount):
            return value
        if not isinstance(value, str):
            raise ValueError(f"day_count must be a string, got {value!r}")
        key = value.upper()
        for member in cls:
            if member.value == key:
                return member
        supported = ", ".join(m.value for m in cls)
        raise ValueError(f"unknown day_count {value!r}; supported: {supported}")


def _thirty_360_days(d1: dt.date, d2: dt.date, european: bool) -> int:
    dd1, dd2 = d1.day, d2.day
    if dd1 == 31:
        dd1 = 30
    if dd2 == 31 and (european or dd1 >= 30):
        dd2 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def day_count_days(day_count: DayCount, d1: dt.date, d2: dt.date) -> int:
    """Day count numerator: actual days for ACT conventions, 30/360 days otherwise."""
    if day_count is DayCount.THIRTY_360:
        return _thirty_360_days(d1, d2, european=False)
    if day_count is DayCount.THIRTY_E_360:
        return _thirty_360_days(d1, d2, european=True)
    return (d2 - d1).days


def year_fraction(
    day_count: DayCount,
    d1: dt.date,
    d2: dt.date,
    ref_start: dt.date | None = None,
    ref_end: dt.date | None = None,
    freq: int | None = None,
    ref_prior: dt.date | None = None,
) -> float:
    """Year fraction from ``d1`` to ``d2`` (requires d1 <= d2).

    ``ref_start``, ``ref_end`` and ``freq`` are required for ACT/ACT-ICMA and ignored otherwise.
    ``ref_prior`` is only used by ACT/ACT-ICMA for a long first period.
    """
    if d2 < d1:
        raise ValueError(f"year_fraction requires d1 <= d2, got d1={d1}, d2={d2}")
    if day_count is DayCount.ACT_365F:
        return (d2 - d1).days / 365.0
    if day_count is DayCount.ACT_360:
        return (d2 - d1).days / 360.0
    if day_count is DayCount.THIRTY_360 or day_count is DayCount.THIRTY_E_360:
        return day_count_days(day_count, d1, d2) / 360.0
    if day_count is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or freq is None:
            raise ValueError("ACT/ACT-ICMA requires ref_start, ref_end and freq")
        if not ref_start < ref_end:
            raise ValueError(
                f"ACT/ACT-ICMA reference period must be non-empty: {ref_start} to {ref_end}"
            )
        if ref_prior is not None and d1 < ref_start:
            if not ref_prior <= d1:
                raise ValueError(
                    f"ACT/ACT-ICMA interval start {d1} is before the prior quasi-coupon date "
                    f"{ref_prior}"
                )
            head = year_fraction(day_count, d1, min(d2, ref_start), ref_prior, ref_start, freq)
            if d2 <= ref_start:
                return head
            return head + year_fraction(day_count, ref_start, d2, ref_start, ref_end, freq)
        if d1 < ref_start or d2 > ref_end:
            raise ValueError(
                f"ACT/ACT-ICMA interval {d1} to {d2} is not inside the reference period "
                f"{ref_start} to {ref_end} (a long first period needs ref_prior)"
            )
        return (d2 - d1).days / (freq * (ref_end - ref_start).days)
    raise ValueError(f"unsupported day_count {day_count!r}")  # pragma: no cover
