"""Coupon schedule generation.

Rules (no business-day adjustment: all dates are unadjusted calendar dates):

- Coupon dates are generated backward from maturity in steps of 12/f months, f in {1, 2, 4, 12}.
  Date i is computed directly as maturity - i * (12/f) months, not by repeated stepping.
- EOM rule: if ``eom`` is true and the maturity is the last day of its month, every generated
  date is a month end. Otherwise the maturity's day of month is kept, clipped to month length.
- Generation stops at the first date on or before the issue date. The schedule is
  [issue_date, c_1, ..., c_n = maturity]; if the issue date falls strictly between two generated
  dates, the first accrual period [issue_date, c_1] is a short stub.
"""

from __future__ import annotations

import calendar
import datetime as dt

VALID_FREQUENCIES: frozenset[int] = frozenset({1, 2, 4, 12})


def validate_frequency(freq: int) -> int:
    """Return ``freq`` if it is one of 1, 2, 4, 12; otherwise raise ``ValueError``."""
    if isinstance(freq, bool) or not isinstance(freq, int) or freq not in VALID_FREQUENCIES:
        raise ValueError(f"freq must be one of 1, 2, 4, 12, got {freq!r}")
    return freq


def is_month_end(d: dt.date) -> bool:
    """True if ``d`` is the last calendar day of its month."""
    return d.day == calendar.monthrange(d.year, d.month)[1]


def shift_months(d: dt.date, months: int, month_end: bool) -> dt.date:
    """Shift ``d`` by a signed number of months.

    If ``month_end`` is true the result is the last day of the target month; otherwise the day of
    month of ``d`` is kept, clipped to the length of the target month.
    """
    index = d.year * 12 + (d.month - 1) + months
    year, month0 = divmod(index, 12)
    last = calendar.monthrange(year, month0 + 1)[1]
    day = last if month_end else min(d.day, last)
    return dt.date(year, month0 + 1, day)


def uses_eom(maturity: dt.date, eom: bool) -> bool:
    """Whether the EOM rule applies to a schedule with this maturity."""
    return eom and is_month_end(maturity)


def generate_schedule(
    issue_date: dt.date, maturity_date: dt.date, freq: int, eom: bool
) -> tuple[dt.date, ...]:
    """Accrual schedule ``(issue_date, c_1, ..., c_n)`` with ``c_n == maturity_date``.

    The result is strictly increasing, starts at the issue date and ends at maturity.
    """
    validate_frequency(freq)
    if not maturity_date > issue_date:
        raise ValueError(
            f"maturity_date must be after issue_date, got {issue_date} to {maturity_date}"
        )
    step = 12 // freq
    month_end = uses_eom(maturity_date, eom)
    backward = [maturity_date]
    i = 1
    while True:
        d = shift_months(maturity_date, -i * step, month_end)
        if d <= issue_date:
            break
        backward.append(d)
        i += 1
    backward.append(issue_date)
    backward.reverse()
    return tuple(backward)
