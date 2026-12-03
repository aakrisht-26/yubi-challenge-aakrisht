"""Fixed-rate bond definition and its coupon periods."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from functools import cached_property

from ivengine.bondmath.daycount import DayCount, year_fraction
from ivengine.bondmath.schedule import (
    generate_schedule,
    is_month_end,
    shift_months,
    uses_eom,
    validate_frequency,
)


def quasi_coupon_before(d: dt.date, step: int, eom: bool) -> dt.date:
    """The quasi-coupon date one coupon period (``step`` months) before ``d``.

    QuantLib rule (``Calendar.advance`` with ``endOfMonth``): if ``eom`` is set and ``d`` is a
    month end, the result is a month end; otherwise the day of month is kept, clipped. This
    depends on ``d`` itself, not on the maturity, so with ``eom`` set a first coupon that is a
    month end only because of clipping (Feb 28, Sep 30) still snaps its quasi-coupon date.
    """
    return shift_months(d, -step, eom and is_month_end(d))


def quasi_coupon_after(d: dt.date, step: int, eom: bool) -> dt.date:
    """The notional coupon date one coupon period after ``d`` (same QuantLib month-end rule)."""
    return shift_months(d, step, eom and is_month_end(d))


def _require_date(name: str, value: object) -> dt.date:
    # datetime.datetime is a subclass of date; reject it so time-of-day never leaks into day counts.
    if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
        raise ValueError(f"{name} must be a datetime.date, got {value!r}")
    return value


@dataclass(frozen=True)
class CouponPeriod:
    """One accrual period. ``amount`` is in the bond's face currency units."""

    accrual_start: dt.date
    accrual_end: dt.date
    ref_start: dt.date
    ref_end: dt.date
    year_fraction: float
    amount: float
    ref_prior: dt.date | None = None  # quasi-coupon before ref_start, long first period only

    def fraction(self, day_count: DayCount, freq: int, d1: dt.date, d2: dt.date) -> float:
        """Year fraction of [d1, d2] within this period, using its reference period(s)."""
        return year_fraction(
            day_count, d1, d2, self.ref_start, self.ref_end, freq, ref_prior=self.ref_prior
        )


@dataclass(frozen=True)
class FixedRateBond:
    """Bullet fixed-rate bond with unadjusted coupon dates.

    ``coupon_rate`` is a decimal per annum (0.0725). A zero-coupon bond has ``coupon_rate`` 0;
    ``freq`` still sets the yield compounding frequency. ``face`` is the redemption amount.
    """

    coupon_rate: float
    freq: int
    day_count: DayCount
    issue_date: dt.date
    maturity_date: dt.date
    face: float = 100.0
    eom: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "day_count", DayCount.parse(self.day_count))
        validate_frequency(self.freq)
        _require_date("issue_date", self.issue_date)
        _require_date("maturity_date", self.maturity_date)
        if not self.maturity_date > self.issue_date:
            raise ValueError(
                f"maturity_date {self.maturity_date} must be after issue_date {self.issue_date}"
            )
        rate = self.coupon_rate
        if isinstance(rate, bool) or not isinstance(rate, int | float) or not math.isfinite(rate):
            raise ValueError(f"coupon_rate must be a finite number, got {rate!r}")
        if rate < 0:
            raise ValueError(f"coupon_rate must be >= 0, got {rate!r}")
        face = self.face
        if isinstance(face, bool) or not isinstance(face, int | float) or not math.isfinite(face):
            raise ValueError(f"face must be a finite number, got {face!r}")
        if face <= 0:
            raise ValueError(f"face must be > 0, got {face!r}")
        if not isinstance(self.eom, bool):
            raise ValueError(f"eom must be a bool, got {self.eom!r}")
        object.__setattr__(self, "coupon_rate", float(rate))
        object.__setattr__(self, "face", float(face))

    @cached_property
    def schedule(self) -> tuple[dt.date, ...]:
        """Accrual schedule ``(issue_date, c_1, ..., maturity_date)``."""
        return generate_schedule(self.issue_date, self.maturity_date, self.freq, self.eom)

    @cached_property
    def periods(self) -> tuple[CouponPeriod, ...]:
        """Coupon periods in date order (QuantLib 1.44 quasi-coupon rules).

        Regular periods use themselves as reference period. The first period is irregular when
        the issue date is not a generated schedule date. Its quasi-coupon date is
        q = quasi_coupon_before(c_1); if q <= issue the period is a short stub with reference
        period (q, c_1). If q > issue (possible only when ``eom`` snaps q to a month end), it is
        a long first period: reference periods (p, q) and (q, c_1) with p = quasi_coupon_before(q).

        A bond whose only period is irregular has that period treated as an irregular last period
        too, as in QuantLib: the reference end is the notional coupon issue + 12/f months (month
        end if ``eom`` is set and the issue date is a month end), not the maturity. That notional
        date is never before the maturity, so (q, notional end) always covers the period.
        """
        dates = self.schedule
        step = 12 // self.freq
        n = len(dates) - 1
        month_end = uses_eom(self.maturity_date, self.eom)
        first_is_regular = dates[0] == shift_months(self.maturity_date, -n * step, month_end)
        out: list[CouponPeriod] = []
        for k in range(1, n + 1):
            start, end = dates[k - 1], dates[k]
            ref_start = start
            ref_end = end
            ref_prior: dt.date | None = None
            if k == 1 and not first_is_regular:
                ref_start = quasi_coupon_before(end, step, self.eom)
                if ref_start > start:
                    ref_prior = quasi_coupon_before(ref_start, step, self.eom)
                if n == 1:
                    ref_end = quasi_coupon_after(start, step, self.eom)
            yf = year_fraction(
                self.day_count, start, end, ref_start, ref_end, self.freq, ref_prior=ref_prior
            )
            amount = self.face * self.coupon_rate * yf
            out.append(CouponPeriod(start, end, ref_start, ref_end, yf, amount, ref_prior))
        return tuple(out)

    def validate_settlement(self, settlement: dt.date) -> dt.date:
        """Require ``issue_date <= settlement < maturity_date``."""
        _require_date("settlement", settlement)
        if not self.issue_date <= settlement < self.maturity_date:
            raise ValueError(
                f"settlement {settlement} must satisfy issue_date {self.issue_date} <= "
                f"settlement < maturity_date {self.maturity_date}"
            )
        return settlement

    def current_period_index(self, settlement: dt.date) -> int:
        """Index of the period with accrual_start <= settlement < accrual_end."""
        self.validate_settlement(settlement)
        for i, p in enumerate(self.periods):
            if p.accrual_start <= settlement < p.accrual_end:
                return i
        raise AssertionError("unreachable: settlement inside [issue, maturity)")  # pragma: no cover
