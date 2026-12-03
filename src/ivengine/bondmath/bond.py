"""Fixed-rate bond definition and its coupon periods."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from functools import cached_property

from ivengine.bondmath.daycount import DayCount, year_fraction
from ivengine.bondmath.schedule import (
    generate_schedule,
    shift_months,
    uses_eom,
    validate_frequency,
)


def stub_reference_start(first_coupon: dt.date, step: int, month_end: bool) -> dt.date:
    """Start of the quasi-coupon reference period for a short first stub.

    Rule: first_coupon - 12/f months, with the schedule's EOM rule (``month_end`` is true only
    when ``eom`` is set and the maturity is a month end). QuantLib 1.44 instead applies EOM
    whenever ``eom`` is set and the first coupon happens to be a month end; see
    docs/conventions.md for the cases where the two differ.
    """
    return shift_months(first_coupon, -step, month_end)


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
        """Coupon periods in date order.

        Regular periods use themselves as reference period. The first period is a short stub when
        the issue date is not a generated schedule date; its reference period is
        (c_1 - 12/f months, c_1), with the same EOM rule as the schedule.
        """
        dates = self.schedule
        step = 12 // self.freq
        n = len(dates) - 1
        month_end = uses_eom(self.maturity_date, self.eom)
        first_is_stub = dates[0] != shift_months(self.maturity_date, -n * step, month_end)
        out: list[CouponPeriod] = []
        for k in range(1, n + 1):
            start, end = dates[k - 1], dates[k]
            ref_start = start
            if k == 1 and first_is_stub:
                ref_start = stub_reference_start(end, step, month_end)
            yf = year_fraction(self.day_count, start, end, ref_start, end, self.freq)
            amount = self.face * self.coupon_rate * yf
            out.append(CouponPeriod(start, end, ref_start, end, yf, amount))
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
